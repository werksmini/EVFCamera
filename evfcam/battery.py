"""Battery level from the MAX17048 fuel gauge (Adafruit 5580) on I2C bus 1, address 0x36.

Read in a background thread every few seconds, so a slow or missing gauge never stalls the
viewfinder. If there's no I2C library, no bus, or no gauge, the camera simply shows no battery level.
The gauge is powered by the battery itself: with no battery plugged into it, it won't answer.
"""
import threading
import time

ADDR = 0x36
REG_VCELL = 0x02      # 78.125 uV per bit
REG_SOC = 0x04        # high byte = whole percent, low byte = 1/256 percent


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


class Battery:
    def __init__(self, bus=1, period_s=10.0, enabled=True):
        self.percent = None      # 0..100, or None if unknown
        self.volts = None
        self.period_s = period_s
        self._stop = threading.Event()
        self._bus = _open_bus(bus) if enabled else None
        self.found = False
        if self._bus is not None:
            self.found = self._read()
            threading.Thread(target=self._loop, daemon=True, name="battery").start()

    def _word(self, reg):
        hi, lo = self._bus.read_i2c_block_data(ADDR, reg, 2)
        return (hi << 8) | lo

    def _read(self):
        try:
            self.volts = self._word(REG_VCELL) * 78.125e-6
            self.percent = max(0.0, min(100.0, self._word(REG_SOC) / 256.0))
            return True
        except OSError:
            self.percent = self.volts = None
            return False

    def _loop(self):
        while not self._stop.wait(self.period_s):
            self._read()

    def text(self):
        return None if self.percent is None else f"{self.percent:.0f}%"

    def status(self):
        if self._bus is None:
            return "battery: no I2C (enable I2C in raspi-config and install python3-smbus2)"
        if self.percent is None:
            return "battery: no fuel gauge answering at 0x36 (is a battery plugged into it?)"
        return f"battery: {self.percent:.0f}%  {self.volts:.2f} V"

    def close(self):
        self._stop.set()
        if self._bus is not None:
            try:
                self._bus.close()
            except OSError:
                pass
