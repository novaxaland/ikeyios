"""Custom widgets: live controller preview, phone tap-point editor, key-capture dialog."""
from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen, QWheelEvent
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from ..profile import TapPoint
from ..protocol import BUTTON_BITS, GamepadState

ACCENT = QColor("#c9d1d9")      # silver
ACTIVE = QColor("#58a6ff")
DIM = QColor("#30363d")
TEXT = QColor("#e6edf3")
MUTED = QColor("#8b949e")

# ---------------------------------------------------------------- key names from Qt
_QT_KEYS = {
    Qt.Key_Space: "Space", Qt.Key_Return: "Enter", Qt.Key_Enter: "Enter", Qt.Key_Escape: "Esc",
    Qt.Key_Tab: "Tab", Qt.Key_Backtab: "Tab", Qt.Key_Backspace: "Backspace", Qt.Key_Shift: "Shift",
    Qt.Key_Control: "Ctrl", Qt.Key_Alt: "Alt", Qt.Key_Meta: "Cmd", Qt.Key_CapsLock: "CapsLock",
    Qt.Key_Up: "Up", Qt.Key_Down: "Down", Qt.Key_Left: "Left", Qt.Key_Right: "Right",
    Qt.Key_Insert: "Insert", Qt.Key_Delete: "Delete", Qt.Key_Home: "Home", Qt.Key_End: "End",
    Qt.Key_PageUp: "PageUp", Qt.Key_PageDown: "PageDown", Qt.Key_Minus: "-", Qt.Key_Equal: "=",
    Qt.Key_BracketLeft: "[", Qt.Key_BracketRight: "]", Qt.Key_Backslash: "\\", Qt.Key_Semicolon: ";",
    Qt.Key_Apostrophe: "'", Qt.Key_QuoteLeft: "`", Qt.Key_Comma: ",", Qt.Key_Period: ".", Qt.Key_Slash: "/",
}


def qt_key_name(event: QKeyEvent) -> Optional[str]:
    k = event.key()
    if Qt.Key_A <= k <= Qt.Key_Z:
        return chr(k)
    if Qt.Key_0 <= k <= Qt.Key_9:
        if event.modifiers() & Qt.KeypadModifier:
            return f"Num{chr(k)}"
        return chr(k)
    if Qt.Key_F1 <= k <= Qt.Key_F12:
        return f"F{k - Qt.Key_F1 + 1}"
    return _QT_KEYS.get(k)


