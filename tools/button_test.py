#!/usr/bin/env python3
"""Print every button press and release, using the pin map in evfcam/config.py.

Run on the Pi (stop the camera app first: it holds the same pins):
    python3 ~/evfpi/EVFCamera/tools/button_test.py
From Windows PowerShell in one go:
    ssh -t parker@EVFPi.local "python3 ~/evfpi/EVFCamera/tools/button_test.py"
Ctrl+C to stop; it prints how many times each button fired.
"""
import os
import sys
import time
from signal import pause

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from evfcam.config import Config          # noqa: E402

try:
    from gpiozero import Button
except ImportError:
    sys.exit("gpiozero is missing: sudo apt install python3-gpiozero")

t0 = time.monotonic()
counts = {}
held = {}
buttons = []


def stamp():
    return f"{time.monotonic() - t0:8.3f}s"


def pressed(pin, name):
    counts[name] = counts.get(name, 0) + 1
    held[name] = time.monotonic()
    print(f"{stamp()}  DOWN  {name:<13} GPIO {pin:<2}  (#{counts[name]})", flush=True)


def released(pin, name):
    ms = (time.monotonic() - held.pop(name, time.monotonic())) * 1000
    print(f"{stamp()}  up    {name:<13} GPIO {pin:<2}  held {ms:.0f} ms", flush=True)


for pin, name in Config().buttons.items():
    try:
        b = Button(pin, pull_up=True, bounce_time=0.03)
    except Exception as e:
        print(f"GPIO {pin} ({name}) not available: {e}")
        continue
    if b.is_pressed:
        print(f"warning: {name} (GPIO {pin}) reads PRESSED at start: shorted to ground or wired to the common?")
    b.when_pressed = lambda p=pin, n=name: pressed(p, n)
    b.when_released = lambda p=pin, n=name: released(p, n)
    buttons.append(b)

print(f"Watching {len(buttons)} buttons. Press each one; Ctrl+C to stop.", flush=True)
try:
    pause()
except KeyboardInterrupt:
    print("\npresses:", ", ".join(f"{n} {c}" for n, c in counts.items()) or "none")
