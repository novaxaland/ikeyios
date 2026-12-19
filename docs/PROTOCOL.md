# Serial protocol (laptop → dongle)

USB-serial at **460800 baud**, 8N1. All numbers little-endian.

```
0xA5 0x5A | type (1) | len (1) | payload (len, max 32) | crc8 (1)
```

`crc8` = CRC-8 (polynomial 0x07, initial 0x00, no reflection) over `type`, `len` and `payload`
(check value: `"123456789"` → `0xF4`). Bad frames are dropped and counted.

| type | name | payload |
|---|---|---|
| 0x01 | GAMEPAD | `u16 buttons, i16 lx, i16 ly, i16 rx, i16 ry, u16 lt, u16 rt, u8 hat, u8 share` (16 bytes) |
| 0x02 | KEYBOARD | `u8 modifiers, u8 keys[6]` (USB HID usage codes) |
| 0x03 | MOUSE | `u8 buttons, i16 dx, i16 dy, i8 wheel`. Big moves are split into ±127 steps by the dongle |
| 0x04 | TAP | `u16 x, u16 y, u16 hold_ms, u8 flags` (x, y in pointer counts from the top-left corner) |
| 0x05 | MODE | `u8 mode` (0 xbox_ble, 1 kbm_ble, 2 kbm_usb). Saved in flash, dongle restarts |
| 0x06 | PING | up to 4 bytes, answered with `@IB PONG <hex>` |
| 0x07 | RELEASE_ALL | none |
| 0x08 | TAP_CONFIG | `u8 step, u8 interval_ms, u8 home_reports` (defaults 10, 8, 25) |

Gamepad buttons: A `0x0001`, B `0x0002`, X `0x0008`, Y `0x0010`, LB `0x0040`, RB `0x0080`,
View `0x0400`, Menu `0x0800`, Home `0x1000`, LS `0x2000`, RS `0x4000`. Sticks −32768..32767 (+y = down),
triggers 0..1023, hat 0 = none, 1 = up, clockwise to 8 = up-left.

TAP flags: bit 0 = home the pointer first; bits 1–2 = action (0 click, 1 press and keep down,
2 release, 3 move only).

## Dongle → laptop

Text lines:

```
@IB HELLO fw=1.0.0 board=esp32s3 mode=xbox_ble usb_hid=1
@IB STATUS fw=1.0.0 board=esp32s3 mode=xbox_ble connected=1 frames=1234 crc_errors=0 tap_busy=0
@IB REBOOT mode=kbm_ble
@IB FAILSAFE released_all
@IB ERR <reason>
```

## Fail-safe

The app resends its state at least every 50 ms while capture is on. If the dongle hears nothing for
500 ms it releases every key, button, stick and tap.
