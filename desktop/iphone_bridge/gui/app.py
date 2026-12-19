"""iPhone Bridge main window (PySide6)."""
from __future__ import annotations

import copy
import logging
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
                               QSlider, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from .. import __version__
from ..bridge import Bridge
from ..link import DryRunLink, Link, SerialLink, find_ports, probe
from ..mirror import MirrorProcess, MirrorSettings, find_uxplay
from ..profile import GAMEPAD_TARGETS, Profile, ProfileError, TapPoint, list_profiles, load_profile, save_profile
from ..protocol import TAP_ACTION_CLICK, TAP_FLAG_HOME, Mode, Tap, TapConfig
from .widgets import ControllerPreview, KeyCaptureDialog, PhoneTapCanvas

log = logging.getLogger(__name__)

MODE_LABELS = {
    "xbox_ble": "Controller (Bluetooth, Xbox layout)",
    "kbm_ble": "Keyboard + mouse (Bluetooth)",
    "kbm_usb": "Keyboard + mouse (USB cable, ESP32-S3)",
}

STYLE = """
QWidget { background: #0d1117; color: #e6edf3; font-size: 13px; }
QListWidget#nav { background: #010409; border: none; padding-top: 8px; }
QListWidget#nav::item { padding: 12px 18px; border-radius: 8px; margin: 2px 8px; }
QListWidget#nav::item:selected { background: #1f2630; color: #ffffff; }
QGroupBox { border: 1px solid #30363d; border-radius: 10px; margin-top: 14px; padding: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #c9d1d9; }
QPushButton { background: #21262d; border: 1px solid #3d444d; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { background: #2d333b; }
QPushButton#primary { background: #c9d1d9; color: #0d1117; font-weight: 600; border: none; }
QPushButton#primary:checked { background: #58a6ff; color: #0d1117; }
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTableWidget {
  background: #161b22; border: 1px solid #30363d; border-radius: 6px; padding: 4px; }
QHeaderView::section { background: #161b22; border: none; padding: 6px; color: #8b949e; }
QLabel#muted { color: #8b949e; }
QLabel#title { font-size: 20px; font-weight: 700; letter-spacing: 1px; }
QLabel#pill { border-radius: 10px; padding: 3px 10px; background: #21262d; }
QCheckBox { spacing: 8px; padding-left: 6px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #8b949e; border-radius: 4px; background: #161b22; }
QCheckBox::indicator:checked { background: #58a6ff; border-color: #58a6ff; }
"""


