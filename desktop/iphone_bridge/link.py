"""Connection to the ESP32 dongle over its USB-serial port."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Dict, List, Optional

from .protocol import Mode, encode_mode, encode_ping, encode_release_all, parse_status_line

log = logging.getLogger(__name__)

BAUD = 460800
# USB-serial chips found on common ESP32 boards
KNOWN_VIDS = {0x303A: "Espressif", 0x10C4: "Silicon Labs CP210x", 0x1A86: "WCH CH340/CH343", 0x0403: "FTDI"}

StatusCallback = Callable[[str, Dict[str, str]], None]


def find_ports() -> List[dict]:
    """List serial ports, likely ESP32 boards first."""
    try:
        from serial.tools import list_ports
    except ImportError:  # pragma: no cover
        return []
    ports = []
    for p in list_ports.comports():
        ports.append({
            "device": p.device,
            "description": p.description or "",
            "vid": p.vid,
            "likely_esp32": p.vid in KNOWN_VIDS,
            "chip": KNOWN_VIDS.get(p.vid, ""),
        })
    ports.sort(key=lambda d: (not d["likely_esp32"], d["device"]))
    return ports


class Link:
    """Base class: something that frames can be written to."""

    connected = False
    status: Dict[str, str]

    def __init__(self) -> None:
        self.status = {}
        self._callbacks: List[StatusCallback] = []

    def on_status(self, cb: StatusCallback) -> None:
        self._callbacks.append(cb)

    def _emit(self, kind: str, fields: Dict[str, str]) -> None:
        if kind in ("STATUS", "HELLO"):
            self.status.update(fields)
        for cb in list(self._callbacks):
            try:
                cb(kind, fields)
            except Exception:  # pragma: no cover - never let the GUI kill the reader
                log.exception("status callback failed")

    def send(self, data: bytes) -> None:
        raise NotImplementedError

    def set_mode(self, mode: Mode) -> None:
        self.send(encode_mode(mode))

    def release_all(self) -> None:
        self.send(encode_release_all())

    def close(self) -> None:
        pass


class SerialLink(Link):
    def __init__(self, port: str, baud: int = BAUD):
        super().__init__()
        import serial  # imported here so the rest works without pyserial

        self.port = port
        # dsrdtr/rtscts off and DTR/RTS low so opening the port doesn't reset some boards repeatedly
        self._ser = serial.Serial()
        self._ser.port = port
        self._ser.baudrate = baud
        self._ser.timeout = 0.1
        self._ser.write_timeout = 0.2
        self._ser.dtr = False
        self._ser.rts = False
        self._ser.open()
        self._wlock = threading.Lock()
        self._stop = threading.Event()
        self.connected = True
        self.bytes_sent = 0
        self._reader = threading.Thread(target=self._read_loop, name="dongle-reader", daemon=True)
        self._reader.start()

    def _read_loop(self) -> None:
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = self._ser.read(256)
            except Exception as e:  # unplugged
                log.warning("serial read failed: %s", e)
                self.connected = False
                self._emit("DISCONNECTED", {"error": str(e)})
                return
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                parsed = parse_status_line(line.decode("utf-8", "replace"))
                if parsed:
                    self._emit(*parsed)
            if len(buf) > 4096:
                buf = buf[-512:]

    def send(self, data: bytes) -> None:
        if not self.connected:
            return
        with self._wlock:
            try:
                self._ser.write(data)
                self.bytes_sent += len(data)
            except Exception as e:
                log.warning("serial write failed: %s", e)
                self.connected = False
                self._emit("DISCONNECTED", {"error": str(e)})

    def close(self) -> None:
        self._stop.set()
        try:
            self.send(encode_release_all())
            time.sleep(0.02)
            self._ser.close()
        except Exception:
            pass
        self.connected = False


class DryRunLink(Link):
    """No hardware: records frames (used by tests and `--dry-run`)."""

    def __init__(self, echo: Optional[Callable[[bytes], None]] = None):
        super().__init__()
        self.connected = True
        self.frames: List[bytes] = []
        self._echo = echo
        self.status = {"mode": "dry_run", "connected": "0"}

    def send(self, data: bytes) -> None:
        self.frames.append(data)
        if self._echo:
            self._echo(data)


def probe(port: str, timeout: float = 2.5) -> Optional[Dict[str, str]]:
    """Open a port and wait for the dongle's HELLO/STATUS line. Returns its fields or None."""
    got: Dict[str, str] = {}
    ev = threading.Event()
    try:
        link = SerialLink(port)
    except Exception as e:
        log.debug("probe %s failed: %s", port, e)
        return None

    def cb(kind: str, fields: Dict[str, str]) -> None:
        if kind in ("STATUS", "HELLO", "PONG"):
            got.update(fields)
            ev.set()

    link.on_status(cb)
    link.send(encode_ping(b"IB"))
    ev.wait(timeout)
    link._stop.set()
    try:
        link._ser.close()
    except Exception:
        pass
    return got or None


def auto_connect() -> Optional[SerialLink]:
    for p in find_ports():
        if probe(p["device"]) is not None:
            return SerialLink(p["device"])
    return None
