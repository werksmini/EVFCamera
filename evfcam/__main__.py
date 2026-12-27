"""Start the camera app:  python3 -m evfcam  [--evf | --bench] [--fake] [--photos DIR]"""
import argparse
import os
import queue
import signal
import threading

from . import config
from .actions import HELP
from .app import App
from .battery import Battery
from .inputs import Inputs


def main():
    ap = argparse.ArgumentParser(prog="evfcam")
    ap.add_argument("--evf", action="store_true", help="use the 1280x960 EVF layout (turned 180 degrees)")
    ap.add_argument("--bench", action="store_true", help="use the bench monitor layout")
    ap.add_argument("--fake", action="store_true", help="no camera: develop the UI anywhere")
    ap.add_argument("--no-flip", action="store_true", help="don't turn the picture 180 degrees")
    ap.add_argument("--presses", action="store_true", help="show a pop-up naming each button press")
    ap.add_argument("--photos", help="folder for photos (default ~/evfpi/photos)")
    args = ap.parse_args()

    # With neither flag, pick the layout from the screen: the EVF reports 1280x960.
    use_evf = args.evf or (not args.bench and config.screen_mode() == (1280, 960))
    cfg = config.evf() if use_evf else config.bench()
    print("layout:", "EVF 1280x960" if use_evf else "bench monitor", flush=True)
    if args.no_flip:
        cfg.flip = False
    if args.presses:
        cfg.show_presses = True
    if args.photos:
        cfg.photos_dir = args.photos

    if args.fake:
        from .camcore import FakeCamera
        cam = FakeCamera(cfg)
    else:
        from .camcore import Camera, cma_text
        cam = Camera(cfg)
        print("camera memory:", cma_text() or "unknown", "| pipeline:",
              os.environ.get("LIBCAMERA_RPI_CONFIG_FILE"), flush=True)

    q = queue.Queue()
    inputs = Inputs(q, buttons=None if args.fake else cfg.buttons).start()
    print("EVFCamera running. Controls from:", ", ".join(inputs.sources) or "none")
    print(HELP)
    battery = Battery(enabled=not args.fake)
    print(battery.status(), flush=True)
    app = App(cfg, cam, q, battery=battery)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    try:
        app.run()
        print("quit: closing down")
    except KeyboardInterrupt:
        print("interrupted: closing down")
    finally:
        shutdown(app, inputs, cam)
    if app.exit_action in ("poweroff", "reboot"):
        power(app.exit_action)


def power(what):
    """Setup > Shut down / Reboot. Needs sudo without a password for systemctl poweroff/reboot:
    tools/install_autostart.sh adds that rule (/etc/sudoers.d/evfcam-power)."""
    import subprocess
    print("powering off" if what == "poweroff" else "rebooting", flush=True)
    r = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", what])
    if r.returncode:
        print(f"could not {what}: sudo wants a password. Run  sh tools/install_autostart.sh  "
              f"(it adds the rule), or  sudo systemctl {what}", flush=True)


def shutdown(app, inputs, cam, timeout=3.0):
    """Close everything, step by step; if any step hangs, say which and force the exit."""
    steps = [("settings", app.save_settings), ("buttons and keyboard", inputs.close),
             ("battery", app.battery.close if app.battery else (lambda: None)), ("camera", cam.close)]

    def run_steps():
        for name, fn in steps:
            print(f"  closing {name}...", flush=True)
            try:
                fn()
            except Exception as e:
                print(f"  {name}: {e}")

    t = threading.Thread(target=run_steps, daemon=True)
    t.start()
    t.join(timeout * len(steps))
    if t.is_alive():
        print("  a step hung (last one shown above): forcing exit", flush=True)
        try:
            inputs.restore_terminal()
        except Exception:
            pass
        os._exit(1)
    print("bye")


if __name__ == "__main__":
    main()