class KeyCaptureDialog(QDialog):
    """'Press a key or click a mouse button' dialog."""

    def __init__(self, parent=None, title: str = "Press a key"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.result_name: Optional[str] = None
        lay = QVBoxLayout(self)
        lbl = QLabel("Press a key, click a mouse button\nor turn the wheel over this box")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setMinimumSize(320, 140)
        f = lbl.font()
        f.setPointSize(13)
        lbl.setFont(f)
        lay.addWidget(lbl)
        cancel = QPushButton("Cancel")
        cancel.setFocusPolicy(Qt.NoFocus)
        cancel.clicked.connect(self.reject)
        lay.addWidget(cancel)
        self.setFocusPolicy(Qt.StrongFocus)

    def _done(self, name: Optional[str]) -> None:
        if name:
            self.result_name = name
            self.accept()

    def event(self, e):  # catch Tab before Qt uses it for focus changes
        if e.type() == QEvent.KeyPress:
            self._done(qt_key_name(e))
            return True
        return super().event(e)

    def mousePressEvent(self, e: QMouseEvent) -> None:
        self._done({Qt.LeftButton: "MouseLeft", Qt.RightButton: "MouseRight", Qt.MiddleButton: "MouseMiddle",
                    Qt.BackButton: "MouseX1", Qt.ForwardButton: "MouseX2"}.get(e.button()))

    def wheelEvent(self, e: QWheelEvent) -> None:
        self._done("WheelUp" if e.angleDelta().y() > 0 else "WheelDown")


# ---------------------------------------------------------------- controller preview
class ControllerPreview(QWidget):
    """Draws the controller state the dongle is sending, so you can see the mapping work."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = GamepadState()
        self.setMinimumSize(420, 250)

    def set_state(self, g: Optional[GamepadState]) -> None:
        if g is not None and g != self.state:
            self.state = g
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        s = min(w / 420, h / 250)
        p.translate((w - 420 * s) / 2, (h - 250 * s) / 2)
        p.scale(s, s)
        g = self.state

        # body
        body = QPainterPath()
        body.addRoundedRect(QRectF(40, 40, 340, 170), 80, 80)
        p.setPen(QPen(ACCENT, 2))
        p.setBrush(QColor("#161b22"))
        p.drawPath(body)

        def btn(x, y, r, on, label=""):
            p.setPen(QPen(ACCENT if not on else ACTIVE, 2))
            p.setBrush(ACTIVE if on else DIM)
            p.drawEllipse(QPointF(x, y), r, r)
            if label:
                p.setPen(TEXT)
                f = QFont()
                f.setPointSizeF(8)
                f.setBold(True)
                p.setFont(f)
                p.drawText(QRectF(x - r, y - r, 2 * r, 2 * r), Qt.AlignCenter, label)

        def bar(x, y, wdt, val, label):
            p.setPen(QPen(ACCENT, 1.5))
            p.setBrush(DIM)
            p.drawRoundedRect(QRectF(x, y, wdt, 12), 5, 5)
            if val:
                p.setBrush(ACTIVE)
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(QRectF(x, y, wdt * val / 1023, 12), 5, 5)
            p.setPen(MUTED)
            p.drawText(QRectF(x, y - 16, wdt, 14), Qt.AlignCenter, label)

        def stick(cx, cy, x, y, pressed, label):
            p.setPen(QPen(ACCENT, 2))
            p.setBrush(QColor("#0d1117"))
            p.drawEllipse(QPointF(cx, cy), 26, 26)
            dx, dy = x / 32767 * 18, y / 32767 * 18
            on = pressed or abs(x) > 500 or abs(y) > 500
            p.setBrush(ACTIVE if on else DIM)
            p.drawEllipse(QPointF(cx + dx, cy + dy), 11, 11)
            p.setPen(MUTED)
            p.drawText(QRectF(cx - 30, cy + 28, 60, 14), Qt.AlignCenter, label)

        b = g.buttons
        bar(60, 20, 80, g.lt, "LT")
        bar(280, 20, 80, g.rt, "RT")
        btn(100, 52, 9, bool(b & BUTTON_BITS["LB"]), "LB")
        btn(320, 52, 9, bool(b & BUTTON_BITS["RB"]), "RB")
        stick(110, 100, g.lx, g.ly, bool(b & BUTTON_BITS["LS"]), "L")
        stick(260, 160, g.rx, g.ry, bool(b & BUTTON_BITS["RS"]), "R")
        # d-pad
        hat = g.hat
        dirs = {1: (0, -1), 2: (1, -1), 3: (1, 0), 4: (1, 1), 5: (0, 1), 6: (-1, 1), 7: (-1, 0), 8: (-1, -1)}
        hx, hy = dirs.get(hat, (0, 0))
        for (ox, oy) in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            on = (ox and ox == hx) or (oy and oy == hy)
            p.setPen(QPen(ACCENT, 1.5))
            p.setBrush(ACTIVE if on else DIM)
            p.drawRoundedRect(QRectF(160 + ox * 16 - 7, 160 + oy * 16 - 7, 14, 14), 3, 3)
        # face buttons
        btn(310, 100, 11, bool(b & BUTTON_BITS["Y"]), "Y")
        btn(290, 120, 11, bool(b & BUTTON_BITS["X"]), "X")
        btn(330, 120, 11, bool(b & BUTTON_BITS["B"]), "B")
        btn(310, 140, 11, bool(b & BUTTON_BITS["A"]), "A")
        btn(185, 100, 7, bool(b & BUTTON_BITS["VIEW"]), "")
        btn(235, 100, 7, bool(b & BUTTON_BITS["MENU"]), "")
        btn(210, 75, 9, bool(b & BUTTON_BITS["HOME"]), "")
        btn(210, 125, 5, g.share, "")
        p.end()


# ---------------------------------------------------------------- phone tap editor
class PhoneTapCanvas(QWidget):
    """A portrait phone outline. Click to add a tap point, drag to move, right-click to delete."""

    changed = Signal()
    selected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.points: List[TapPoint] = []
        self.current = -1
        self._drag = -1
        self.add_point: Optional[Callable[[float, float], Optional[TapPoint]]] = None
        self.setMinimumSize(220, 420)
        self.setMouseTracking(True)

    def screen_rect(self) -> QRectF:
        h = self.height() - 20
        w = h * 9 / 19.5
        if w > self.width() - 20:
            w = self.width() - 20
            h = w * 19.5 / 9
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _to_norm(self, pos) -> tuple:
        r = self.screen_rect()
        return (min(1, max(0, (pos.x() - r.x()) / r.width())), min(1, max(0, (pos.y() - r.y()) / r.height())))

    def _hit(self, pos) -> int:
        r = self.screen_rect()
        for i, t in enumerate(self.points):
            c = QPointF(r.x() + t.x * r.width(), r.y() + t.y * r.height())
            if (c - QPointF(pos)).manhattanLength() < 18:
                return i
        return -1

    def mousePressEvent(self, e: QMouseEvent) -> None:
        i = self._hit(e.position())
        if e.button() == Qt.RightButton and i >= 0:
            del self.points[i]
            self.current = -1
            self.changed.emit()
        elif e.button() == Qt.LeftButton:
            if i >= 0:
                self._drag = i
                self.current = i
                self.selected.emit(i)
            elif self.add_point:
                x, y = self._to_norm(e.position())
                tp = self.add_point(x, y)
                if tp:
                    self.points.append(tp)
                    self.current = len(self.points) - 1
                    self.selected.emit(self.current)
                    self.changed.emit()
        self.update()

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self._drag >= 0:
            x, y = self._to_norm(e.position())
            self.points[self._drag].x = round(x, 3)
            self.points[self._drag].y = round(y, 3)
            self.update()

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if self._drag >= 0:
            self._drag = -1
            self.changed.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.screen_rect()
        p.setPen(QPen(ACCENT, 3))
        p.setBrush(QColor("#0d1117"))
        p.drawRoundedRect(r.adjusted(-6, -6, 6, 6), 28, 28)
        p.setPen(QPen(DIM, 1))
        p.setBrush(QColor("#11161d"))
        p.drawRoundedRect(r, 22, 22)
        p.setPen(MUTED)
        hint = "click to add a tap point\ndrag to move · right-click to delete"
        if self.points:
            p.drawText(r.adjusted(0, 14, 0, 0), Qt.AlignHCenter | Qt.AlignTop, hint)
        else:
            p.drawText(r, Qt.AlignCenter, hint)
        for i, t in enumerate(self.points):
            c = QPointF(r.x() + t.x * r.width(), r.y() + t.y * r.height())
            on = i == self.current
            p.setPen(QPen(TEXT if on else ACCENT, 2))
            p.setBrush(ACTIVE if on else QColor(88, 166, 255, 110))
            p.drawEllipse(c, 15, 15)
            p.setPen(TEXT)
            f = QFont()
            f.setBold(True)
            f.setPointSizeF(8)
            p.setFont(f)
            p.drawText(QRectF(c.x() - 30, c.y() - 8, 60, 16), Qt.AlignCenter, t.key[:7])
        p.end()
