"""Main loop: take actions off the queue, give them to the current mode, redraw the overlay."""
import os
import queue
import time
from datetime import datetime

from . import menu
from .actions import A
from .battery import Battery
from .camcore import CaptureError
from .modes import MODES
from .settings import Settings
from .ui import UI


class App:
    def __init__(self, cfg, cam, q=None, battery=None):
        self.cfg = cfg
        self.battery = battery
        self.cam = cam
        self.q = q or queue.Queue()
        self.ui = UI(cfg)
        self.settings = Settings.load(cfg.settings_path)
        self._dirty_since = None
        cam.apply(self.settings)
        cam.update_still(self.settings)
        self.peak = 1.0
        self.focus = (0.0, False)          # (level 0..1, in focus?)
        self.running = True
        self.exit_action = None            # "poweroff" or "reboot", from the Setup page
        self._power_asked = {}
        from .pcsync import PcSync
        self.pcsync = PcSync(cfg.photos_dir)
        self.modes = {m.name: m(self) for m in MODES}
        self.mode = self.modes["shoot"]
        self.mode.enter()
        os.makedirs(cfg.photos_dir, exist_ok=True)

    def switch(self, name):
        if name and name != self.mode.name:
            self.mode.leave()
            if name in ("menu", "playback", "review"):
                self.ui.clear_toast()             # messages belong to the live view
            self.mode = self.modes[name]
            self.mode.enter()

    PRESS_LABELS = {
        A.UP: "\u25b2 UP", A.DOWN: "\u25bc DOWN", A.LEFT: "\u25c0 LEFT", A.RIGHT: "RIGHT \u25b6",
        A.OK: "\u25cf OK", A.SHUTTER_FULL: "SHUTTER", A.SHUTTER_HALF: "HALF-PRESS",
        A.DIAL_UP: "DIAL +", A.DIAL_DOWN: "DIAL \u2212",
    }

    def handle(self, action):
        if self.cfg.show_presses and action != A.QUIT:
            label = self.PRESS_LABELS.get(action, action.name)
            pin = self.cfg.gpio_for(action)
            self.ui.press(f"{label}   GPIO {pin}" if pin is not None else label)
        if action == A.QUIT:
            self.save_settings()
            self.running = False
            return
        self.switch(self.mode.on(action))

    # --- settings ----------------------------------------------------------------------------
    STILL_KEYS = ("file_format", "jpeg_quality", "aspect")

    def change(self, key, delta, wrap=False, toast=None):
        """Step a setting along its list of values, apply it, and optionally show the new value."""
        v = menu.cycle(self.settings, key) if wrap else menu.step(self.settings, key, delta)
        self.settings_changed(key)
        if toast:
            self.ui.toast(toast(v), 0.8)
        return v

    def settings_changed(self, key):
        if key in self.STILL_KEYS:
            self.cam.update_still(self.settings)
        else:
            self.cam.apply(self.settings)
        if self._dirty_since is None:
            self._dirty_since = time.monotonic()

    def save_settings(self):
        if self._dirty_since is not None:
            self.settings.save(self.cfg.settings_path)
            self._dirty_since = None

    def run_action(self, name):
        if name == "sync_pc":
            self.pcsync.start(lambda text: self.ui.toast(text, 2.5))
            return
        if name in ("shutdown", "reboot"):
            word = "shut down" if name == "shutdown" else "reboot"
            now = time.monotonic()
            if now - self._power_asked.get(name, -1e9) > 3:     # first OK: ask
                self._power_asked = {name: now}
                self.ui.toast(f"Press OK again to {word}", 3)
                return
            self.save_settings()
            sub = ("wait for the green light to stop before switching off" if name == "shutdown"
                   else "the camera will be back in about a minute")
            self.cam.show_overlay(self.ui.finish(self.ui.message(
                "Shutting down" if name == "shutdown" else "Rebooting", sub)))
            self.exit_action = "poweroff" if name == "shutdown" else "reboot"
            self.running = False
            return
        if name == "reset":
            self.settings = Settings()
            self.cam.apply(self.settings)
            self.cam.update_still(self.settings)
            self._dirty_since = time.monotonic()
            self.save_settings()
            self.ui.toast("Settings reset", 1.2)

    def tags(self):
        st = self.settings
        parts = [st.file_format, st.aspect, st.lens.split(" f/")[0]]
        if st.mono:
            parts.append("B&W")
        return "  \u00b7  ".join(parts)

    # --- photos ------------------------------------------------------------------------------
    def take_photo(self):
        cfg = self.cfg
        stem = datetime.now().strftime("%Y%m%d_%H%M%S")
        name, n = stem + ".jpg", 2
        while os.path.exists(os.path.join(cfg.photos_dir, name)):   # two shots in one second
            name, n = f"{stem}_{n}.jpg", n + 1
        path = os.path.join(cfg.photos_dir, name)

        st = self.settings
        frame = self.cam.grab_preview()    # already in memory; shown while saving, and in Review
        # The live view stops while the sensor switches to full resolution: show the frame
        # from the press instead of a black screen.
        self.cam.show_overlay(self.ui.finish(self.ui.capture_flash(frame, st.aspect, st.capture_flash)))
        self.cam.wait_frame()              # let it reach the screen before the preview stops
        try:
            files = self.cam.capture(path)
        except CaptureError as e:
            print("photo failed:", e, flush=True)
            self.ui.toast("PHOTO FAILED: camera memory", 2.5)
            self.draw()                    # replace the capture flash with the live view now
            return
        print("saved", ", ".join(files), flush=True)

        if st.review_s > 0:
            self.modes["review"].show(frame, name, st.review_s)
            self.switch("review")
        else:
            self.ui.toast("SAVED " + name + ("  + DNG" if len(files) > 1 else ""))

    def update_focus(self, md):
        fom = md.get("FocusFoM", 0)
        self.peak = max(self.peak * self.cfg.peak_decay, fom, 1)
        self.focus = (min(fom / self.peak, 1.0), fom >= self.cfg.in_focus * self.peak)

    def draw(self):
        md = self.cam.metadata()
        self.update_focus(md)
        self.ui.battery = self.battery.text() if self.battery else None
        self.cam.show_overlay(self.ui.finish(self.mode.render(md)))

    def run(self):
        last = 0.0
        while self.running:
            try:
                self.handle(self.q.get(timeout=0.05))
                while not self.q.empty():          # take everything that's waiting
                    self.handle(self.q.get_nowait())
                last = 0.0                         # redraw right away after input
            except queue.Empty:
                pass
            self.switch(self.mode.tick())
            if self._dirty_since and time.monotonic() - self._dirty_since > 3:
                self.save_settings()               # e.g. EV changed on the wheel
            if self.running and time.monotonic() - last >= self.cfg.redraw_s:
                self.draw()
                last = time.monotonic()
