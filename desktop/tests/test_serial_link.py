"""SerialLink against a fake dongle on a pseudo-terminal (Linux/macOS)."""
import os
import sys
import threading
import time

import pytest

from iphone_bridge.protocol import FrameParser, GamepadState, Msg

pytestmark = pytest.mark.skipif(sys.platform.startswith("win"), reason="needs a pty")


def test_serial_link_with_fake_dongle():
    pytest.importorskip("serial")
    import tty

    from iphone_bridge.link import SerialLink

    master, slave = os.openpty()
    tty.setraw(master)
    tty.setraw(slave)
    received = []
    stop = threading.Event()

    def dongle():
        parser = FrameParser()
        while not stop.is_set():
            try:
                data = os.read(master, 256)
            except OSError:
                return
            for f in parser.feed(data):
                received.append(f)
                if f.type == Msg.PING:
                    os.write(master, b"@IB HELLO fw=1.0.0 board=esp32s3 mode=xbox_ble usb_hid=1\n")
                    os.write(master, b"@IB PONG " + f.payload.hex().encode() + b"\n")

    t = threading.Thread(target=dongle, daemon=True)
    t.start()
    link = SerialLink(os.ttyname(slave))
    events = []
    link.on_status(lambda k, f: events.append((k, f)))
    link.send(GamepadState(buttons=1).encode())
    from iphone_bridge.protocol import encode_ping

    link.send(encode_ping(b"hi"))
    deadline = time.time() + 2
    while time.time() < deadline and not any(k == "PONG" for k, _ in events):
        time.sleep(0.02)
    stop.set()
    link._stop.set()
    assert any(k == "HELLO" for k, _ in events) and link.status["mode"] == "xbox_ble"
    assert any(k == "PONG" and f["args"] == ["6869"] for k, f in events)
    assert received[0].type == Msg.GAMEPAD
    os.close(master)
