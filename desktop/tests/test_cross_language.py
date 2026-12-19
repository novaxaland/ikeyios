"""Frames built by the Python app must decode identically in the firmware's C parser."""
import shutil
import subprocess
from pathlib import Path

import pytest

from iphone_bridge import protocol as P

FW = Path(__file__).resolve().parents[2] / "firmware"


@pytest.fixture(scope="module")
def decoder(tmp_path_factory):
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("no C compiler")
    exe = tmp_path_factory.mktemp("fw") / "decode_stdin"
    subprocess.run([cc, "-std=c11", "-Wall", "-Werror", "-o", str(exe), str(FW / "src/ib_protocol.c"),
                    str(FW / "test_host/decode_stdin.c")], check=True)
    return exe


def test_python_frames_decode_in_firmware(decoder):
    stream = b"".join([
        P.GamepadState(0x4801, -32768, 32767, 100, -100, 1023, 7, 8, True).encode(),
        P.KeyboardState(0x05, (4, 5, 6)).encode(),
        P.MouseReport(3, -1000, 2000, -5).encode(),
        P.Tap(1063, 2376, 40, P.TAP_FLAG_HOME | P.TAP_ACTION_DOWN).encode(),
        P.TapConfig(12, 6, 30).encode(),
        P.encode_mode(P.Mode.KBM_USB),
        b"\xA5\x5A\x01\x10" + b"\x00" * 16 + b"\x00",  # bad CRC
    ])
    out = subprocess.run([str(decoder)], input=stream, capture_output=True, check=True).stdout.decode().splitlines()
    assert out == [
        "GAMEPAD 18433 -32768 32767 100 -100 1023 7 8 1",
        "KEYBOARD 5 4 5 6 0 0 0",
        "MOUSE 3 -1000 2000 -5",
        "TAP 1063 2376 40 3",
        "TAPCFG 12 6 30",
        "OTHER 5 1",
        "CRC_ERRORS 1",
    ]
