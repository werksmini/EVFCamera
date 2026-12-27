#!/bin/sh
# Start the camera app at boot as a systemd service (evfcam.service).
#
#   cd ~/evfpi/EVFCamera && sh tools/install_autostart.sh            # install and start
#   sh tools/install_autostart.sh --remove                           # undo
#
# Run it from the shell you normally start the app from (with your venv active), so the
# service uses the same python3. Afterwards:
#   sudo systemctl stop evfcam       before running  python3 -m evfcam  by hand (the camera is busy)
#   sudo systemctl start evfcam      to hand it back
#   journalctl -u evfcam -f          to see its output
set -e
SERVICE=/etc/systemd/system/evfcam.service

if [ "$1" = "--remove" ]; then
    sudo systemctl disable --now evfcam 2>/dev/null || true
    sudo rm -f "$SERVICE" /etc/sudoers.d/evfcam-power
    sudo systemctl daemon-reload
    echo "autostart removed"
    exit 0
fi

REPO=$(cd "$(dirname "$0")/.." && pwd)
PY=$(command -v python3)
USER_NAME=$(id -un)
"$PY" -c "import picamera2" || { echo "this python3 ($PY) can't import picamera2"; exit 1; }

sudo tee "$SERVICE" > /dev/null <<UNIT
[Unit]
Description=EVFCamera
After=systemd-user-sessions.service
StartLimitIntervalSec=60
StartLimitBurst=5

[Service]
User=$USER_NAME
WorkingDirectory=$REPO
ExecStart=$PY -m evfcam
Environment=PYTHONUNBUFFERED=1
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT

# Let the menu's Shut down and Reboot work without a password (only these two commands).
RULE=/etc/sudoers.d/evfcam-power
printf '%s ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot\n' "$USER_NAME" \
    | sudo tee "$RULE.tmp" > /dev/null
sudo chmod 440 "$RULE.tmp"
if sudo visudo -cf "$RULE.tmp" > /dev/null; then sudo mv "$RULE.tmp" "$RULE"; else sudo rm -f "$RULE.tmp"; echo "sudo rule not added"; fi

sudo systemctl daemon-reload
sudo systemctl enable --now evfcam
echo "installed: $SERVICE"
echo "python: $PY   repo: $REPO   user: $USER_NAME"
systemctl --no-pager --lines=5 status evfcam || true