class StatusBus(QObject):
    """Moves dongle status lines from the serial thread to the GUI thread."""

    status = Signal(str, dict)
    mirror_log = Signal(str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"iPhone Bridge {__version__}")
        self.resize(1080, 700)
        self.settings = QSettings("NOVAX STUDIO", "iPhone Bridge")
        self.bus = StatusBus()
        self.bus.status.connect(self._on_status)
        self.bus.mirror_log.connect(self._on_mirror_log)

        self.link: Link = DryRunLink()
        self.profile: Profile = self._initial_profile()
        self.bridge = Bridge(self.link, self.profile, on_state=self._store_state)
        self.bridge.start()
        self._latest_state = None
        self.capture = None
        self.mirror = MirrorProcess(on_log=self.bus.mirror_log.emit)

        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.nav = QListWidget(objectName="nav")
        self.nav.setFixedWidth(190)
        self.pages = QStackedWidget()
        for name, page in (("Home", self._page_home()), ("Buttons", self._page_buttons()),
                           ("Mouse aim", self._page_mouse()), ("Tap points", self._page_taps()),
                           ("Screen mirror", self._page_mirror()), ("Help", self._page_help())):
            self.nav.addItem(name)
            self.pages.addWidget(page)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)
        lay.addWidget(self.nav)
        lay.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.setStyleSheet(STYLE)

        self._load_profile_into_ui()
        self._refresh_ports()
        self.preview_timer = QTimer(self, interval=33, timeout=self._update_preview)
        self.preview_timer.start()
        self._start_capture_hooks()

    # ================================================================ pages
    def _header(self, text: str, sub: str = "") -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 6)
        t = QLabel(text, objectName="title")
        v.addWidget(t)
        if sub:
            s = QLabel(sub, objectName="muted")
            s.setWordWrap(True)
            v.addWidget(s)
        return w

    def _page_home(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(self._header("iPhone Bridge", "by NOVAX STUDIO · play iPhone games with your laptop keyboard and mouse"))

        top = QHBoxLayout()
        # dongle
        g = QGroupBox("Dongle")
        f = QFormLayout(g)
        row = QHBoxLayout()
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(220)
        refresh = QPushButton("↻")
        refresh.setToolTip("Look for serial ports again")
        refresh.clicked.connect(self._refresh_ports)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self._toggle_connect)
        row.addWidget(self.port_combo, 1)
        row.addWidget(refresh)
        row.addWidget(self.connect_btn)
        f.addRow("Port", row)
        self.lbl_fw = QLabel("—")
        self.lbl_mode = QLabel("—")
        self.lbl_phone = QLabel("not connected", objectName="pill")
        f.addRow("Firmware", self.lbl_fw)
        f.addRow("Dongle mode", self.lbl_mode)
        f.addRow("iPhone", self.lbl_phone)
        top.addWidget(g, 1)

        # profile
        g2 = QGroupBox("Profile")
        f2 = QFormLayout(g2)
        self.profile_combo = QComboBox()
        self.profile_combo.currentIndexChanged.connect(self._profile_chosen)
        f2.addRow("Game profile", self.profile_combo)
        self.lbl_profile_mode = QLabel("")
        self.lbl_profile_desc = QLabel("", objectName="muted")
        self.lbl_profile_desc.setWordWrap(True)
        f2.addRow("Needs mode", self.lbl_profile_mode)
        f2.addRow(self.lbl_profile_desc)
        btns = QHBoxLayout()
        b_save = QPushButton("Save")
        b_save.clicked.connect(lambda: self._save_profile(False))
        b_save_as = QPushButton("Save as…")
        b_save_as.clicked.connect(lambda: self._save_profile(True))
        b_import = QPushButton("Import…")
        b_import.clicked.connect(self._import_profile)
        for b in (b_save, b_save_as, b_import):
            btns.addWidget(b)
        f2.addRow(btns)
        top.addWidget(g2, 1)
        v.addLayout(top)

        # controls
        ctl = QHBoxLayout()
        self.capture_btn = QPushButton("Start capture  (F8)", objectName="primary")
        self.capture_btn.setCheckable(True)
        self.capture_btn.setMinimumHeight(46)
        self.capture_btn.clicked.connect(self._capture_clicked)
        self.mirror_btn = QPushButton("Start screen mirror")
        self.mirror_btn.setMinimumHeight(46)
        self.mirror_btn.clicked.connect(self._toggle_mirror)
        ctl.addWidget(self.capture_btn, 2)
        ctl.addWidget(self.mirror_btn, 1)
        v.addLayout(ctl)
        hint = QLabel("While capture is on, your keyboard and mouse control the iPhone. Press F8 any time to get "
                      "them back.", objectName="muted")
        hint.setWordWrap(True)
        v.addWidget(hint)

        g3 = QGroupBox("Live output")
        gl = QVBoxLayout(g3)
        self.preview = ControllerPreview()
        gl.addWidget(self.preview)
        self.lbl_stats = QLabel("", objectName="muted")
        gl.addWidget(self.lbl_stats)
        v.addWidget(g3, 1)
        return page

    def _page_buttons(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(self._header("Buttons", "Which laptop key presses which controller button. Used in the "
                                 "controller mode. Toggle = press once to hold, again to let go. Turbo = repeats "
                                 "while held (presses per second)."))
        self.lbl_buttons_note = QLabel("", objectName="muted")
        self.lbl_buttons_note.setWordWrap(True)
        v.addWidget(self.lbl_buttons_note)
        self.btn_table = QTableWidget(0, 4)
        self.btn_table.setHorizontalHeaderLabels(["Laptop key", "Controller button", "Toggle", "Turbo /s"])
        self.btn_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.btn_table.verticalHeader().setVisible(False)
        self.btn_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.btn_table.cellDoubleClicked.connect(self._edit_key_cell)
        v.addWidget(self.btn_table, 1)
        row = QHBoxLayout()
        add = QPushButton("Add key…")
        add.clicked.connect(self._add_button_row)
        rm = QPushButton("Remove selected")
        rm.clicked.connect(lambda: [self.btn_table.removeRow(r.row()) for r in
                                    sorted(self.btn_table.selectionModel().selectedRows(), key=lambda i: -i.row())]
                           and self._apply_ui_to_profile())
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        v.addLayout(row)

        g = QGroupBox("Left stick from keys (movement)")
        grid = QGridLayout(g)
        self.stick_edits = {}
        for i, (field, label) in enumerate((("up", "Up"), ("down", "Down"), ("left", "Left"), ("right", "Right"),
                                            ("walk_modifier", "Walk key"))):
            grid.addWidget(QLabel(label), 0, i)
            b = QPushButton("—")
            b.clicked.connect(lambda _=False, f=field: self._pick_stick_key(f))
            grid.addWidget(b, 1, i)
            self.stick_edits[field] = b
        grid.addWidget(QLabel("Walk speed"), 0, 5)
        self.walk_scale = QDoubleSpinBox(minimum=0.1, maximum=1.0, singleStep=0.05, decimals=2)
        self.walk_scale.valueChanged.connect(self._apply_ui_to_profile)
        grid.addWidget(self.walk_scale, 1, 5)
        v.addWidget(g)
        return page

    def _slider(self, lo, hi, scale, on_change):
        s = QSlider(Qt.Horizontal)
        s.setRange(int(lo * scale), int(hi * scale))
        lbl = QLabel()
        lbl.setMinimumWidth(48)

        def changed(val):
            lbl.setText(f"{val / scale:g}")
            on_change()

        s.valueChanged.connect(changed)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(s, 1)
        h.addWidget(lbl)
        s._scale = scale
        s._label = lbl
        return s, w

    def _page_mouse(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(self._header("Mouse aim", "In the controller mode the mouse moves a thumbstick. Raise "
                                 "'dead-zone jump' if small movements do nothing in the game; lower it if aim "
                                 "drifts. Tip: on Windows, turn off 'Enhance pointer precision' for steadier aim."))
        g = QGroupBox("Mouse → stick")
        f = QFormLayout(g)
        self.ms_enabled = QCheckBox("Mouse moves a stick")
        self.ms_enabled.toggled.connect(self._apply_ui_to_profile)
        f.addRow(self.ms_enabled)
        self.ms_target = QComboBox()
        self.ms_target.addItems(["right", "left"])
        self.ms_target.currentIndexChanged.connect(self._apply_ui_to_profile)
        f.addRow("Stick", self.ms_target)
        self.ms_sens, w = self._slider(1, 60, 10, self._apply_ui_to_profile)
        f.addRow("Sensitivity", w)
        self.ms_curve, w = self._slider(0.3, 2.5, 100, self._apply_ui_to_profile)
        f.addRow("Curve (1 = linear)", w)
        self.ms_dz, w = self._slider(0, 0.5, 100, self._apply_ui_to_profile)
        f.addRow("Dead-zone jump", w)
        self.ms_smooth, w = self._slider(0, 0.9, 100, self._apply_ui_to_profile)
        f.addRow("Smoothing", w)
        self.ms_hold, w = self._slider(0, 120, 1, self._apply_ui_to_profile)
        f.addRow("Hold after stop (ms)", w)
        self.ms_invert = QCheckBox("Invert up/down")
        self.ms_invert.toggled.connect(self._apply_ui_to_profile)
        f.addRow(self.ms_invert)
        v.addWidget(g)

        g2 = QGroupBox("Keyboard + mouse modes")
        f2 = QFormLayout(g2)
        self.pass_kb = QCheckBox("Send my typing to the iPhone")
        self.pass_ms = QCheckBox("Move the iPhone pointer with my mouse")
        self.pass_kb.toggled.connect(self._apply_ui_to_profile)
        self.pass_ms.toggled.connect(self._apply_ui_to_profile)
        self.mouse_scale, w = self._slider(0.1, 4, 100, self._apply_ui_to_profile)
        f2.addRow(self.pass_kb)
        f2.addRow(self.pass_ms)
        f2.addRow("Pointer speed", w)
        v.addWidget(g2)
        v.addStretch(1)
        return page

    def _page_taps(self) -> QWidget:
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.setContentsMargins(24, 20, 24, 20)
        left = QVBoxLayout()
        left.addWidget(self._header("Tap points", "Keyboard + mouse modes only. A key 'touches' a spot on the "
                                    "screen using the AssistiveTouch pointer. One finger at a time, portrait "
                                    "screen, and each tap takes a moment, so use it for menus and simple games."))
        self.tap_table = QTableWidget(0, 4)
        self.tap_table.setHorizontalHeaderLabels(["Key", "Action", "Hold ms", "Label"])
        self.tap_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tap_table.verticalHeader().setVisible(False)
        self.tap_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tap_table.itemChanged.connect(self._tap_table_edited)
        self.tap_table.itemSelectionChanged.connect(self._tap_table_selected)
        left.addWidget(self.tap_table, 1)

        cal = QGroupBox("Calibration")
        cf = QFormLayout(cal)
        self.cal_w = QSpinBox(minimum=100, maximum=10000, singleStep=10)
        self.cal_h = QSpinBox(minimum=100, maximum=20000, singleStep=10)
        self.cal_w.valueChanged.connect(self._apply_ui_to_profile)
        self.cal_h.valueChanged.connect(self._apply_ui_to_profile)
        cf.addRow("Screen width (pointer counts)", self.cal_w)
        cf.addRow("Screen height (pointer counts)", self.cal_h)
        row = QHBoxLayout()
        for label, point in (("Test centre", (0.5, 0.5)), ("Test bottom-right", (0.95, 0.95)),
                             ("Test selected", None)):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, xy=point: self._test_tap(xy))
            row.addWidget(b)
        cf.addRow(row)
        how = QLabel("Turn on AssistiveTouch on the iPhone and keep the phone upright. Press 'Test centre': if the "
                     "pointer stops left of the centre, raise the width; above it, raise the height.",
                     objectName="muted")
        how.setWordWrap(True)
        cf.addRow(how)
        left.addWidget(cal)
        outer.addLayout(left, 3)

        self.phone = PhoneTapCanvas()
        self.phone.add_point = self._new_tap_point
        self.phone.changed.connect(self._taps_changed)
        self.phone.selected.connect(lambda i: self.tap_table.selectRow(i))
        outer.addWidget(self.phone, 2)
        return page

    def _page_mirror(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(self._header("Screen mirror", "Shows the iPhone screen on the laptop with AirPlay (UxPlay). "
                                 "Same Wi-Fi for both. On the iPhone: Control Center → Screen Mirroring → the "
                                 "name below."))
        g = QGroupBox("AirPlay receiver")
        f = QFormLayout(g)
        path_row = QHBoxLayout()
        self.ux_path = QLineEdit()
        self.ux_path.setPlaceholderText("uxplay (found automatically if installed)")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_uxplay)
        path_row.addWidget(self.ux_path, 1)
        path_row.addWidget(browse)
        f.addRow("UxPlay program", path_row)
        self.ux_name = QLineEdit()
        f.addRow("Name on the iPhone", self.ux_name)
        self.ux_fps = QSpinBox(minimum=15, maximum=120)
        f.addRow("Max FPS", self.ux_fps)
        self.ux_lowlat = QCheckBox("Lowest delay (no audio/video sync)")
        self.ux_full = QCheckBox("Full screen")
        self.ux_ports = QCheckBox("Fixed network ports (easier firewall rules)")
        for w in (self.ux_lowlat, self.ux_full, self.ux_ports):
            f.addRow(w)
        v.addWidget(g)
        self.ux_found = QLabel("", objectName="muted")
        v.addWidget(self.ux_found)
        self.mirror_log = QPlainTextEdit(readOnly=True)
        self.mirror_log.setMaximumBlockCount(500)
        v.addWidget(self.mirror_log, 1)

        s = self.settings
        self.ux_path.setText(s.value("mirror/exe", ""))
        self.ux_name.setText(s.value("mirror/name", "iPhone Bridge"))
        self.ux_fps.setValue(int(s.value("mirror/fps", 60)))
        self.ux_lowlat.setChecked(s.value("mirror/lowlat", "true") == "true")
        self.ux_full.setChecked(s.value("mirror/full", "false") == "true")
        self.ux_ports.setChecked(s.value("mirror/ports", "false") == "true")
        exe = find_uxplay(self.ux_path.text())
        self.ux_found.setText(f"Found: {exe}" if exe else "UxPlay not found yet. See docs/MIRRORING.md to install it.")
        return page

    def _page_help(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(self._header("How it works"))
        text = QLabel(
            "<b>1. Flash the dongle.</b> ESP32-S3 (recommended) or ESP32 board, see firmware/README.<br><br>"
            "<b>2. Plug it into the laptop</b> (the COM/UART port) and press Connect.<br><br>"
            "<b>3. Pick a profile.</b> The dongle switches to the mode the profile needs and restarts.<br><br>"
            "<b>4. Pair on the iPhone.</b> Settings → Bluetooth → the dongle name. For keyboard + mouse modes, "
            "also turn on Settings → Accessibility → Touch → AssistiveTouch to see a pointer.<br><br>"
            "<b>5. Start the screen mirror</b> and pick it in Control Center → Screen Mirroring.<br><br>"
            "<b>6. Press F8</b> to send your keyboard and mouse to the iPhone. F8 again to get them back.<br><br>"
            "<b>Limits.</b> iOS does not let another device inject touches. The controller mode works only in "
            "games that support controllers, and iOS may not accept the dongle as a controller at all (it "
            "accepts a fixed list of real controllers). Keyboard + mouse modes always pair, and tap points "
            "give single-finger taps in portrait. Read docs/LIMITATIONS.md.")
        text.setWordWrap(True)
        text.setTextFormat(Qt.RichText)
        v.addWidget(text)
        v.addStretch(1)
        return page

    # ================================================================ profile <-> UI
    def _initial_profile(self) -> Profile:
        profiles = list_profiles()
        last = self.settings.value("profile/last", "shooter")
        path = profiles.get(last) or profiles.get("shooter") or next(iter(profiles.values()))
        self._profile_key = path.stem
        return load_profile(path)

    def _load_profile_into_ui(self) -> None:
        self._loading = True
        p = self.profile
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for key, path in list_profiles().items():
            try:
                name = load_profile(path).name
            except ProfileError:
                continue
            self.profile_combo.addItem(name, key)
        idx = self.profile_combo.findData(self._profile_key)
        self.profile_combo.setCurrentIndex(max(0, idx))
        self.profile_combo.blockSignals(False)
        self.lbl_profile_mode.setText(MODE_LABELS.get(p.mode, p.mode))
        self.lbl_profile_desc.setText(p.description)

        self.lbl_buttons_note.setText("" if p.is_gamepad else
                                      "This profile uses a keyboard + mouse mode, so these buttons are not used. "
                                      "See Tap points instead.")
        self.btn_table.setRowCount(0)
        for key, target in p.buttons.items():
            self._insert_button_row(key, target, key in p.toggles, p.turbo.get(key, 0))
        for f, b in self.stick_edits.items():
            b.setText(getattr(p.left_stick, f) or "—")
        self.walk_scale.setValue(p.left_stick.walk_scale)

        ms = p.mouse_stick
        self.ms_enabled.setChecked(ms.enabled)
        self.ms_target.setCurrentText(ms.target)
        for s, val in ((self.ms_sens, ms.sensitivity), (self.ms_curve, ms.curve), (self.ms_dz, ms.deadzone_compensation),
                       (self.ms_smooth, ms.smoothing), (self.ms_hold, ms.hold_ms), (self.mouse_scale, p.mouse_scale)):
            s.setValue(int(round(val * s._scale)))
            s._label.setText(f"{val:g}")
        self.ms_invert.setChecked(ms.invert_y)
        self.pass_kb.setChecked(p.passthrough_keyboard)
        self.pass_ms.setChecked(p.passthrough_mouse)
        self.cal_w.setValue(p.tap_settings.width_counts)
        self.cal_h.setValue(p.tap_settings.height_counts)
        self.phone.points = [copy.copy(t) for t in p.taps]
        self._fill_tap_table()
        self.phone.update()
        self._loading = False

    def _insert_button_row(self, key, target, toggle=False, turbo=0.0):
        r = self.btn_table.rowCount()
        self.btn_table.insertRow(r)
        item = QTableWidgetItem(key)
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        item.setToolTip("Double-click to change the key")
        self.btn_table.setItem(r, 0, item)
        combo = QComboBox()
        combo.addItems(GAMEPAD_TARGETS)
        combo.setCurrentText(target)
        combo.currentIndexChanged.connect(self._apply_ui_to_profile)
        self.btn_table.setCellWidget(r, 1, combo)
        chk = QCheckBox()
        chk.setChecked(toggle)
        chk.toggled.connect(self._apply_ui_to_profile)
        self.btn_table.setCellWidget(r, 2, chk)
        sp = QDoubleSpinBox(minimum=0, maximum=30, singleStep=1, decimals=1)
        sp.setValue(turbo)
        sp.valueChanged.connect(self._apply_ui_to_profile)
        self.btn_table.setCellWidget(r, 3, sp)

    def _apply_ui_to_profile(self, *_):
        if getattr(self, "_loading", False):
            return
        p = copy.deepcopy(self.profile)
        p.buttons, p.toggles, p.turbo = {}, [], {}
        for r in range(self.btn_table.rowCount()):
            key = self.btn_table.item(r, 0).text()
            p.buttons[key] = self.btn_table.cellWidget(r, 1).currentText()
            if self.btn_table.cellWidget(r, 2).isChecked():
                p.toggles.append(key)
            t = self.btn_table.cellWidget(r, 3).value()
            if t > 0:
                p.turbo[key] = t
        for f, b in self.stick_edits.items():
            setattr(p.left_stick, f, "" if b.text() == "—" else b.text())
        p.left_stick.walk_scale = self.walk_scale.value()
        ms = p.mouse_stick
        ms.enabled = self.ms_enabled.isChecked()
        ms.target = self.ms_target.currentText()
        ms.sensitivity = max(0.1, self.ms_sens.value() / self.ms_sens._scale)
        ms.curve = max(0.1, self.ms_curve.value() / self.ms_curve._scale)
        ms.deadzone_compensation = self.ms_dz.value() / self.ms_dz._scale
        ms.smoothing = min(0.9, self.ms_smooth.value() / self.ms_smooth._scale)
        ms.hold_ms = self.ms_hold.value()
        ms.invert_y = self.ms_invert.isChecked()
        p.passthrough_keyboard = self.pass_kb.isChecked()
        p.passthrough_mouse = self.pass_ms.isChecked()
        p.mouse_scale = max(0.05, self.mouse_scale.value() / self.mouse_scale._scale)
        p.tap_settings.width_counts = self.cal_w.value()
        p.tap_settings.height_counts = self.cal_h.value()
        p.taps = [copy.copy(t) for t in self.phone.points]
        try:
            p.normalize_and_validate()
        except ProfileError as e:
            self.statusBar().showMessage(str(e).replace("\n", " "), 8000)
            return
        self.profile = p
        self.bridge.set_profile(p, switch_mode=False)
        self.statusBar().showMessage("Changes are live. Press Save to keep them.", 3000)

    def _profile_chosen(self, idx: int) -> None:
        key = self.profile_combo.itemData(idx)
        if not key:
            return
        try:
            prof = load_profile(list_profiles()[key])
        except ProfileError as e:
            QMessageBox.warning(self, "Profile", str(e))
            return
        self._profile_key = key
        self.settings.setValue("profile/last", key)
        self.profile = prof
        self.bridge.set_profile(prof, switch_mode=True)
        self._load_profile_into_ui()

    def _save_profile(self, as_new: bool) -> None:
        p = self.profile
        if as_new:
            from PySide6.QtWidgets import QInputDialog

            name, ok = QInputDialog.getText(self, "Save profile as", "Profile name:", text=p.name + " (mine)")
            if not ok or not name.strip():
                return
            p = copy.deepcopy(p)
            p.name = name.strip()
        try:
            path = save_profile(p)
        except ProfileError as e:
            QMessageBox.warning(self, "Profile", str(e))
            return
        self._profile_key = path.stem
        self.profile = p
        self._load_profile_into_ui()
        self.statusBar().showMessage(f"Saved to {path}", 5000)

    def _import_profile(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Import profile", "", "Profiles (*.json)")
        if not fn:
            return
        try:
            p = load_profile(fn)
            path = save_profile(p)
        except ProfileError as e:
            QMessageBox.warning(self, "Profile", str(e))
            return
        self._profile_key = path.stem
        self.profile = p
        self.bridge.set_profile(p, switch_mode=True)
        self._load_profile_into_ui()

    # ---------------------------------------------------------------- buttons page helpers
    def _ask_key(self, title="Press a key") -> Optional[str]:
        d = KeyCaptureDialog(self, title)
        if d.exec() and d.result_name:
            return d.result_name
        return None

    def _add_button_row(self) -> None:
        k = self._ask_key("Key to map")
        if not k:
            return
        if k == self.profile.capture_hotkey:
            QMessageBox.information(self, "Buttons", f"{k} turns capture on and off, so it can't be mapped.")
            return
        for r in range(self.btn_table.rowCount()):
            if self.btn_table.item(r, 0).text() == k:
                self.btn_table.selectRow(r)
                return
        self._insert_button_row(k, "A")
        self._apply_ui_to_profile()

    def _edit_key_cell(self, row: int, col: int) -> None:
        if col != 0:
            return
        k = self._ask_key("New key")
        if k:
            self.btn_table.item(row, 0).setText(k)
            self._apply_ui_to_profile()

    def _pick_stick_key(self, field: str) -> None:
        k = self._ask_key(f"Key for {field.replace('_', ' ')}")
        if k:
            self.stick_edits[field].setText(k)
            self._apply_ui_to_profile()

    # ---------------------------------------------------------------- taps page helpers
    def _new_tap_point(self, x: float, y: float) -> Optional[TapPoint]:
        k = self._ask_key("Key for this tap point")
        if not k:
            return None
        return TapPoint(key=k, x=round(x, 3), y=round(y, 3))

    def _fill_tap_table(self) -> None:
        self.tap_table.blockSignals(True)
        self.tap_table.setRowCount(0)
        for t in self.phone.points:
            r = self.tap_table.rowCount()
            self.tap_table.insertRow(r)
            self.tap_table.setItem(r, 0, QTableWidgetItem(t.key))
            self.tap_table.setItem(r, 1, QTableWidgetItem(t.action))
            self.tap_table.setItem(r, 2, QTableWidgetItem(str(t.hold_ms)))
            self.tap_table.setItem(r, 3, QTableWidgetItem(t.label))
        self.tap_table.blockSignals(False)

    def _taps_changed(self) -> None:
        self._fill_tap_table()
        self._apply_ui_to_profile()

    def _tap_table_edited(self, item) -> None:
        r = item.row()
        if r >= len(self.phone.points):
            return
        t = self.phone.points[r]
        try:
            t.key = self.tap_table.item(r, 0).text()
            act = self.tap_table.item(r, 1).text().strip().lower()
            t.action = act if act in ("click", "hold") else "click"
            t.hold_ms = int(self.tap_table.item(r, 2).text() or 0)
            t.label = self.tap_table.item(r, 3).text()
        except (ValueError, AttributeError):
            pass
        self.phone.update()
        self._apply_ui_to_profile()

    def _tap_table_selected(self) -> None:
        rows = self.tap_table.selectionModel().selectedRows()
        self.phone.current = rows[0].row() if rows else -1
        self.phone.update()

    def _test_tap(self, xy) -> None:
        if xy is None:
            i = self.phone.current
            if i < 0:
                self.statusBar().showMessage("Select a tap point first.", 3000)
                return
            xy = (self.phone.points[i].x, self.phone.points[i].y)
        if self.profile.is_gamepad:
            QMessageBox.information(self, "Tap test", "Pick a keyboard + mouse profile first.")
            return
        s = self.profile.tap_settings
        self.link.send(TapConfig(s.step, s.interval_ms, s.home_reports).encode())
        self.link.send(Tap(round(xy[0] * s.width_counts), round(xy[1] * s.height_counts), 40,
                           TAP_FLAG_HOME | TAP_ACTION_CLICK).encode())

    # ================================================================ dongle
    def _refresh_ports(self) -> None:
        self.port_combo.clear()
        self.port_combo.addItem("No dongle (test without hardware)", "")
        last = self.settings.value("dongle/port", "")
        for p in find_ports():
            label = f"{p['device']} · {p['chip'] or p['description']}"
            self.port_combo.addItem(label, p["device"])
            if p["device"] == last or (not last and p["likely_esp32"]):
                self.port_combo.setCurrentIndex(self.port_combo.count() - 1)

    def _toggle_connect(self) -> None:
        if isinstance(self.link, SerialLink) and self.link.connected:
            self._set_link(DryRunLink())
            self.connect_btn.setText("Connect")
            self._on_status("STATUS", {"mode": "—", "fw": "—", "connected": "0"})
            return
        port = self.port_combo.currentData()
        if not port:
            self._set_link(DryRunLink())
            self.statusBar().showMessage("Test mode: nothing is sent anywhere.", 4000)
            return
        try:
            link = SerialLink(port)
        except Exception as e:
            QMessageBox.warning(self, "Dongle", f"Could not open {port}:\n{e}")
            return
        self.settings.setValue("dongle/port", port)
        self._set_link(link)
        self.connect_btn.setText("Disconnect")
        QTimer.singleShot(1500, lambda: self.bridge.set_profile(self.profile, switch_mode=True))

    def _set_link(self, link: Link) -> None:
        old = self.link
        link.on_status(lambda k, f: self.bus.status.emit(k, dict(f)))
        self.link = link
        self.bridge.link = link
        if old is not link:
            old.close()

    def _on_status(self, kind: str, f: dict) -> None:
        if kind in ("STATUS", "HELLO"):
            self.lbl_fw.setText(f"{f.get('fw', '—')} ({f.get('board', '?')})")
            mode = f.get("mode", "—")
            self.lbl_mode.setText(MODE_LABELS.get(mode, mode))
            con = f.get("connected") == "1"
            self.lbl_phone.setText("connected" if con else "not connected")
            self.lbl_phone.setStyleSheet("background:#1f6f43;" if con else "")
        elif kind == "REBOOT":
            self.statusBar().showMessage(f"Dongle restarting in {f.get('mode')} mode. Pair it on the iPhone if asked.",
                                         8000)
        elif kind in ("ERR", "DISCONNECTED"):
            self.statusBar().showMessage(f"Dongle: {kind} {f}", 8000)
            if kind == "DISCONNECTED":
                self.connect_btn.setText("Connect")

    # ================================================================ capture
    def _start_capture_hooks(self) -> None:
        try:
            from ..capture import InputCapture

            self.capture = InputCapture(self.bridge.key, self.bridge.move, self.bridge.wheel,
                                        on_toggle=lambda a: QTimer.singleShot(0, lambda: self._capture_changed(a)),
                                        hotkey=self.profile.capture_hotkey)
            self.capture.start()
        except Exception as e:  # no display server, missing permissions (macOS) ...
            log.warning("global input capture unavailable: %s", e)
            self.capture = None
            first = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
            self.statusBar().showMessage(f"Keyboard/mouse capture unavailable: {first}", 15000)

    def _capture_clicked(self) -> None:
        if not self.capture:
            self.capture_btn.setChecked(False)
            QMessageBox.warning(self, "Capture", "Keyboard/mouse capture could not start on this system.")
            return
        self.capture.set_active(self.capture_btn.isChecked())

    def _capture_changed(self, active: bool) -> None:
        self.bridge.set_capturing(active)
        self.capture_btn.setChecked(active)
        self.capture_btn.setText("Capturing — press F8 to stop" if active else "Start capture  (F8)")

    def _store_state(self, g) -> None:
        self._latest_state = g

    def _update_preview(self) -> None:
        self.preview.set_state(self._latest_state)
        sent = getattr(self.link, "bytes_sent", None)
        held = ", ".join(sorted(self.bridge.engine.held)) or "nothing"
        self.lbl_stats.setText(f"Held: {held}" + (f" · {sent} bytes sent" if sent is not None else ""))

    # ================================================================ mirror
    def _mirror_settings(self) -> MirrorSettings:
        s = self.settings
        s.setValue("mirror/exe", self.ux_path.text())
        s.setValue("mirror/name", self.ux_name.text())
        s.setValue("mirror/fps", self.ux_fps.value())
        s.setValue("mirror/lowlat", "true" if self.ux_lowlat.isChecked() else "false")
        s.setValue("mirror/full", "true" if self.ux_full.isChecked() else "false")
        s.setValue("mirror/ports", "true" if self.ux_ports.isChecked() else "false")
        return MirrorSettings(executable=self.ux_path.text().strip(), name=self.ux_name.text().strip() or "iPhone Bridge",
                              fps=self.ux_fps.value(), low_latency=self.ux_lowlat.isChecked(),
                              fullscreen=self.ux_full.isChecked(), fixed_ports=self.ux_ports.isChecked())

    def _toggle_mirror(self) -> None:
        if self.mirror.running:
            self.mirror.stop()
            self.mirror_btn.setText("Start screen mirror")
            return
        self.mirror.settings = self._mirror_settings()
        try:
            cmd = self.mirror.start()
        except FileNotFoundError as e:
            QMessageBox.warning(self, "Screen mirror", str(e))
            return
        self.mirror_log.appendPlainText("$ " + " ".join(cmd))
        self.mirror_btn.setText("Stop screen mirror")
        self.statusBar().showMessage(f"On the iPhone: Control Center → Screen Mirroring → {self.mirror.settings.name}",
                                     10000)

    def _browse_uxplay(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Find uxplay", "", "Programs (*)")
        if fn:
            self.ux_path.setText(fn)

    def _on_mirror_log(self, line: str) -> None:
        self.mirror_log.appendPlainText(line)

    # ================================================================ shutdown
    def closeEvent(self, e) -> None:
        if self.capture:
            self.capture.stop()
        self.bridge.stop()
        self.link.close()
        self.mirror.stop()
        super().closeEvent(e)


def run_app() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("iPhone Bridge")
    f = QFont()
    f.setPointSize(10)
    app.setFont(f)
    w = MainWindow()
    w.show()
    return app.exec()
