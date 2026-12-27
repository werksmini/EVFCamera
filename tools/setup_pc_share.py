#!/usr/bin/env python3
"""Set up Setup > Sync to PC: ask for the PC's shared folder and login, test it, save it.

    python3 tools/setup_pc_share.py
    python3 tools/setup_pc_share.py --test     # just test the saved settings (copies nothing)

Saved in ~/.config/evfcam/pc_share.json, readable only by your user.
"""
import getpass
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from evfcam import pcsync   # noqa: E402

try:
    import smbclient
except ImportError:
    sys.exit("Install the SMB library first:  pip install smbprotocol   (with your venv active)")


def test(conf):
    root = f"\\\\{conf['server']}\\{conf['share']}"
    smbclient.register_session(conf["server"], username=conf["username"], password=conf["password"],
                               connection_timeout=5)
    probe = f"{root}\\.evfcam-test"
    with smbclient.open_file(probe, mode="w") as f:
        f.write("ok")
    smbclient.remove(probe)
    n = sum(1 for _ in smbclient.scandir(root))
    print(f"OK: can write to {root} ({n} items there)")


old = pcsync.load() or {}
if "--test" in sys.argv:
    if not old:
        sys.exit("Nothing saved yet: run without --test")
    test(old)
    sys.exit(0)


def ask(prompt, default=""):
    v = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return v or default


print("The PC's shared folder (Windows: folder Properties > Sharing > Advanced Sharing).")
conf = {
    "server": ask("PC name or IP address", old.get("server", "")),
    "share": ask("Share name", old.get("share", "PiCamEVF")),
    "username": ask("Windows user name (for a Microsoft account, the email address)", old.get("username", "")),
}
pw = getpass.getpass("Windows password (not the PIN; Enter keeps the saved one): ")
conf["password"] = pw or old.get("password", "")
try:
    test(conf)
except Exception as e:
    sys.exit(f"Couldn't use that share: {e}\nNothing saved. Check the name, share and login, and that the PC is on.")
pcsync.save(conf)
print(f"Saved to {pcsync.CONF}. In the camera: Menu > Setup > Sync to PC.")
