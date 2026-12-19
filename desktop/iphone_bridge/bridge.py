"""Ties capture, mapping engine and dongle link together with a fixed-rate send loop."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

from .link import Link
from .mapping import MappingEngine
from .profile import Profile
from .protocol import GamepadState, encode_release_all

log = logging.getLogger(__name__)

TICK_HZ = 250


class Bridge:
    def __init__(self, link: Link, profile: Profile, on_state: Optional[Callable[[Optional[GamepadState]], None]] = None):
        self.link = link
        self.engine = MappingEngine(profile)
        self.on_state = on_state
        self.capturing = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.frames_sent = 0

    @property
    def profile(self) -> Profile:
        return self.engine.profile

    def set_profile(self, profile: Profile, switch_mode: bool = True) -> None:
        self.link.send(encode_release_all())
        self.engine.set_profile(profile)
        if switch_mode and self.link.status.get("mode") not in (None, profile.mode, "dry_run"):
            log.info("dongle mode %s -> %s (the dongle restarts)", self.link.status.get("mode"), profile.mode)
            self.link.set_mode(profile.mode_enum)

    # event entry points (called from the capture thread)
    def key(self, name: str, down: bool) -> None:
        (self.engine.key_down if down else self.engine.key_up)(name)

    def move(self, dx: int, dy: int) -> None:
        self.engine.mouse_move(dx, dy)

    def wheel(self, steps: int) -> None:
        self.engine.wheel(steps)

    def set_capturing(self, active: bool) -> None:
        self.capturing = active
        if not active:
            self.engine.release_all()
            self.link.send(encode_release_all())

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="bridge-loop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(1)
        self.link.send(encode_release_all())

    def _loop(self) -> None:
        period = 1.0 / TICK_HZ
        next_t = time.perf_counter()
        while not self._stop.is_set():
            if self.capturing:
                out = self.engine.tick()
                for f in out.frames:
                    self.link.send(f)
                    self.frames_sent += 1
                if self.on_state and out.gamepad is not None:
                    self.on_state(out.gamepad)
            next_t += period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.perf_counter()
