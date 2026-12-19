"""Serial protocol between the laptop app and the ESP32 dongle.

Mirrors firmware/src/ib_protocol.h exactly. Frame layout (little-endian):

    0xA5 0x5A | type (1) | len (1) | payload (len) | crc8 (1)

crc8 is CRC-8 (poly 0x07, init 0) over type, len and payload.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Iterator, List, Optional, Tuple

SYNC = b"\xA5\x5A"
MAX_PAYLOAD = 32


class Msg(IntEnum):
    GAMEPAD = 0x01
    KEYBOARD = 0x02
    MOUSE = 0x03
    TAP = 0x04
    MODE = 0x05
    PING = 0x06
    RELEASE_ALL = 0x07
    TAP_CONFIG = 0x08


class Mode(IntEnum):
    XBOX_BLE = 0
    KBM_BLE = 1
    KBM_USB = 2

    @property
    def key(self) -> str:
        return {Mode.XBOX_BLE: "xbox_ble", Mode.KBM_BLE: "kbm_ble", Mode.KBM_USB: "kbm_usb"}[self]

    @classmethod
    def from_key(cls, key: str) -> "Mode":
        for m in cls:
            if m.key == key:
                return m
        raise ValueError(f"unknown mode {key!r}; use xbox_ble, kbm_ble or kbm_usb")


# Xbox button bits, same values as the firmware (IB_BTN_*).
BUTTON_BITS = {
    "A": 0x0001,
    "B": 0x0002,
    "X": 0x0008,
    "Y": 0x0010,
    "LB": 0x0040,
    "RB": 0x0080,
    "VIEW": 0x0400,
    "MENU": 0x0800,
    "HOME": 0x1000,
    "LS": 0x2000,
    "RS": 0x4000,
}

# Hat (d-pad) values: 0 none, 1 north, clockwise to 8 north-west.
_HAT = {
    (0, -1): 1, (1, -1): 2, (1, 0): 3, (1, 1): 4,
    (0, 1): 5, (-1, 1): 6, (-1, 0): 7, (-1, -1): 8,
}

TAP_FLAG_HOME = 0x01
TAP_ACTION_CLICK = 0x00
TAP_ACTION_DOWN = 0x02
TAP_ACTION_UP = 0x04
TAP_ACTION_MOVE = 0x06


def hat_from_dirs(up: bool, down: bool, left: bool, right: bool) -> int:
    x = (1 if right else 0) - (1 if left else 0)
    y = (1 if down else 0) - (1 if up else 0)
    return _HAT.get((x, y), 0)


def crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode(msg_type: int, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too long")
    body = bytes([int(msg_type), len(payload)]) + payload
    return SYNC + body + bytes([crc8(body)])


def _clamp(v: float, lo: int, hi: int) -> int:
    return int(max(lo, min(hi, round(v))))


@dataclass
class GamepadState:
    buttons: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    lt: int = 0
    rt: int = 0
    hat: int = 0
    share: bool = False

    def encode(self) -> bytes:
        payload = struct.pack(
            "<HhhhhHHBB",
            self.buttons & 0xFFFF,
            _clamp(self.lx, -32768, 32767),
            _clamp(self.ly, -32768, 32767),
            _clamp(self.rx, -32768, 32767),
            _clamp(self.ry, -32768, 32767),
            _clamp(self.lt, 0, 1023),
            _clamp(self.rt, 0, 1023),
            self.hat & 0xFF,
            1 if self.share else 0,
        )
        return encode(Msg.GAMEPAD, payload)


@dataclass
class KeyboardState:
    modifiers: int = 0
    keys: Tuple[int, ...] = ()

    def encode(self) -> bytes:
        keys = list(self.keys)[:6] + [0] * (6 - min(6, len(self.keys)))
        return encode(Msg.KEYBOARD, bytes([self.modifiers & 0xFF] + keys))


@dataclass
class MouseReport:
    buttons: int = 0
    dx: int = 0
    dy: int = 0
    wheel: int = 0

    def encode(self) -> bytes:
        return encode(
            Msg.MOUSE,
            struct.pack("<Bhhb", self.buttons & 0xFF, _clamp(self.dx, -32768, 32767),
                        _clamp(self.dy, -32768, 32767), _clamp(self.wheel, -128, 127)),
        )


@dataclass
class Tap:
    x: int
    y: int
    hold_ms: int = 40
    flags: int = TAP_FLAG_HOME | TAP_ACTION_CLICK

    def encode(self) -> bytes:
        return encode(Msg.TAP, struct.pack("<HHHB", _clamp(self.x, 0, 65535), _clamp(self.y, 0, 65535),
                                           _clamp(self.hold_ms, 0, 65535), self.flags & 0xFF))


@dataclass
class TapConfig:
    step: int = 10
    interval_ms: int = 8
    home_reports: int = 25

    def encode(self) -> bytes:
        return encode(Msg.TAP_CONFIG, bytes([_clamp(self.step, 1, 127), _clamp(self.interval_ms, 1, 255),
                                             _clamp(self.home_reports, 1, 255)]))


def encode_mode(mode: Mode) -> bytes:
    return encode(Msg.MODE, bytes([int(mode)]))


def encode_release_all() -> bytes:
    return encode(Msg.RELEASE_ALL)


def encode_ping(token: bytes = b"") -> bytes:
    return encode(Msg.PING, token[:4])


@dataclass
class Frame:
    type: int
    payload: bytes


@dataclass
class FrameParser:
    """Incremental parser (used by tests and the loopback simulator)."""

    _buf: bytearray = field(default_factory=bytearray)
    crc_errors: int = 0

    def feed(self, data: bytes) -> Iterator[Frame]:
        self._buf.extend(data)
        while True:
            i = self._buf.find(SYNC)
            if i < 0:
                # keep a trailing 0xA5 that may start the next sync
                del self._buf[: max(0, len(self._buf) - 1)]
                return
            del self._buf[:i]
            if len(self._buf) < 4:
                return
            length = self._buf[3]
            if length > MAX_PAYLOAD:
                del self._buf[:2]
                continue
            total = 4 + length + 1
            if len(self._buf) < total:
                return
            body = bytes(self._buf[2 : 4 + length])
            crc = self._buf[4 + length]
            del self._buf[:total]
            if crc8(body) != crc:
                self.crc_errors += 1
                continue
            yield Frame(body[0], body[2:])


def decode_gamepad(payload: bytes) -> GamepadState:
    b, lx, ly, rx, ry, lt, rt, hat, share = struct.unpack("<HhhhhHHBB", payload[:16])
    return GamepadState(b, lx, ly, rx, ry, lt, rt, hat, bool(share))


def parse_status_line(line: str) -> Optional[Tuple[str, dict]]:
    """Parse a dongle text line such as '@IB STATUS mode=xbox_ble connected=1'."""
    line = line.strip()
    if not line.startswith("@IB "):
        return None
    parts = line[4:].split()
    if not parts:
        return None
    kind, fields = parts[0], {}
    rest: List[str] = []
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            fields[k] = v
        else:
            rest.append(p)
    if rest:
        fields["args"] = rest
    return kind, fields
