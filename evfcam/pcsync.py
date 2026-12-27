"""Setup > Sync to PC: copy new photos to a shared folder on the PC (Windows file sharing, SMB).

Photos land in date folders, the same layout as the PC's own sync script, so both can be used:
    \\\\PC\\PiCamEVF\\2026-12-27\\20261227_011704.jpg
A file already there with the same size is skipped; nothing is ever deleted. Each file is written
under a temporary name and renamed when complete, so a cut-off copy never looks finished.

The share and its login live in ~/.config/evfcam/pc_share.json (readable only by you), written
by tools/setup_pc_share.py. Needs the smbprotocol package (pip install smbprotocol).
"""
import json
import os
import re
import threading
import time

CONF = os.path.expanduser("~/.config/evfcam/pc_share.json")
EXTS = (".jpg", ".jpeg", ".dng")


def load(path=CONF):
    try:
        with open(path) as f:
            c = json.load(f)
        return c if all(c.get(k) for k in ("server", "share", "username")) else None
    except (OSError, ValueError):
        return None


def save(conf, path=CONF):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(conf, f, indent=2)


def day_folder(name):
    m = re.match(r"(\d{4})(\d{2})(\d{2})_", name)
    return f"{m[1]}-{m[2]}-{m[3]}" if m else "undated"


def local_photos(photos_dir, settle_s=5):
    """(name, size) of finished photos, oldest first."""
    now = time.time()
    out = []
    try:
        entries = sorted(os.scandir(photos_dir), key=lambda e: e.name)
    except OSError:
        return out
    for e in entries:
        if e.is_file() and e.name.lower().endswith(EXTS):
            st = e.stat()
            if now - st.st_mtime >= settle_s:
                out.append((e.name, st.st_size))
    return out


class PcSync:
    def __init__(self, photos_dir, conf_path=CONF):
        self.photos_dir = photos_dir
        self.conf_path = conf_path
        self.busy = False
        self.status = ""

    def configured(self):
        return load(self.conf_path) is not None

    def start(self, report):
        """Copy in the background; report(text) is called with progress and the result."""
        if self.busy:
            report("Sync already running")
            return
        self.busy = True
        threading.Thread(target=self._run, args=(report,), daemon=True, name="pcsync").start()

    def _run(self, report):
        try:
            report(self.sync(report))
        except Exception as e:                        # never take the camera down
            report(f"Sync failed: {e}"[:60])
            print("pc sync failed:", repr(e), flush=True)
        finally:
            self.busy = False

    def sync(self, report=lambda t: None):
        conf = load(self.conf_path)
        if conf is None:
            return "Set up PC sync first (tools/setup_pc_share.py)"
        try:
            import smbclient
            from smbprotocol.exceptions import SMBException
        except ImportError:
            return "Sync needs: pip install smbprotocol"
        server, share = conf["server"], conf["share"].strip("\\/")
        report("Connecting to PC...")
        try:
            smbclient.register_session(server, username=conf["username"], password=conf.get("password", ""),
                                       connection_timeout=5)
        except (SMBException, OSError, ValueError) as e:
            print("pc sync: can't reach", server, repr(e), flush=True)
            return "PC not found" if isinstance(e, (OSError, ValueError)) else "PC login failed"
        root = f"\\\\{server}\\{share}"
        todo, remote = [], {}
        for name, size in local_photos(self.photos_dir):
            day = day_folder(name)
            if day not in remote:
                remote[day] = {}
                try:
                    for e in smbclient.scandir(f"{root}\\{day}"):
                        if e.is_file():
                            remote[day][e.name] = e.stat().st_size
                except (SMBException, OSError):
                    pass                              # folder not there yet
            if remote[day].get(name) != size:
                todo.append((name, day))
        if not todo:
            return "PC up to date"
        made = set()
        for i, (name, day) in enumerate(todo, 1):
            report(f"Sync {i}/{len(todo)}")
            folder = f"{root}\\{day}"
            if day not in made:
                smbclient.makedirs(folder, exist_ok=True)
                made.add(day)
            tmp, final = f"{folder}\\.{name}.part", f"{folder}\\{name}"
            with open(os.path.join(self.photos_dir, name), "rb") as src, smbclient.open_file(tmp, mode="wb") as dst:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    dst.write(chunk)
            smbclient.replace(tmp, final)
        print(f"pc sync: copied {len(todo)} to {root}", flush=True)
        return f"Copied {len(todo)} photo{'s' if len(todo) != 1 else ''} to PC"
