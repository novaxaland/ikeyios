"""Screen mirroring: runs an AirPlay receiver (UxPlay) that shows the iPhone screen.

On the iPhone: Control Center -> Screen Mirroring -> pick the receiver name.
The laptop and the iPhone must be on the same Wi-Fi network (or the laptop can
join the iPhone's Personal Hotspot).
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from typing import Callable, List, Optional

log = logging.getLogger(__name__)


@dataclass
class MirrorSettings:
    executable: str = ""            # empty = look for "uxplay" on PATH
    name: str = "iPhone Bridge"     # name shown in the iPhone's Screen Mirroring list
    fps: int = 60
    low_latency: bool = True        # -vsync no: no audio/video sync, lowest delay
    fullscreen: bool = False
    resolution: str = ""            # e.g. "1920x1080"; empty = UxPlay default
    fixed_ports: bool = False       # -p: fixed ports, easier firewall rules
    extra_args: List[str] = field(default_factory=list)


def find_uxplay(explicit: str = "") -> Optional[str]:
    if explicit:
        return explicit if os.path.isfile(explicit) else shutil.which(explicit)
    found = shutil.which("uxplay")
    if found:
        return found
    if sys.platform.startswith("win"):
        for c in (r"C:\msys64\ucrt64\bin\uxplay.exe", r"C:\msys64\mingw64\bin\uxplay.exe",
                  os.path.expandvars(r"%LOCALAPPDATA%\UxPlay\uxplay.exe")):
            if os.path.isfile(c):
                return c
    return None


def build_command(exe: str, s: MirrorSettings) -> List[str]:
    cmd = [exe, "-n", s.name, "-nh"]
    if s.fps:
        cmd += ["-fps", str(int(s.fps))]
    if s.low_latency:
        cmd += ["-vsync", "no"]
    if s.fullscreen:
        cmd += ["-fs"]
    if s.resolution:
        cmd += ["-s", s.resolution]
    if s.fixed_ports:
        cmd += ["-p"]
    cmd += list(s.extra_args)
    return cmd


class MirrorProcess:
    def __init__(self, settings: Optional[MirrorSettings] = None, on_log: Optional[Callable[[str], None]] = None):
        self.settings = settings or MirrorSettings()
        self.on_log = on_log
        self._proc: Optional[subprocess.Popen] = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> List[str]:
        if self.running:
            return []
        exe = find_uxplay(self.settings.executable)
        if not exe:
            raise FileNotFoundError(
                "UxPlay was not found. Install it (see docs/MIRRORING.md) or set its path in Settings.")
        cmd = build_command(exe, self.settings)
        log.info("starting mirror: %s", " ".join(cmd))
        flags = 0
        if sys.platform.startswith("win"):
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      encoding="utf-8", errors="replace", creationflags=flags)
        threading.Thread(target=self._pump, daemon=True).start()
        return cmd

    def _pump(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            if self.on_log:
                self.on_log(line.rstrip())

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
