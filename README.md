# EVFCamera

A compact rangefinder-style digital camera built on a Raspberry Pi Zero 2 W and the Raspberry Pi HQ camera, with C/CS-mount lenses. You compose, review and change settings entirely through a 0.4" 1280×960 micro-OLED eye-level EVF.

## Hardware

| Part | Choice |
| --- | --- |
| Computer | Raspberry Pi Zero 2 W (hostname `EVFPi`) |
| Sensor | Raspberry Pi HQ camera (Sony IMX477) |
| Viewfinder | 0.4" 1280×960 HDMI micro-OLED, 12.5× eyepiece |
| Lenses | Fujinon-TV 9 mm f/1.4, 17 mm f/1.7 (C-mount) |
| Shutter | Alps SKRNPEE010 two-stage switch (bench: 6×6 tact switch) |
| Power | Adafruit bq25185 USB-C charger + 5 V boost, 1-cell Li-ion |
| Sensors | Deferred: MAX17048 fuel gauge, VCNL4040 eye sensor (I²C pins kept free) |

## Repository layout

| Folder | Contents |
| --- | --- |
| `bench/` | Standalone test scripts used while bringing up the hardware |
| `hardware/kicad/` | Footprints and PCB files |
| `docs/` | Roadmap and design notes |

| `evfcam/` | The camera app |
| `tests/` | Mode and control tests (run anywhere with the fake camera) |
| `tools/` | Helpers, e.g. `render_screens.py` draws every screen to PNG |

See [docs/roadmap.md](docs/roadmap.md) for the architecture and milestones.

## Setup on the Pi

Raspberry Pi OS Lite (64-bit), then:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo raspi-config nonint do_i2c 0
sudo apt install -y python3-picamera2 --no-install-recommends
sudo apt install -y rpicam-apps-lite python3-pil python3-evdev python3-numpy python3-gpiozero i2c-tools git

mkdir -p ~/evfpi && cd ~/evfpi
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
# later, for the deferred sensors:
# pip install adafruit-blinka adafruit-circuitpython-max1704x adafruit-circuitpython-vcnl4040
git clone https://github.com/werksmini/EVFCamera.git
```

Bench monitor (Waveshare 10.4" 1600×720, mounted upside down): add to the single line in `/boot/firmware/cmdline.txt`, then reboot:

```text
video=HDMI-A-1:1600x720,rotate=180
```

For the EVF instead: `video=HDMI-A-1:1280x960@60D`.

## Running the camera app

```bash
cd ~/evfpi/EVFCamera && git pull
python3 -m evfcam            # bench monitor (flipped, 960x720 window)
python3 -m evfcam --evf      # 0.4" EVF, 1280x960, not flipped
python3 -m evfcam --fake     # no camera: work on the UI anywhere
python3 -m evfcam --presses   # pop-up naming each button press and its GPIO (wiring checks)
```

At the shutter press the screen goes dark with a white border and a red dot until the photo is saved, then live view returns with "SAVED". Review after the shot and the flash itself are in Menu > Display. In Shoot mode, the EV readout turns red with "MAX" when the exposure can't get any brighter.

Controls, typed in the SSH terminal or on a keyboard plugged into the Pi:

| Key | Camera control | Shoot | Magnify | Menu (page list) | Menu (inside a page) | Playback |
| --- | --- | --- | --- | --- | --- | --- |
| Space | Shutter (full) | Take photo | Take photo | Close | Close | Close |
| `h` | Shutter (half) | – | Close | Close | Close | Close |
| Enter | OK | Magnify 5× | 10×, then off | Open page | Step value / run action | – |
| ↑ ↓ | D-pad | ISO (Manual) | – | Move | Move | – |
| ← → | D-pad | – | – | ← close, → open | Change value | Browse |
| `m` | Menu | Open menu | Close | Close | Close menu | Close |
| `p` | Play | Playback | Playback | – | – | Close |
| `b` / Backspace | Back | Reset EV | Close | Close | Up to page list | Close |
| `[` `]` | Thumb wheel | EV (A) / shutter (S, M) | – | – | Change value | Browse |
| `q` | – | Quit | Quit | Quit | Quit | Quit |

Settings are saved to `~/.config/evfcam/settings.json` and come back after a restart.

The bench shutter button on GPIO 27 also works. Photos save to `~/evfpi/photos`.

Run the tests: `python3 tests/test_modes.py`

## Bench scripts

| Script | What it does |
| --- | --- |
| `bench/preview.py` | Live preview only |
| `bench/overlay.py` | Preview with exposure info and focus meter overlay |
| `bench/camera.py` | Overlay + shutter button on GPIO 27 (header pin 13, other leg to GND pin 14); saves full-res JPEGs to `~/evfpi/photos` |

```bash
cd ~/evfpi && source .venv/bin/activate
python3 EVFCamera/bench/camera.py
```

Set `FLIP = False` at the top of a script when using the EVF instead of the flipped bench monitor.

## If a photo fails with "Cannot allocate memory"

The Zero 2 W shares its 512 MB with the camera's memory pool (CMA). The app already asks libcamera for fewer internal buffers (`evfcam/libcamera_lowmem.yaml`), shows "PHOTO FAILED" and keeps running if a shot still doesn't fit. Startup prints `camera memory: CMA x/y MB free`. If failures continue, enlarge the pool in `/boot/firmware/config.txt` and reboot:

```
dtoverlay=vc4-kms-v3d,cma-320
```

## Start at boot

```
cd ~/evfpi/EVFCamera && sh tools/install_autostart.sh      # with your venv active
```

The app then runs as the `evfcam` service. Stop it (`sudo systemctl stop evfcam`) before running `python3 -m evfcam` by hand; `journalctl -u evfcam -f` shows its output; `sh tools/install_autostart.sh --remove` undoes it. Setup > Reboot and Setup > Shut down in the menu restart or power off the Pi (press OK twice); the installer adds the sudo rule they need.

## Battery level

The top bar shows the battery from a PiSugar (through its `pisugar-server` daemon) or, on the MVP board, the MAX17048 fuel gauge. A ⚡ in front means it's on external power. Startup prints which one it found, e.g. `battery: PiSugar 64%  3.85 V`. Check the PiSugar daemon with `echo "get battery" | nc -q 0 127.0.0.1 8423`.

## Copy photos to a PC automatically (Windows)

On the PC, from a copy of `tools/pc/` (download the repo, or `scp -r parker@<pi>:evfpi/EVFCamera/tools/pc .`):

```
powershell -ExecutionPolicy Bypass -File install_pc_sync.ps1 -Dest "G:\Photos\PiCamEVF"
```

It sets up SSH key login to the Pi (asks for the Pi password once) and a "Sync EVF Camera" desktop shortcut that copies new JPEG and DNG files into date folders when you run it, skipping anything already copied. Nothing is deleted on either side. `-Remove` undoes it; `<Dest>\sync.log` shows what it did.

## Sync to PC from the camera

Menu > Setup > Sync to PC copies new photos to a shared folder on the PC, in date folders, skipping what's already there. One-time setup:

1. On the PC, share the destination folder: right-click it > Properties > Sharing > Advanced Sharing > Share this folder, name `PiCamEVF`, Permissions: your user with Change.
2. On the Pi, with the venv active: `pip install smbprotocol`, then `python3 tools/setup_pc_share.py` (PC name or IP, share name, Windows user and password; it tests by writing a file).

`python3 tools/setup_pc_share.py --test` re-checks the saved settings.
