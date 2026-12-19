"""Global keyboard/mouse capture for the laptop.

While capture is ON, keyboard and mouse input goes to the iPhone instead of
the laptop: on Windows the events are blocked from other programs and the
cursor stays still; elsewhere the cursor is pulled back to an anchor point
after each move. The capture hotkey (F8 by default) always toggles it.
"""
from __future__ import annotations

import logging
import sys
import threading
from typing import Callable, Optional, Tuple

from . import keys

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform.startswith("win")

# Windows virtual-key codes -> profile key names
_VK = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "CapsLock", 0x1B: "Esc",
    0x20: "Space", 0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home", 0x25: "Left",
    0x26: "Up", 0x27: "Right", 0x28: "Down", 0x2C: "PrintScreen", 0x2D: "Insert", 0x2E: "Delete",
    0x5B: "Cmd", 0x5C: "CmdR", 0x5D: "Menu", 0x60: "Num0", 0x61: "Num1", 0x62: "Num2", 0x63: "Num3",
    0x64: "Num4", 0x65: "Num5", 0x66: "Num6", 0x67: "Num7", 0x68: "Num8", 0x69: "Num9", 0x6A: "Num*",
    0x6B: "Num+", 0x6D: "Num-", 0x6E: "Num.", 0x6F: "Num/", 0x90: "NumLock", 0x91: "ScrollLock",
    0xA0: "Shift", 0xA1: "ShiftR", 0xA2: "Ctrl", 0xA3: "CtrlR", 0xA4: "Alt", 0xA5: "AltR",
    0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[",
    0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
for _i in range(26):
    _VK[0x41 + _i] = chr(0x41 + _i)
for _i in range(10):
    _VK[0x30 + _i] = str(_i)
for _i in range(12):
    _VK[0x70 + _i] = f"F{_i + 1}"


def vk_to_name(vk: int) -> Optional[str]:
    return _VK.get(vk)


WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x200, 0x201, 0x202
WM_RBUTTONDOWN, WM_RBUTTONUP, WM_MBUTTONDOWN, WM_MBUTTONUP = 0x204, 0x205, 0x207, 0x208
WM_MOUSEWHEEL, WM_XBUTTONDOWN, WM_XBUTTONUP = 0x20A, 0x20B, 0x20C
_MOUSE_MSG = {
    WM_LBUTTONDOWN: ("MouseLeft", True), WM_LBUTTONUP: ("MouseLeft", False),
    WM_RBUTTONDOWN: ("MouseRight", True), WM_RBUTTONUP: ("MouseRight", False),
    WM_MBUTTONDOWN: ("MouseMiddle", True), WM_MBUTTONUP: ("MouseMiddle", False),
}


def _hiword_signed(v: int) -> int:
    hw = (v >> 16) & 0xFFFF
    return hw - 0x10000 if hw & 0x8000 else hw


class InputCapture:
    def __init__(
        self,
        on_key: Callable[[str, bool], None],
        on_move: Callable[[int, int], None],
        on_wheel: Callable[[int], None],
        on_toggle: Optional[Callable[[bool], None]] = None,
        hotkey: str = "F8",
        anchor: Optional[Tuple[int, int]] = None,
    ):
        self.on_key = on_key
        self.on_move = on_move
        self.on_wheel = on_wheel
        self.on_toggle = on_toggle
        self.hotkey = keys.normalize(hotkey)
        self.anchor = anchor
        self._active = False
        self._kb = None
        self._ms = None
        self._ctrl = None
        self._lock = threading.Lock()
        self._pressed = set()

    # -------------------------------------------------------------- public
    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> None:
        from pynput import keyboard, mouse  # noqa: F401  (import errors surface here)

        self._ctrl = mouse.Controller()
        self._start_listeners()

    def stop(self) -> None:
        self.set_active(False)
        for l in (self._kb, self._ms):
            if l is not None:
                l.stop()
        self._kb = self._ms = None

    def toggle(self) -> None:
        self.set_active(not self._active)

    def set_active(self, value: bool) -> None:
        with self._lock:
            if value == self._active:
                return
            self._active = value
            if value and self._ctrl is not None:
                if self.anchor is None:
                    self.anchor = tuple(int(v) for v in self._ctrl.position)
                else:
                    self._ctrl.position = self.anchor
            if not value:
                # release everything we reported as pressed
                for name in list(self._pressed):
                    self.on_key(name, False)
                self._pressed.clear()
        if not IS_WINDOWS and self._kb is not None:
            # on X11/macOS suppression is all-or-nothing per listener: restart with the new setting
            self._restart_listeners()
        if self.on_toggle:
            self.on_toggle(value)

    # -------------------------------------------------------------- internals
    def _restart_listeners(self) -> None:
        for l in (self._kb, self._ms):
            if l is not None:
                l.stop()
        self._start_listeners()

    def _start_listeners(self) -> None:
        from pynput import keyboard, mouse

        if IS_WINDOWS:
            self._kb = keyboard.Listener(win32_event_filter=self._win_key_filter)
            self._ms = mouse.Listener(win32_event_filter=self._win_mouse_filter)
        else:
            sup = self._active
            self._kb = keyboard.Listener(on_press=self._on_press, on_release=self._on_release, suppress=sup)
            self._ms = mouse.Listener(on_move=self._on_move, on_click=self._on_click, on_scroll=self._on_scroll,
                                      suppress=sup)
        self._kb.daemon = True
        self._ms.daemon = True
        self._kb.start()
        self._ms.start()

    def _key(self, name: Optional[str], down: bool) -> None:
        if not name:
            return
        if name == self.hotkey:
            if down and name not in self._pressed:
                self._pressed.add(name)
                threading.Thread(target=self.toggle, daemon=True).start()
            elif not down:
                self._pressed.discard(name)
            return
        if not self._active:
            return
        if down:
            self._pressed.add(name)
        else:
            self._pressed.discard(name)
        self.on_key(name, down)

    # Windows: low-level hook filters (can block events from other programs)
    def _win_key_filter(self, msg, data):
        name = vk_to_name(data.vkCode)
        if msg in (WM_KEYDOWN, WM_SYSKEYDOWN):
            self._key(name, True)
        elif msg in (WM_KEYUP, WM_SYSKEYUP):
            self._key(name, False)
        if self._active and name != self.hotkey:
            self._kb.suppress_event()
        return True

    def _win_mouse_filter(self, msg, data):
        if not self._active:
            return True
        if msg == WM_MOUSEMOVE:
            ax, ay = self.anchor or (data.pt.x, data.pt.y)
            dx, dy = data.pt.x - ax, data.pt.y - ay
            if dx or dy:
                self.on_move(dx, dy)
        elif msg in _MOUSE_MSG:
            name, down = _MOUSE_MSG[msg]
            self._key(name, down)
        elif msg in (WM_XBUTTONDOWN, WM_XBUTTONUP):
            which = (data.mouseData >> 16) & 0xFFFF
            self._key("MouseX1" if which == 1 else "MouseX2", msg == WM_XBUTTONDOWN)
        elif msg == WM_MOUSEWHEEL:
            steps = _hiword_signed(data.mouseData) // 120
            if steps:
                self._wheel(steps)
        self._ms.suppress_event()  # cursor stays put, clicks don't reach the laptop
        return True

    # Linux / macOS callbacks
    def _on_press(self, key):
        self._key(keys.from_pynput(key), True)

    def _on_release(self, key):
        self._key(keys.from_pynput(key), False)

    def _on_move(self, x, y):
        if not self._active or self.anchor is None:
            return
        ax, ay = self.anchor
        dx, dy = int(x - ax), int(y - ay)
        if dx == 0 and dy == 0:
            return  # our own re-centre
        self.on_move(dx, dy)
        try:
            self._ctrl.position = self.anchor
        except Exception:  # pragma: no cover
            pass

    def _on_click(self, x, y, button, pressed):
        name = {"left": "MouseLeft", "right": "MouseRight", "middle": "MouseMiddle",
                "x1": "MouseX1", "x2": "MouseX2"}.get(getattr(button, "name", ""), None)
        self._key(name, pressed)

    def _on_scroll(self, x, y, dx, dy):
        if self._active and dy:
            self._wheel(int(dy))

    def _wheel(self, steps: int) -> None:
        self.on_wheel(steps)
