#!/usr/bin/env python3
"""Step exposure compensation and print what the auto exposure actually does at each step.

Stop the camera app first (sudo systemctl stop evfcam), point the camera at a fixed scene, then:
    python3 tools/ev_test.py              # Auto mode, EV -2 .. +2
    python3 tools/ev_test.py --shutter    # Shutter mode (fixed 1/60, auto gain)
Saves one small JPEG per step in ~/evfpi/ev_test/ to compare by eye.
Columns: requested EV, shutter, analogue and digital gain, total exposure relative to EV 0,
average brightness of the frame (0-255), and how much of it is clipped white.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from evfcam.camcore import LOWMEM_YAML, control_values   # noqa: E402
from evfcam.settings import Settings                     # noqa: E402

os.environ.setdefault("LIBCAMERA_RPI_CONFIG_FILE", LOWMEM_YAML)
import numpy as np                                        # noqa: E402
from libcamera import controls as C                       # noqa: E402
from picamera2 import Picamera2                           # noqa: E402
from PIL import Image                                     # noqa: E402

ENUMS = {"ExposureTimeMode": C.ExposureTimeModeEnum, "AnalogueGainMode": C.AnalogueGainModeEnum,
         "AeMeteringMode": C.AeMeteringModeEnum, "AwbMode": C.AwbModeEnum}

st = Settings()
if "--shutter" in sys.argv:
    st.exp_mode, st.shutter_us = "Shutter", 16667
out_dir = os.path.expanduser("~/evfpi/ev_test")
os.makedirs(out_dir, exist_ok=True)

p = Picamera2()
p.configure(p.create_preview_configuration(main={"size": (1280, 960)}))
p.start()
avail = p.camera_controls
print("libcamera controls present:", ", ".join(k for k in ("ExposureValue", "ExposureTimeMode", "AeEnable",
                                                            "AeConstraintMode", "AeExposureMode") if k in avail))
print(f"{'EV':>5} {'shutter':>9} {'again':>6} {'dgain':>6} {'exp x':>6} {'mean':>5} {'clip%':>6}")
base = None
for ev in (0.0, -2.0, -1.0, 0.0, 1.0, 2.0):
    st.ev = ev
    ctl = {k: (getattr(ENUMS[k], v) if k in ENUMS else v) for k, v in control_values(st).items() if k in avail}
    p.set_controls(ctl)
    time.sleep(2.0)                                  # let the auto exposure settle
    req = p.capture_request()
    try:
        md = req.get_metadata()
        arr = req.make_array("main")[:, :, :3]        # XBGR8888 -> R, G, B
    finally:
        req.release()
    luma = arr.mean(axis=2)
    total = md["ExposureTime"] * md["AnalogueGain"] * md.get("DigitalGain", 1.0)
    base = base or total
    print(f"{ev:+5.1f} {md['ExposureTime']:>7}us {md['AnalogueGain']:6.2f} {md.get('DigitalGain', 1):6.2f} "
          f"{total / base:6.2f} {luma.mean():5.0f} {100 * (luma > 250).mean():6.1f}", flush=True)
    Image.fromarray(np.ascontiguousarray(arr)).resize((640, 480)).save(os.path.join(out_dir, f"ev{ev:+.1f}.jpg"))
p.stop()
p.close()
print("Each +1 EV should roughly double 'exp x' and -1 halve it.  Frames saved in", out_dir)
