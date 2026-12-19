import struct

import pytest

from iphone_bridge import protocol as P


def test_crc8_check_value():
    # CRC-8/SMBUS check value, same as the firmware test
    assert P.crc8(b"123456789") == 0xF4


def test_gamepad_roundtrip_and_layout():
    g = P.GamepadState(buttons=P.BUTTON_BITS["A"] | P.BUTTON_BITS["RB"], lx=-32768, ly=32767, rx=1234,
                       ry=-1234, lt=1023, rt=512, hat=3, share=True)
    frame = g.encode()
    assert frame[:2] == b"\xA5\x5A" and frame[2] == P.Msg.GAMEPAD and frame[3] == 16
    frames = list(P.FrameParser().feed(frame))
    assert len(frames) == 1
    assert P.decode_gamepad(frames[0].payload) == g


def test_values_are_clamped():
    g = P.GamepadState(lx=99999, ry=-99999, lt=5000)
    d = P.decode_gamepad(list(P.FrameParser().feed(g.encode()))[0].payload)
    assert d.lx == 32767 and d.ry == -32768 and d.lt == 1023


def test_parser_resyncs_and_counts_crc_errors():
    good = P.KeyboardState(0x02, (0x04,)).encode()
    bad = bytearray(good)
    bad[-1] ^= 0xFF
    stream = b"\x00\xA5" + good + bytes(bad) + P.encode_release_all()
    parser = P.FrameParser()
    # feed byte by byte like a serial port
    out = []
    for b in stream:
        out.extend(parser.feed(bytes([b])))
    assert [f.type for f in out] == [P.Msg.KEYBOARD, P.Msg.RELEASE_ALL]
    assert parser.crc_errors == 1


def test_mouse_and_tap_encoding_matches_firmware_layout():
    m = P.MouseReport(1, 300, -300, -1).encode()
    assert m[4:10] == struct.pack("<Bhhb", 1, 300, -300, -1)
    t = P.Tap(16, 32, 50, P.TAP_FLAG_HOME).encode()
    assert t[4:11] == bytes([0x10, 0, 0x20, 0, 50, 0, 1])


def test_hat_directions():
    assert P.hat_from_dirs(True, False, False, False) == 1
    assert P.hat_from_dirs(True, False, False, True) == 2
    assert P.hat_from_dirs(False, True, True, False) == 6
    assert P.hat_from_dirs(True, True, False, False) == 0  # opposite keys cancel


def test_status_line_parsing():
    kind, f = P.parse_status_line("@IB STATUS fw=1.0.0 board=esp32s3 mode=xbox_ble connected=1\r")
    assert kind == "STATUS" and f["mode"] == "xbox_ble" and f["connected"] == "1"
    assert P.parse_status_line("boot noise") is None
    kind, f = P.parse_status_line("@IB PONG 4942")
    assert kind == "PONG" and f["args"] == ["4942"]


def test_mode_keys():
    assert P.Mode.from_key("kbm_usb") == P.Mode.KBM_USB
    with pytest.raises(ValueError):
        P.Mode.from_key("nope")
