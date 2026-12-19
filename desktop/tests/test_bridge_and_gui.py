import os
import time

import pytest

from iphone_bridge.bridge import Bridge
from iphone_bridge.link import DryRunLink
from iphone_bridge.profile import BUILTIN_DIR, load_profile
from iphone_bridge.protocol import BUTTON_BITS, FrameParser, Msg, decode_gamepad


def test_bridge_loop_sends_live_state_and_releases_on_stop():
    link = DryRunLink()
    b = Bridge(link, load_profile(BUILTIN_DIR / "shooter.json"))
    b.start()
    b.set_capturing(True)
    b.key("Space", True)
    time.sleep(0.05)
    b.set_capturing(False)
    b.stop()
    parsed = [f for raw in link.frames for f in FrameParser().feed(raw)]
    pads = [decode_gamepad(f.payload) for f in parsed if f.type == Msg.GAMEPAD]
    assert any(p.buttons & BUTTON_BITS["A"] for p in pads)
    assert parsed[-1].type == Msg.RELEASE_ALL


def test_gui_builds_offscreen(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    try:
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
    except ImportError as e:  # missing system Qt libraries
        pytest.skip(str(e))
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path))
    from iphone_bridge.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    w.show()
    app.processEvents()
    assert w.profile_combo.count() >= 6
    # switching profile updates the engine
    idx = w.profile_combo.findData("racing")
    w.profile_combo.setCurrentIndex(idx)
    app.processEvents()
    assert w.bridge.engine.profile.name.startswith("Racing")
    w.close()
