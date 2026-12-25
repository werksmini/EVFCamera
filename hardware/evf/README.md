# EVF: 0.4" micro OLED, 1280x960 (HDMI board)

The board only lights up on a 1280x960 @ 60 Hz signal with standard (VESA DMT) timing:
108 MHz pixel clock, 1800 x 1000 total, +hsync +vsync. Its own EDID only advertises 1024x768,
and a `video=HDMI-A-1:1280x960@60D` line makes the Pi invent a CVT timing (102.08 MHz) that the
board ignores. Fix: give the Pi this EDID.

```
sudo mkdir -p /lib/firmware/edid
sudo cp evf1280.bin /lib/firmware/edid/
# end of the single line in /boot/firmware/cmdline.txt:
#   drm.edid_firmware=HDMI-A-1:edid/evf1280.bin video=HDMI-A-1:D
sudo reboot
kmsprint   # expect: 1280x960@60.00 108.000 1280/96/112/312/+ 960/1/3/36/+
```

Remove the `drm.edid_firmware=...` part before plugging in any other screen (the LCOS EVF, a monitor):
it forces 1280x960 on whatever is connected.

- Power: from HDMI 5 V. The board's 6-pin harness is only 1 NC, 2 GND, 3 brightness +, 4 brightness -, 5-6 NC
  (brightness keys close to GND). Do not put 5 V on it.
- Ribbon HDMI kit (Adafruit DIY): contacts facing up, the same side as the connector, on both ends.
  Flipped at one end it reverses power into the board.
