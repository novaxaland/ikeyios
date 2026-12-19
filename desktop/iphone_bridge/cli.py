"""Command line entry point.

    iphone-bridge                 open the app window (needs PySide6)
    iphone-bridge ports           list serial ports and find the dongle
    iphone-bridge profiles        list profiles
    iphone-bridge check FILE      validate a profile file
    iphone-bridge run -p shooter  run without a window (F8 = capture on/off)
    iphone-bridge mode kbm_ble    switch the dongle mode
    iphone-bridge mirror          start the AirPlay receiver only
    iphone-bridge tap 0.5 0.5     tap a point (keyboard+mouse modes, for calibration)
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from . import __version__
from .link import DryRunLink, Link, SerialLink, auto_connect, find_ports, probe
from .mirror import MirrorProcess, MirrorSettings
from .profile import Profile, ProfileError, list_profiles, load_profile
from .protocol import Mode, Tap, TapConfig, TAP_FLAG_HOME, TAP_ACTION_CLICK


def resolve_profile(name_or_path: str) -> Profile:
    p = Path(name_or_path)
    if p.suffix == ".json" and p.exists():
        return load_profile(p)
    profiles = list_profiles()
    if name_or_path in profiles:
        return load_profile(profiles[name_or_path])
    raise SystemExit(f"profile {name_or_path!r} not found. Available: {', '.join(profiles)}")


def open_link(port: Optional[str], dry_run: bool) -> Link:
    if dry_run:
        return DryRunLink(echo=lambda b: print("TX", b.hex(" ")))
    if port:
        return SerialLink(port)
    link = auto_connect()
    if not link:
        raise SystemExit("No dongle found. Plug in the ESP32 (UART/COM port), or pass --port, or use --dry-run.")
    return link


def cmd_ports(args) -> int:
    ports = find_ports()
    if not ports:
        print("No serial ports found.")
        return 1
    for p in ports:
        tag = f" [{p['chip']}]" if p["chip"] else ""
        line = f"{p['device']}: {p['description']}{tag}"
        if args.probe and p["likely_esp32"]:
            info = probe(p["device"])
            line += f"  -> dongle fw={info.get('fw')} mode={info.get('mode')}" if info else "  -> no answer"
        print(line)
    return 0


def cmd_profiles(args) -> int:
    for key, path in list_profiles().items():
        try:
            prof = load_profile(path)
            print(f"{key:24s} {prof.mode:9s} {prof.name}")
        except ProfileError as e:
            print(f"{key:24s} INVALID: {e}")
    return 0


def cmd_check(args) -> int:
    try:
        prof = load_profile(args.file)
    except ProfileError as e:
        print(e)
        return 1
    print(f"OK: {prof.name} ({prof.mode}), {len(prof.buttons)} buttons, {len(prof.taps)} taps")
    return 0


def cmd_mode(args) -> int:
    link = open_link(args.port, args.dry_run)
    link.set_mode(Mode.from_key(args.mode))
    print(f"Mode set to {args.mode}. The dongle restarts; pair it again on the iPhone if asked.")
    link.close()
    return 0


def cmd_tap(args) -> int:
    prof = resolve_profile(args.profile)
    s = prof.tap_settings
    link = open_link(args.port, args.dry_run)
    link.send(TapConfig(s.step, s.interval_ms, s.home_reports).encode())
    link.send(Tap(round(args.x * s.width_counts), round(args.y * s.height_counts), 40,
                  TAP_FLAG_HOME | TAP_ACTION_CLICK).encode())
    time.sleep(1.5)
    link.close()
    return 0


def cmd_mirror(args) -> int:
    mp = MirrorProcess(MirrorSettings(executable=args.uxplay or "", fullscreen=args.fullscreen), on_log=print)
    cmd = mp.start()
    print("Running:", " ".join(cmd))
    print("On the iPhone: Control Center > Screen Mirroring > 'iPhone Bridge'. Ctrl+C to stop.")
    try:
        while mp.running:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    mp.stop()
    return 0


def cmd_run(args) -> int:
    from .bridge import Bridge
    from .capture import InputCapture

    prof = resolve_profile(args.profile)
    link = open_link(args.port, args.dry_run)
    link.on_status(lambda k, f: k in ("HELLO", "REBOOT", "ERR", "FAILSAFE", "DISCONNECTED") and print(f"[dongle] {k} {f}"))
    bridge = Bridge(link, prof)
    time.sleep(0.3)
    bridge.set_profile(prof)
    mirror = None
    if args.mirror:
        mirror = MirrorProcess(MirrorSettings(executable=args.uxplay or ""))
        mirror.start()

    def toggled(active: bool) -> None:
        bridge.set_capturing(active)
        print("CAPTURE ON  (keyboard and mouse go to the iPhone; press %s to stop)" % prof.capture_hotkey
              if active else "capture off (laptop works normally)")

    cap = InputCapture(bridge.key, bridge.move, bridge.wheel, on_toggle=toggled, hotkey=prof.capture_hotkey)
    cap.start()
    bridge.start()
    print(f"Profile: {prof.name} [{prof.mode}]. Press {prof.capture_hotkey} to start/stop capture, Ctrl+C to quit.")
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        while not stop.is_set():
            stop.wait(0.5)
    finally:
        cap.stop()
        bridge.stop()
        link.close()
        if mirror:
            mirror.stop()
    return 0


def cmd_gui(args) -> int:
    try:
        from .gui.app import run_app
    except ImportError as e:
        print(f"The window needs PySide6 ({e}). Install it with:  pip install PySide6")
        return 1
    return run_app()


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="iphone-bridge", description="Play iPhone games with your laptop keyboard and mouse.")
    ap.add_argument("--version", action="version", version=f"iphone-bridge {__version__}")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("gui", help="open the app window").set_defaults(func=cmd_gui)

    p = sub.add_parser("ports", help="list serial ports")
    p.add_argument("--probe", action="store_true", help="ask each ESP32-looking port whether it is the dongle")
    p.set_defaults(func=cmd_ports)

    sub.add_parser("profiles", help="list profiles").set_defaults(func=cmd_profiles)

    p = sub.add_parser("check", help="validate a profile JSON file")
    p.add_argument("file")
    p.set_defaults(func=cmd_check)

    def link_opts(p):
        p.add_argument("--port", help="serial port, e.g. COM5 or /dev/ttyUSB0 (default: auto)")
        p.add_argument("--dry-run", action="store_true", help="no dongle: print the frames instead")

    p = sub.add_parser("run", help="run without a window")
    p.add_argument("-p", "--profile", default="shooter")
    p.add_argument("--mirror", action="store_true", help="also start the AirPlay receiver")
    p.add_argument("--uxplay", help="path to uxplay")
    link_opts(p)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("mode", help="switch dongle mode")
    p.add_argument("mode", choices=[m.key for m in Mode])
    link_opts(p)
    p.set_defaults(func=cmd_mode)

    p = sub.add_parser("tap", help="tap a screen point (0..1, 0..1) for calibration")
    p.add_argument("x", type=float)
    p.add_argument("y", type=float)
    p.add_argument("-p", "--profile", default="keyboard_mouse_taps")
    link_opts(p)
    p.set_defaults(func=cmd_tap)

    p = sub.add_parser("mirror", help="start the AirPlay receiver only")
    p.add_argument("--uxplay", help="path to uxplay")
    p.add_argument("--fullscreen", action="store_true")
    p.set_defaults(func=cmd_mirror)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    if not args.cmd:
        args.func = cmd_gui
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
