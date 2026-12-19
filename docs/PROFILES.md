# Writing profiles

Profiles are JSON files. Built-in ones are in `desktop/iphone_bridge/profiles/`. Profiles you save in the
app go to `%APPDATA%\iphone-bridge\profiles` (Windows) or `~/.config/iphone-bridge/profiles` (Linux);
a file there with the same name as a built-in one replaces it.

Check a file: `iphone-bridge check my_profile.json`

## Controller profile

```json
{
  "name": "My shooter",
  "mode": "xbox_ble",
  "buttons": { "MouseLeft": "RT", "MouseRight": "LT", "Space": "A", "R": "X", "WheelUp": "Y" },
  "toggles": ["Ctrl"],
  "turbo": { "MouseX1": 12 },
  "left_stick": { "up": "W", "down": "S", "left": "A", "right": "D", "walk_modifier": "Alt", "walk_scale": 0.45 },
  "right_stick_keys": { "up": "I", "down": "K", "left": "J", "right": "L" },
  "mouse_stick": { "enabled": true, "target": "right", "sensitivity": 14, "curve": 0.85,
                   "deadzone_compensation": 0.14, "smoothing": 0.3, "hold_ms": 30, "invert_y": false },
  "trigger_value": 1023,
  "capture_hotkey": "F8"
}
```

Targets: `A B X Y LB RB LT RT LS RS VIEW MENU HOME SHARE DPAD_UP DPAD_DOWN DPAD_LEFT DPAD_RIGHT`.

## Keyboard + mouse profile

```json
{
  "name": "Card game",
  "mode": "kbm_ble",
  "passthrough_keyboard": true,
  "passthrough_mouse": true,
  "mouse_scale": 1.0,
  "taps": [
    { "key": "1", "x": 0.2, "y": 0.85, "action": "click", "hold_ms": 40, "label": "Card 1" },
    { "key": "Space", "x": 0.5, "y": 0.5, "action": "hold", "label": "Hold to charge" }
  ],
  "tap_settings": { "width_counts": 1250, "height_counts": 2700, "step": 10, "interval_ms": 8,
                    "home_reports": 25, "home_every_tap": true }
}
```

`x` and `y` go from 0 to 1 across the portrait screen (0, 0 = top-left). Keys used for taps are not typed.

## Key names

Letters `A`–`Z`, digits `0`–`9`, `F1`–`F12`, `Space Enter Esc Tab Backspace CapsLock`,
`Shift ShiftR Ctrl CtrlR Alt AltR Cmd CmdR`, `Up Down Left Right Home End PageUp PageDown Insert Delete`,
`Num0`–`Num9 Num+ Num- Num* Num/ Num. NumEnter`, punctuation `- = [ ] \ ; ' ` , . /`,
mouse `MouseLeft MouseRight MouseMiddle MouseX1 MouseX2`, wheel `WheelUp WheelDown`.
Lower-case and common aliases (`space`, `ctrl_l`, `lmb`) are accepted.
