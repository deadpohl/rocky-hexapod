# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
gc9a01.py -- Minimal GC9A01 driver (round 240x240 screen, 4-wire SPI) for
Raspberry Pi.

SPI via spidev, GPIO (DC/RST/BL) via lgpio. Write only (MISO unused).
Default wiring (BCM): SCLK=11, MOSI=10, CS=CE0(GPIO8), DC=25, RST=27, BL=18.

Dependencies (system packages, not the venv): python3-spidev python3-lgpio
python3-numpy. Run with the system python3.
"""
import time
import numpy as np
import spidev
import lgpio

# --- Registres / commandes GC9A01 ---
_SLPOUT = 0x11
_DISPON = 0x29
_CASET  = 0x2A
_RASET  = 0x2B
_RAMWR  = 0x2C

WIDTH = 240
HEIGHT = 240

# "Magic" GC9A01 init sequence (registers mostly undocumented, taken from
# reference Arduino/MicroPython drivers, proven to work).
_INIT = [
    (0xEF, b""),
    (0xEB, b"\x14"),
    (0xFE, b""),
    (0xEF, b""),
    (0xEB, b"\x14"),
    (0x84, b"\x40"),
    (0x85, b"\xFF"),
    (0x86, b"\xFF"),
    (0x87, b"\xFF"),
    (0x88, b"\x0A"),
    (0x89, b"\x21"),
    (0x8A, b"\x00"),
    (0x8B, b"\x80"),
    (0x8C, b"\x01"),
    (0x8D, b"\x01"),
    (0x8E, b"\xFF"),
    (0x8F, b"\xFF"),
    (0xB6, b"\x00\x20"),
    (0x36, b"\x08"),   # MADCTL: BGR order
    (0x3A, b"\x05"),   # COLMOD: 16 bits/pixel (RGB565)
    (0x90, b"\x08\x08\x08\x08"),
    (0xBD, b"\x06"),
    (0xBC, b"\x00"),
    (0xFF, b"\x60\x01\x04"),
    (0xC3, b"\x13"),
    (0xC4, b"\x13"),
    (0xC9, b"\x22"),
    (0xBE, b"\x11"),
    (0xE1, b"\x10\x0E"),
    (0xDF, b"\x21\x0C\x02"),
    (0xF0, b"\x45\x09\x08\x08\x26\x2A"),
    (0xF1, b"\x43\x70\x72\x36\x37\x6F"),
    (0xF2, b"\x45\x09\x08\x08\x26\x2A"),
    (0xF3, b"\x43\x70\x72\x36\x37\x6F"),
    (0xED, b"\x1B\x0B"),
    (0xAE, b"\x77"),
    (0xCD, b"\x63"),
    (0x70, b"\x07\x07\x04\x0E\x0F\x09\x07\x08\x03"),
    (0xE8, b"\x34"),
    (0x62, b"\x18\x0D\x71\xED\x70\x70\x18\x0F\x71\xEF\x70\x70"),
    (0x63, b"\x18\x11\x71\xF1\x70\x70\x18\x13\x71\xF3\x70\x70"),
    (0x64, b"\x28\x29\xF1\x01\xF1\x00\x07"),
    (0x66, b"\x3C\x00\xCD\x67\x45\x45\x10\x00\x00\x00"),
    (0x67, b"\x00\x3C\x00\x00\x00\x01\x54\x10\x32\x98"),
    (0x74, b"\x10\x85\x80\x00\x00\x4E\x00"),
    (0x98, b"\x3E\x07"),
    (0x35, b""),       # Tearing Effect ON
    (0x21, b""),       # Inversion ON (required on GC9A01)
]


class GC9A01:
    def __init__(self, spi_bus=0, spi_dev=0, dc=25, rst=27, bl=18,
                 gpiochip=0, speed_hz=80_000_000, swap_rb=False, rotate=1):
        self.dc, self.rst, self.bl = dc, rst, bl
        self.swap_rb = swap_rb
        # rotate: number of quarter turns applied in SOFTWARE to the
        # content (clockwise, facing the screen) before sending it to the
        # panel. Square 240x240 panel -> a 90 degree rotation stays
        # 240x240, no CASET/RASET window to change. Default 1: the module
        # is mounted rotated 90 degrees in the top shell to fit it.
        self.rotate = rotate % 4
        self._h = lgpio.gpiochip_open(gpiochip)
        for pin in (dc, rst, bl):
            lgpio.gpio_claim_output(self._h, pin, 0)
        self.spi = spidev.SpiDev()
        self.spi.open(spi_bus, spi_dev)
        self.spi.mode = 0
        self.spi.max_speed_hz = speed_hz
        self._reset()
        self._init_display()
        self.backlight(True)

    def _gpio(self, pin, val):
        lgpio.gpio_write(self._h, pin, 1 if val else 0)

    def _reset(self):
        self._gpio(self.rst, 1); time.sleep(0.05)
        self._gpio(self.rst, 0); time.sleep(0.05)
        self._gpio(self.rst, 1); time.sleep(0.15)

    def _cmd(self, c):
        self._gpio(self.dc, 0)
        self.spi.writebytes([c])

    def _data(self, d):
        self._gpio(self.dc, 1)
        if d:
            self.spi.writebytes2(d)

    def _init_display(self):
        for cmd, data in _INIT:
            self._cmd(cmd)
            if data:
                self._data(data)
        self._cmd(_SLPOUT); time.sleep(0.12)
        self._cmd(_DISPON); time.sleep(0.02)

    def _set_window(self, x0, y0, x1, y1):
        self._cmd(_CASET)
        self._data(bytes([x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF]))
        self._cmd(_RASET)
        self._data(bytes([y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF]))
        self._cmd(_RAMWR)

    def backlight(self, on):
        self._gpio(self.bl, 1 if on else 0)

    def blit(self, rgb):
        """rgb: ndarray (240,240,3) uint8 -> full screen send as RGB565 big-endian."""
        if self.rotate:
            rgb = np.rot90(rgb, k=-self.rotate)
        ri, bi = (2, 0) if self.swap_rb else (0, 2)
        r = (rgb[..., ri].astype(np.uint16) >> 3) << 11
        g = (rgb[..., 1].astype(np.uint16) >> 2) << 5
        b = (rgb[..., bi].astype(np.uint16) >> 3)
        buf = (r | g | b).astype(">u2").tobytes()
        self._set_window(0, 0, WIDTH - 1, HEIGHT - 1)
        self._gpio(self.dc, 1)
        self.spi.writebytes2(buf)

    def blit565(self, buf565):
        """buf565: ndarray (240,240) uint16 already in RGB565 (native order) -> send."""
        if self.rotate:
            buf565 = np.rot90(buf565, k=-self.rotate)
        data = buf565.astype(">u2").tobytes()
        self._set_window(0, 0, WIDTH - 1, HEIGHT - 1)
        self._gpio(self.dc, 1)
        self.spi.writebytes2(data)

    def fill(self, color=(0, 0, 0)):
        img = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
        img[:] = color
        self.blit(img)

    def close(self):
        try:
            self.fill((0, 0, 0))
            self.backlight(False)
        finally:
            self.spi.close()
            lgpio.gpiochip_close(self._h)
