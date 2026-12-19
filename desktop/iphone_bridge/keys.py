"""Key names used in profiles, and their USB HID keyboard usage codes.

Profiles name keys in a simple, readable way: "W", "Space", "Shift", "F1",
"MouseLeft", "WheelUp" ... The capture layer turns real key events into these
names, and the keyboard pass-through uses the HID codes below.
"""
from __future__ import annotations

from typing import Dict, Optional

MOUSE_BUTTONS = ("MouseLeft", "MouseRight", "MouseMiddle", "MouseX1", "MouseX2")
WHEEL = ("WheelUp", "WheelDown")

# HID modifier bits
MODIFIER_BITS: Dict[str, int] = {
    "Ctrl": 0x01,
    "Shift": 0x02,
    "Alt": 0x04,
    "Cmd": 0x08,  # Windows / Super key; acts as Command on the iPhone
    "CtrlR": 0x10,
    "ShiftR": 0x20,
    "AltR": 0x40,
    "CmdR": 0x80,
}

HID_CODES: Dict[str, int] = {}
for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    HID_CODES[ch] = 0x04 + i
for i, ch in enumerate("1234567890"):
    HID_CODES[ch] = 0x1E + i
HID_CODES.update({
    "Enter": 0x28, "Esc": 0x29, "Backspace": 0x2A, "Tab": 0x2B, "Space": 0x2C,
    "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33, "'": 0x34,
    "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38, "CapsLock": 0x39,
    "PrintScreen": 0x46, "ScrollLock": 0x47, "Pause": 0x48, "Insert": 0x49,
    "Home": 0x4A, "PageUp": 0x4B, "Delete": 0x4C, "End": 0x4D, "PageDown": 0x4E,
    "Right": 0x4F, "Left": 0x50, "Down": 0x51, "Up": 0x52, "NumLock": 0x53,
    "Num/": 0x54, "Num*": 0x55, "Num-": 0x56, "Num+": 0x57, "NumEnter": 0x58,
    "Num1": 0x59, "Num2": 0x5A, "Num3": 0x5B, "Num4": 0x5C, "Num5": 0x5D,
    "Num6": 0x5E, "Num7": 0x5F, "Num8": 0x60, "Num9": 0x61, "Num0": 0x62, "Num.": 0x63,
    "Menu": 0x65,
})
for n in range(1, 13):
    HID_CODES[f"F{n}"] = 0x39 + n  # F1 = 0x3A

ALL_KEY_NAMES = sorted(set(HID_CODES) | set(MODIFIER_BITS) | set(MOUSE_BUTTONS) | set(WHEEL))

_ALIASES = {
    "escape": "Esc", "return": "Enter", "spacebar": "Space", "control": "Ctrl",
    "ctrl_l": "Ctrl", "ctrl_r": "CtrlR", "shift_l": "Shift", "shift_r": "ShiftR",
    "alt_l": "Alt", "alt_r": "AltR", "alt_gr": "AltR", "cmd": "Cmd", "cmd_l": "Cmd",
    "cmd_r": "CmdR", "super": "Cmd", "win": "Cmd", "caps_lock": "CapsLock",
    "page_up": "PageUp", "page_down": "PageDown", "num_lock": "NumLock",
    "print_screen": "PrintScreen", "scroll_lock": "ScrollLock", "lmb": "MouseLeft",
    "rmb": "MouseRight", "mmb": "MouseMiddle",
}


def normalize(name: str) -> str:
    """Return the canonical profile name for a key, e.g. 'space' -> 'Space'."""
    if not name:
        raise ValueError("empty key name")
    if name in HID_CODES or name in MODIFIER_BITS or name in MOUSE_BUTTONS or name in WHEEL:
        return name
    low = name.lower()
    if low in _ALIASES:
        return _ALIASES[low]
    for canon in ALL_KEY_NAMES:
        if canon.lower() == low:
            return canon
    if len(name) == 1 and name.upper() in HID_CODES:
        return name.upper()
    raise ValueError(f"unknown key name {name!r}")


def is_valid(name: str) -> bool:
    try:
        normalize(name)
        return True
    except ValueError:
        return False


def hid_code(name: str) -> Optional[int]:
    return HID_CODES.get(name)


def modifier_bit(name: str) -> int:
    return MODIFIER_BITS.get(name, 0)


def from_pynput(key) -> Optional[str]:
    """Convert a pynput key object to a profile key name (None if unknown)."""
    char = getattr(key, "char", None)
    if char:
        c = char
        if len(c) == 1 and c.upper() in HID_CODES:
            return c.upper()
        shifted = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
                   "(": "9", ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";",
                   '"': "'", "~": "`", "<": ",", ">": ".", "?": "/"}
        return shifted.get(c, c if c in HID_CODES else None)
    vk = getattr(key, "vk", None)
    keyname = getattr(key, "name", None)
    if keyname:
        try:
            return normalize(keyname)
        except ValueError:
            pass
    # Windows virtual-key codes for letters/digits when a modifier hides the char
    if isinstance(vk, int):
        if 0x41 <= vk <= 0x5A:
            return chr(vk)
        if 0x30 <= vk <= 0x39:
            return chr(vk)
    return None
