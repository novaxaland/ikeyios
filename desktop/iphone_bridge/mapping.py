"""Mapping engine: keyboard/mouse events in, dongle messages out.

The engine is pure logic (no threads, no I/O) so it can be unit-tested. The
bridge calls the event methods from the capture thread and `tick()` from its
send loop; `tick()` returns the protocol frames to write to the dongle.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set

from . import keys
from .profile import Profile, StickKeys, TapPoint
from .protocol import (BUTTON_BITS, TAP_ACTION_CLICK, TAP_ACTION_DOWN, TAP_ACTION_UP, TAP_FLAG_HOME,
                       GamepadState, KeyboardState, MouseReport, Tap, TapConfig, hat_from_dirs)

STICK_MAX = 32767
KEEPALIVE_S = 0.05  # resend state at least this often (the dongle releases everything after 0.5 s of silence)


@dataclass
class EngineOutput:
    frames: List[bytes] = field(default_factory=list)
    gamepad: Optional[GamepadState] = None  # latest gamepad state (for the GUI preview)


class MappingEngine:
    def __init__(self, profile: Profile, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self.set_profile(profile)

    # ------------------------------------------------------------------ setup
    def set_profile(self, profile: Profile) -> None:
        with self._lock:
            self.profile = profile
            self._held: Set[str] = set()
            self._toggled: Set[str] = set()
            self._mouse_dx = 0.0
            self._mouse_dy = 0.0
            self._wheel = 0
            self._stick_out = (0.0, 0.0)
            self._last_move_t = -1e9
            self._last_tick_t: Optional[float] = None
            self._last_gamepad: Optional[GamepadState] = None
            self._last_keyboard: Optional[KeyboardState] = None
            self._last_sent_t = -1e9
            self._pending_taps: List[Tap] = []
            self._tap_config_sent = False
            self._turbo_phase_start: Dict[str, float] = {}
            self._tap_by_key: Dict[str, TapPoint] = {t.key: t for t in profile.taps}
            self._wheel_pulse: Set[str] = set()
            self._last_mouse_buttons = 0

    # ------------------------------------------------------------------ events
    def key_down(self, name: str) -> None:
        with self._lock:
            if name in self._held:
                return  # OS key repeat
            self._held.add(name)
            if name in self.profile.toggles:
                if name in self._toggled:
                    self._toggled.discard(name)
                else:
                    self._toggled.add(name)
            if name in self.profile.turbo:
                self._turbo_phase_start[name] = self._clock()
            tap = self._tap_by_key.get(name)
            if tap and not self.profile.is_gamepad:
                self._queue_tap(tap, down=True)

    def key_up(self, name: str) -> None:
        with self._lock:
            if name not in self._held:
                return
            self._held.discard(name)
            tap = self._tap_by_key.get(name)
            if tap and tap.action == "hold" and not self.profile.is_gamepad:
                self._pending_taps.append(Tap(0, 0, 0, TAP_ACTION_UP))

    def mouse_move(self, dx: float, dy: float) -> None:
        with self._lock:
            self._mouse_dx += dx
            self._mouse_dy += dy

    def wheel(self, steps: int) -> None:
        """steps > 0 = wheel up."""
        with self._lock:
            self._wheel += steps
            name = "WheelUp" if steps > 0 else "WheelDown"
            # Wheel "buttons" are pulses: pressed for this tick only.
            if name in self.profile.buttons or name in self._tap_by_key:
                self._held.add(name)
                self._wheel_pulse.add(name)
                tap = self._tap_by_key.get(name)
                if tap and not self.profile.is_gamepad:
                    self._queue_tap(tap, down=True)

    def release_all(self) -> None:
        with self._lock:
            self._held.clear()
            self._toggled.clear()
            self._mouse_dx = self._mouse_dy = 0.0
            self._wheel = 0
            self._stick_out = (0.0, 0.0)
            self._pending_taps.clear()

    @property
    def held(self) -> Set[str]:
        return set(self._held)

    # ------------------------------------------------------------------ helpers
    def _queue_tap(self, tap: TapPoint, down: bool) -> None:
        s = self.profile.tap_settings
        x = round(tap.x * s.width_counts)
        y = round(tap.y * s.height_counts)
        flags = TAP_FLAG_HOME if s.home_every_tap else 0
        if tap.action == "hold":
            flags |= TAP_ACTION_DOWN
        else:
            flags |= TAP_ACTION_CLICK
        self._pending_taps.append(Tap(x, y, tap.hold_ms, flags))

    def _active(self, name: str, now: float) -> bool:
        if not name:
            return False
        on = name in self._toggled if name in self.profile.toggles else name in self._held
        if on and name in self.profile.turbo:
            hz = max(0.5, self.profile.turbo[name])
            phase = (now - self._turbo_phase_start.get(name, now)) * hz
            on = (phase % 1.0) < 0.5
        return on

    def _stick_from_keys(self, sk: StickKeys, now: float):
        x = (1 if self._active(sk.right, now) else 0) - (1 if self._active(sk.left, now) else 0)
        y = (1 if self._active(sk.down, now) else 0) - (1 if self._active(sk.up, now) else 0)
        if x == 0 and y == 0:
            return 0.0, 0.0
        if x and y:  # keep diagonals on the unit circle
            x *= math.sqrt(0.5)
            y *= math.sqrt(0.5)
        scale = sk.walk_scale if sk.walk_modifier and self._active(sk.walk_modifier, now) else 1.0
        return x * scale, y * scale

    def _stick_from_mouse(self, dt: float, now: float):
        ms = self.profile.mouse_stick
        dx, dy = self._mouse_dx, self._mouse_dy
        self._mouse_dx = self._mouse_dy = 0.0
        if ms.invert_y:
            dy = -dy
        if dx or dy:
            dt = max(dt, 0.001)
            # mouse speed in counts per second, scaled so sensitivity ~10 feels natural
            speed = math.hypot(dx, dy) / dt
            m = (speed * ms.sensitivity / 100000.0)
            mag = 0.0 if m <= 0 else ms.deadzone_compensation + (1 - ms.deadzone_compensation) * min(1.0, m ** ms.curve)
            mag = min(mag, ms.max_output)
            norm = math.hypot(dx, dy)
            target = (dx / norm * mag, dy / norm * mag)
            self._last_move_t = now
        elif now - self._last_move_t <= ms.hold_ms / 1000.0:
            target = self._stick_out  # bridge gaps between mouse polls
        else:
            target = (0.0, 0.0)
        a = ms.smoothing if target != (0.0, 0.0) else 0.0  # stop instantly, smooth while moving
        out = (self._stick_out[0] * a + target[0] * (1 - a), self._stick_out[1] * a + target[1] * (1 - a))
        if abs(out[0]) < 1e-3 and abs(out[1]) < 1e-3:
            out = (0.0, 0.0)
        self._stick_out = out
        return out

    # ------------------------------------------------------------------ tick
    def tick(self, now: Optional[float] = None) -> EngineOutput:
        with self._lock:
            now = self._clock() if now is None else now
            dt = 0.004 if self._last_tick_t is None else max(0.0005, now - self._last_tick_t)
            self._last_tick_t = now
            out = EngineOutput()
            if self.profile.is_gamepad:
                self._tick_gamepad(now, dt, out)
            else:
                self._tick_kbm(now, out)
            for name in self._wheel_pulse:
                self._held.discard(name)
            self._wheel_pulse.clear()
            return out

    def _tick_gamepad(self, now: float, dt: float, out: EngineOutput) -> None:
        p = self.profile
        g = GamepadState()
        dirs = {"DPAD_UP": False, "DPAD_DOWN": False, "DPAD_LEFT": False, "DPAD_RIGHT": False}
        for key, target in p.buttons.items():
            if not self._active(key, now):
                continue
            if target in BUTTON_BITS:
                g.buttons |= BUTTON_BITS[target]
            elif target == "LT":
                g.lt = p.trigger_value
            elif target == "RT":
                g.rt = p.trigger_value
            elif target == "SHARE":
                g.share = True
            elif target in dirs:
                dirs[target] = True
        g.hat = hat_from_dirs(dirs["DPAD_UP"], dirs["DPAD_DOWN"], dirs["DPAD_LEFT"], dirs["DPAD_RIGHT"])

        lx, ly = self._stick_from_keys(p.left_stick, now)
        rx, ry = self._stick_from_keys(p.right_stick_keys, now)
        if p.mouse_stick.enabled:
            mx, my = self._stick_from_mouse(dt, now)
            if p.mouse_stick.target == "right":
                rx, ry = _add(rx, ry, mx, my)
            else:
                lx, ly = _add(lx, ly, mx, my)
        else:
            self._mouse_dx = self._mouse_dy = 0.0
        g.lx, g.ly = round(lx * STICK_MAX), round(ly * STICK_MAX)
        g.rx, g.ry = round(rx * STICK_MAX), round(ry * STICK_MAX)

        out.gamepad = g
        if g != self._last_gamepad or now - self._last_sent_t >= KEEPALIVE_S:
            out.frames.append(g.encode())
            self._last_gamepad = g
            self._last_sent_t = now

    def _tick_kbm(self, now: float, out: EngineOutput) -> None:
        p = self.profile
        if not self._tap_config_sent:
            s = p.tap_settings
            out.frames.append(TapConfig(s.step, s.interval_ms, s.home_reports).encode())
            self._tap_config_sent = True
        tap_keys = set(self._tap_by_key)
        if p.passthrough_keyboard:
            mods = 0
            codes: List[int] = []
            for name in sorted(self._held):
                if name in tap_keys or name in keys.MOUSE_BUTTONS or name in keys.WHEEL:
                    continue
                bit = keys.modifier_bit(name)
                if bit:
                    mods |= bit
                    continue
                code = keys.hid_code(name)
                if code and len(codes) < 6:
                    codes.append(code)
            kb = KeyboardState(mods, tuple(codes))
        else:
            kb = KeyboardState()
        if kb != self._last_keyboard or now - self._last_sent_t >= KEEPALIVE_S:
            out.frames.append(kb.encode())
            self._last_keyboard = kb
            self._last_sent_t = now

        if p.passthrough_mouse:
            buttons = 0
            for bit, name in enumerate(("MouseLeft", "MouseRight", "MouseMiddle")):
                if name in self._held and name not in tap_keys:
                    buttons |= 1 << bit
            scale = p.mouse_scale if p.mouse_scale > 0 else 1.0
            sx, sy = self._mouse_dx * scale, self._mouse_dy * scale
            dx, dy = int(sx), int(sy)  # keep the fraction for the next tick
            self._mouse_dx = (sx - dx) / scale
            self._mouse_dy = (sy - dy) / scale
            wheel = max(-127, min(127, self._wheel))
            self._wheel = 0
            if dx or dy or wheel or buttons != self._last_mouse_buttons:
                out.frames.append(MouseReport(buttons, dx, dy, wheel).encode())
                self._last_mouse_buttons = buttons
        else:
            self._mouse_dx = self._mouse_dy = 0.0
            self._wheel = 0

        for t in self._pending_taps:
            out.frames.append(t.encode())
        self._pending_taps.clear()


def _add(ax: float, ay: float, bx: float, by: float):
    x, y = ax + bx, ay + by
    m = math.hypot(x, y)
    if m > 1.0:
        x, y = x / m, y / m
    return x, y
