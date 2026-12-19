import math

from iphone_bridge.mapping import STICK_MAX, MappingEngine
from iphone_bridge.profile import BUILTIN_DIR, Profile, load_profile
from iphone_bridge.protocol import (BUTTON_BITS, TAP_ACTION_DOWN, TAP_ACTION_UP, TAP_FLAG_HOME, FrameParser,
                                    Msg, decode_gamepad)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


def frames(out):
    res = []
    for f in out.frames:
        res.extend(FrameParser().feed(f))
    return res


def shooter(clock):
    return MappingEngine(load_profile(BUILTIN_DIR / "shooter.json"), clock=clock)


def test_buttons_and_triggers():
    c = Clock()
    e = shooter(c)
    e.key_down("Space")
    e.key_down("MouseLeft")
    e.key_down("MouseRight")
    g = e.tick().gamepad
    assert g.buttons & BUTTON_BITS["A"]
    assert g.rt == 1023 and g.lt == 1023
    e.key_up("Space")
    c.advance(0.004)
    assert not (e.tick().gamepad.buttons & BUTTON_BITS["A"])


def test_wasd_diagonal_is_normalised_and_walk_modifier():
    c = Clock()
    e = shooter(c)
    e.key_down("W")
    e.key_down("D")
    g = e.tick().gamepad
    assert g.ly < 0 and g.lx > 0
    assert abs(math.hypot(g.lx, g.ly) - STICK_MAX) < 2
    e.key_down("Alt")
    c.advance(0.004)
    g = e.tick().gamepad
    assert abs(math.hypot(g.lx, g.ly) - 0.45 * STICK_MAX) < 3


def test_opposite_keys_cancel():
    c = Clock()
    e = shooter(c)
    e.key_down("A")
    e.key_down("D")
    assert e.tick().gamepad.lx == 0


def test_mouse_moves_right_stick_and_returns_to_centre():
    c = Clock()
    e = shooter(c)
    e.tick()
    c.advance(0.004)
    e.mouse_move(40, 0)
    g = e.tick().gamepad
    assert g.rx > 0.14 * STICK_MAX  # at least past the dead-zone compensation
    assert g.ry == 0
    # mouse stops: value held briefly (hold_ms=30) then back to zero
    c.advance(0.004)
    assert e.tick().gamepad.rx > 0
    c.advance(0.05)
    assert e.tick().gamepad.rx == 0


def test_faster_mouse_means_more_stick():
    vals = []
    for d in (5, 20, 80):
        c = Clock()
        e = shooter(c)
        e.tick()
        c.advance(0.004)
        e.mouse_move(d, 0)
        vals.append(e.tick().gamepad.rx)
    assert vals[0] < vals[1] < vals[2] <= STICK_MAX


def test_dpad_from_arrows():
    c = Clock()
    e = shooter(c)
    e.key_down("Up")
    e.key_down("Right")
    assert e.tick().gamepad.hat == 2


def test_keepalive_and_change_only_sending():
    c = Clock()
    e = shooter(c)
    assert len(e.tick().frames) == 1      # first state
    c.advance(0.004)
    assert len(e.tick().frames) == 0      # unchanged, too soon
    c.advance(0.06)
    assert len(e.tick().frames) == 1      # keep-alive
    e.key_down("R")
    c.advance(0.004)
    fr = frames(e.tick())
    assert fr[0].type == Msg.GAMEPAD and decode_gamepad(fr[0].payload).buttons & BUTTON_BITS["X"]


def test_key_repeat_is_ignored_and_toggle_works():
    c = Clock()
    p = Profile.from_dict({"name": "t", "buttons": {"C": "B"}, "toggles": ["C"], "mouse_stick": {"enabled": False}})
    e = MappingEngine(p, clock=c)
    e.key_down("C")
    e.key_down("C")  # OS auto-repeat
    e.key_up("C")
    assert e.tick().gamepad.buttons & BUTTON_BITS["B"]   # toggled on
    e.key_down("C")
    e.key_up("C")
    c.advance(0.004)
    assert not e.tick().gamepad.buttons & BUTTON_BITS["B"]  # toggled off


