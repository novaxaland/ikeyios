"""Key-mapping profiles (JSON files).

A profile says which dongle mode it needs and how keyboard/mouse input turns
into controller, keyboard, mouse or tap output. See docs/PROFILES.md.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from . import keys
from .protocol import BUTTON_BITS, Mode

GAMEPAD_TARGETS = tuple(BUTTON_BITS) + ("LT", "RT", "SHARE", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT")

BUILTIN_DIR = Path(__file__).parent / "profiles"


def user_profile_dir() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    d = Path(base) / "iphone-bridge" / "profiles"
    return d


class ProfileError(ValueError):
    pass


@dataclass
class StickKeys:
    up: str = ""
    down: str = ""
    left: str = ""
    right: str = ""
    walk_modifier: str = ""   # hold to move at walk_scale (e.g. walk instead of run)
    walk_scale: float = 0.5


@dataclass
class MouseStick:
    """Turns mouse movement into a thumbstick (usually the right stick, for aiming)."""

    enabled: bool = True
    target: str = "right"            # "right" or "left"
    sensitivity: float = 12.0        # higher = more stick per mouse movement
    curve: float = 1.0               # >1 = finer small movements, <1 = snappier
    deadzone_compensation: float = 0.10  # jump past the game's dead zone (0..0.5)
    max_output: float = 1.0          # cap on stick deflection (0..1)
    smoothing: float = 0.35          # 0 = raw, 0.9 = very smooth
    hold_ms: int = 30                # keep last value this long after the mouse stops
    invert_y: bool = False


@dataclass
class TapPoint:
    key: str
    x: float          # 0..1 across the iPhone screen (portrait), from the left
    y: float          # 0..1 down the screen, from the top
    action: str = "click"   # "click" = quick tap, "hold" = finger stays while the key is held
    hold_ms: int = 40
    label: str = ""


@dataclass
class TapSettings:
    width_counts: int = 1250    # pointer counts from the left edge to the right edge
    height_counts: int = 2700   # pointer counts from the top edge to the bottom edge
    step: int = 10
    interval_ms: int = 8
    home_reports: int = 25
    home_every_tap: bool = True


@dataclass
class Profile:
    name: str
    mode: str = "xbox_ble"
    description: str = ""
    buttons: Dict[str, str] = field(default_factory=dict)   # key -> gamepad target
    toggles: List[str] = field(default_factory=list)       # keys that toggle instead of hold
    turbo: Dict[str, float] = field(default_factory=dict)  # key -> presses per second
    left_stick: StickKeys = field(default_factory=StickKeys)
    right_stick_keys: StickKeys = field(default_factory=StickKeys)
    mouse_stick: MouseStick = field(default_factory=MouseStick)
    trigger_value: int = 1023
    # keyboard + mouse modes
    passthrough_keyboard: bool = True
    passthrough_mouse: bool = True
    mouse_scale: float = 1.0
    taps: List[TapPoint] = field(default_factory=list)
    tap_settings: TapSettings = field(default_factory=TapSettings)
    capture_hotkey: str = "F8"

    # ---- helpers -------------------------------------------------------
    @property
    def mode_enum(self) -> Mode:
        return Mode.from_key(self.mode)

    @property
    def is_gamepad(self) -> bool:
        return self.mode_enum == Mode.XBOX_BLE

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        d = dict(d)
        try:
            p = cls(
                name=str(d.get("name") or "Unnamed"),
                mode=d.get("mode", "xbox_ble"),
                description=d.get("description", ""),
                buttons=dict(d.get("buttons", {})),
                toggles=list(d.get("toggles", [])),
                turbo={k: float(v) for k, v in d.get("turbo", {}).items()},
                left_stick=StickKeys(**d.get("left_stick", {})),
                right_stick_keys=StickKeys(**d.get("right_stick_keys", {})),
                mouse_stick=MouseStick(**d.get("mouse_stick", {})),
                trigger_value=int(d.get("trigger_value", 1023)),
                passthrough_keyboard=bool(d.get("passthrough_keyboard", True)),
                passthrough_mouse=bool(d.get("passthrough_mouse", True)),
                mouse_scale=float(d.get("mouse_scale", 1.0)),
                taps=[TapPoint(**t) for t in d.get("taps", [])],
                tap_settings=TapSettings(**d.get("tap_settings", {})),
                capture_hotkey=d.get("capture_hotkey", "F8"),
            )
        except TypeError as e:  # unknown field in a nested object
            raise ProfileError(f"profile {d.get('name')!r}: {e}") from e
        p.normalize_and_validate()
        return p

    def normalize_and_validate(self) -> None:
        errors: List[str] = []
        try:
            Mode.from_key(self.mode)
        except ValueError as e:
            errors.append(str(e))

        def norm(k: str, where: str) -> str:
            if not k:
                return ""
            try:
                return keys.normalize(k)
            except ValueError:
                errors.append(f"{where}: unknown key {k!r}")
                return k

        new_buttons = {}
        for k, target in self.buttons.items():
            t = str(target).upper()
            if t not in GAMEPAD_TARGETS:
                errors.append(f"buttons: {k!r} -> unknown target {target!r} (use one of {', '.join(GAMEPAD_TARGETS)})")
            new_buttons[norm(k, "buttons")] = t
        self.buttons = new_buttons
        self.toggles = [norm(k, "toggles") for k in self.toggles]
        self.turbo = {norm(k, "turbo"): v for k, v in self.turbo.items()}
        for name, stick in (("left_stick", self.left_stick), ("right_stick_keys", self.right_stick_keys)):
            for f in ("up", "down", "left", "right", "walk_modifier"):
                setattr(stick, f, norm(getattr(stick, f), f"{name}.{f}"))
            if not 0 < stick.walk_scale <= 1:
                errors.append(f"{name}.walk_scale must be between 0 and 1")
        ms = self.mouse_stick
        if ms.target not in ("left", "right"):
            errors.append("mouse_stick.target must be 'left' or 'right'")
        if not 0 <= ms.deadzone_compensation <= 0.5:
            errors.append("mouse_stick.deadzone_compensation must be 0..0.5")
        if not 0 <= ms.smoothing < 1:
            errors.append("mouse_stick.smoothing must be 0..0.95")
        if ms.sensitivity <= 0 or ms.curve <= 0:
            errors.append("mouse_stick.sensitivity and curve must be positive")
        for t in self.taps:
            t.key = norm(t.key, "taps")
            if not (0 <= t.x <= 1 and 0 <= t.y <= 1):
                errors.append(f"taps: {t.key} position must be 0..1")
            if t.action not in ("click", "hold"):
                errors.append(f"taps: {t.key} action must be 'click' or 'hold'")
        self.capture_hotkey = norm(self.capture_hotkey, "capture_hotkey") or "F8"
        used = [k for k in self.buttons] + [t.key for t in self.taps]
        if self.capture_hotkey in used:
            errors.append(f"{self.capture_hotkey} is the capture on/off hotkey and cannot also be mapped")
        if errors:
            raise ProfileError(f"profile {self.name!r}:\n  - " + "\n  - ".join(errors))


def load_profile(path: os.PathLike) -> Profile:
    with open(path, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            raise ProfileError(f"{path}: invalid JSON ({e})") from e
    return Profile.from_dict(data)


def save_profile(profile: Profile, path: Optional[os.PathLike] = None) -> Path:
    profile.normalize_and_validate()
    if path is None:
        d = user_profile_dir()
        d.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in profile.name.lower()).strip("_") or "profile"
        path = d / f"{safe}.json"
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def list_profiles() -> Dict[str, Path]:
    """Built-in profiles, overridden by the user's own profiles with the same file name."""
    found: Dict[str, Path] = {}
    for d in (BUILTIN_DIR, user_profile_dir()):
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                found[p.stem] = p
    return found
