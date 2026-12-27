"""Battery level, from whichever source answers first:

  1. PiSugar (2, 2 Pro, 3) through its pisugar-server daemon: TCP 127.0.0.1:8423, or the
     socket /tmp/pisugar-server.sock. The daemon owns the PiSugar's I2C chip and does the
     voltage-to-percent maths, so we just ask it ("get battery" -> "battery: 87.5").
  2. MAX17048 fuel gauge (Adafruit 5580) on I2C bus 1, address 0x36 (the MVP board).

Read in a background thread every few seconds, so a slow or missing source never stalls the
viewfinder. If nothing answers, the camera simply shows no battery level.
"""
import socket
import threading

ADDR = 0x36
REG_VCELL = 0x02      # 78.125 uV per bit
REG_SOC = 0x04        # high byte = whole percent, low byte = 1/256 percent

PISUGAR_TCP = ("127.0.0.1", 8423)
PISUGAR_UDS = "/tmp/pisugar-server.sock"


def _open_bus(bus):
    try:
        from smbus2 import SMBus
    except ImportError:
        try:
            from smbus import SMBus
        except ImportError:
            return None
    try:
        return SMBus(bus)
    except OSError:
        return None


class PiSugar:
    """Client for pisugar-server's plain-text protocol: one 'get x' line, one 'x: value' reply."""
    name = "PiSugar"

    def __init__(self, timeout=0.5):
        self.timeout = timeout

    def _connect(self):
        try:
            return socket.create_connection(PISUGAR_TCP, timeout=self.timeout)
        except OSError:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(self.timeout)
            s.connect(PISUGAR_UDS)                 # raises OSError if the daemon isn't there
            return s

    def get(self, key):
        with self._connect() as s:
            s.sendall(f"get {key}\n".encode())
            data = b""
            while b"\n" not in data:
                chunk = s.recv(256)
                if not chunk:
                    break
                data += chunk
        line = data.decode(errors="ignore").strip().splitlines()[0]
        k, _, v = line.partition(":")
        if k.strip() != key:
            raise OSError(f"unexpected reply {line!r}")
        return v.strip()

    def read(self):
        """(percent, volts, charging); raises OSError if the daemon doesn't answer."""
        percent = float(self.get("battery"))
        try:
            volts = float(self.get("battery_v"))
        except (OSError, ValueError):
            volts = None
        try:
            plugged = self.get("battery_power_plugged") == "true"
            charging = self.get("battery_charging") == "true"
        except (OSError, ValueError):
            plugged = charging = False
        return percent, volts, plugged or charging


class Max17048:
    name = "fuel gauge"

    def __init__(self, bus):
        self.bus = bus

    def _word(self, reg):
        hi, lo = self.bus.read_i2c_block_data(ADDR, reg, 2)
        return (hi << 8) | lo

    def read(self):
        volts = self._word(REG_VCELL) * 78.125e-6
        percent = self._word(REG_SOC) / 256.0
        return percent, volts, False             # this gauge can't tell whether it's charging


class Battery:
    def __init__(self, bus=1, period_s=10.0, enabled=True, sources=None):
        self.percent = None      # 0..100, or None if unknown
        self.volts = None
        self.charging = False    # on external power (PiSugar only)
        self.period_s = period_s
        self._stop = threading.Event()
        self._bus = None
        if sources is None and enabled:
            sources = [PiSugar()]
            self._bus = _open_bus(bus)
            if self._bus is not None:
                sources.append(Max17048(self._bus))
        self.sources = sources or []
        self.source = None       # the one that answered
        if self.sources:
            self._read()
            threading.Thread(target=self._loop, daemon=True, name="battery").start()

    def _read(self):
        order = [self.source] + [s for s in self.sources if s is not self.source] if self.source else self.sources
        for src in order:
            try:
                p, v, c = src.read()
            except (OSError, ValueError, IndexError):
                continue
            self.percent, self.volts, self.charging = max(0.0, min(100.0, p)), v, c
            self.source = src
            return True
        self.percent = self.volts = None
        self.charging = False
        return False

    def _loop(self):
        while not self._stop.wait(self.period_s):
            self._read()

    def text(self):
        if self.percent is None:
            return None
        return ("\u26a1" if self.charging else "") + f"{self.percent:.0f}%"

    def status(self):
        if not self.sources:
            return "battery: off"
        if self.percent is None:
            return ("battery: none found (PiSugar: is pisugar-server running?  "
                    "fuel gauge: enable I2C, install python3-smbus2, battery plugged in?)")
        v = f"  {self.volts:.2f} V" if self.volts else ""
        return f"battery: {self.source.name} {self.percent:.0f}%{v}" + ("  charging" if self.charging else "")

    def close(self):
        self._stop.set()
        if self._bus is not None:
            try:
                self._bus.close()
            except OSError:
                pass