def test_turbo_pulses():
    c = Clock()
    p = Profile.from_dict({"name": "t", "buttons": {"J": "A"}, "turbo": {"J": 10}, "mouse_stick": {"enabled": False}})
    e = MappingEngine(p, clock=c)
    e.key_down("J")
    states = []
    for _ in range(50):  # 0.2 s at 250 Hz
        states.append(bool(e.tick().gamepad.buttons & BUTTON_BITS["A"]))
        c.advance(0.004)
    presses = sum(1 for a, b in zip(states, states[1:]) if b and not a) + (1 if states[0] else 0)
    assert 2 <= presses <= 3


def test_release_all():
    c = Clock()
    e = shooter(c)
    e.key_down("W")
    e.key_down("Space")
    e.release_all()
    g = e.tick().gamepad
    assert g.buttons == 0 and g.lx == 0 and g.ly == 0


def kbm_engine(c):
    return MappingEngine(load_profile(BUILTIN_DIR / "keyboard_mouse_taps.json"), clock=c)


def test_kbm_keyboard_passthrough_with_modifiers():
    c = Clock()
    e = kbm_engine(c)
    e.key_down("Shift")
    e.key_down("H")
    fr = frames(e.tick())
    types = [f.type for f in fr]
    assert Msg.TAP_CONFIG in types
    kb = [f for f in fr if f.type == Msg.KEYBOARD][0]
    assert kb.payload[0] == 0x02 and kb.payload[1] == 0x0B  # Shift + 'h'


def test_kbm_mouse_passthrough_keeps_fractions():
    c = Clock()
    p = Profile.from_dict({"name": "t", "mode": "kbm_ble", "mouse_scale": 0.5})
    e = MappingEngine(p, clock=c)
    e.tick()
    total = 0
    for _ in range(4):
        e.mouse_move(3, 0)  # 1.5 counts each after scaling
        c.advance(0.004)
        for f in frames(e.tick()):
            if f.type == Msg.MOUSE:
                total += int.from_bytes(f.payload[1:3], "little", signed=True)
    assert total == 6


def test_tap_keys_send_taps_not_keystrokes():
    c = Clock()
    e = kbm_engine(c)
    e.tick()
    e.key_down("Space")
    c.advance(0.004)
    fr = frames(e.tick())
    taps = [f for f in fr if f.type == Msg.TAP]
    assert len(taps) == 1
    x = int.from_bytes(taps[0].payload[0:2], "little")
    y = int.from_bytes(taps[0].payload[2:4], "little")
    assert x == round(0.85 * 1250) and y == round(0.88 * 2700)
    assert taps[0].payload[6] & TAP_FLAG_HOME
    kbs = [f for f in fr if f.type == Msg.KEYBOARD]
    assert all(f.payload[1] == 0 for f in kbs)  # Space was not typed


def test_hold_tap_sends_down_then_up():
    c = Clock()
    e = kbm_engine(c)
    e.tick()
    e.key_down("F")
    c.advance(0.004)
    down = [f for f in frames(e.tick()) if f.type == Msg.TAP][0]
    assert down.payload[6] & 0x06 == TAP_ACTION_DOWN
    e.key_up("F")
    c.advance(0.004)
    up = [f for f in frames(e.tick()) if f.type == Msg.TAP][0]
    assert up.payload[6] & 0x06 == TAP_ACTION_UP


def test_wheel_as_button_is_a_single_pulse():
    c = Clock()
    e = shooter(c)
    e.wheel(1)
    assert e.tick().gamepad.buttons & BUTTON_BITS["Y"]
    c.advance(0.004)
    assert not e.tick().gamepad.buttons & BUTTON_BITS["Y"]
