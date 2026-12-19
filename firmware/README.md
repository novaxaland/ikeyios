# Dongle firmware

Runs on an ESP32 board plugged into the laptop. It receives small frames from
the desktop app over USB-serial and presents itself to the iPhone as a
Bluetooth LE (or USB) input device. Nothing has to be installed on the iPhone.

| Mode | Name on the iPhone | What it is | Boards |
|---|---|---|---|
| `xbox_ble` (0) | Xbox Wireless Controller | Bluetooth LE controller with the Xbox Series controller IDs and report layout (experimental on iOS, see `docs/LIMITATIONS.md`) | ESP32, ESP32-S3 |
| `kbm_ble` (1) | iPhone Bridge | Bluetooth LE keyboard + mouse | ESP32, ESP32-S3 |
| `kbm_usb` (2) | iPhone Bridge | USB keyboard + mouse on the S3's native USB port | ESP32-S3 only |

The mode is saved in flash. The app switches it for you (the board restarts).
You can also hold the **BOOT** button for 2 seconds to step to the next mode.

## Build and flash

1. Install [PlatformIO](https://platformio.org/install) (VS Code extension, or `pip install platformio`).
2. Plug the board into the laptop. On an ESP32-S3-DevKitC-1 use the port marked **COM** (or UART).
3. Build and upload:

```sh
cd firmware
pio run -e esp32s3 -t upload      # ESP32-S3 DevKitC-1 (recommended)
pio run -e esp32 -t upload        # classic ESP32 DevKit
pio device monitor -b 460800      # optional: watch the "@IB STATUS" lines
```

If the upload can't connect, hold **BOOT**, tap **RST**, release **BOOT**, and try again.

## Wiring for USB mode (ESP32-S3)

```
Laptop USB ──── [COM port]  ESP32-S3-DevKitC-1  [USB port] ──── iPhone
                 (serial from the app)          (USB keyboard + mouse to the iPhone)
```

USB-C iPhones connect with a normal USB-C cable. Lightning iPhones need Apple's
*Lightning to USB Camera Adapter*. The board is powered from the laptop side.

## Tests without hardware

```sh
make -C test_host            # protocol + tap engine unit tests (gcc)
make -C test_host compile-check   # compiles main.cpp against stand-in headers for both boards
```

`compile-check` only checks our own code against copies of the library
signatures. The real build is `pio run`, which the GitHub Actions workflow runs.

## Files

- `src/ib_protocol.[ch]`: frame format shared with the desktop app (plain C, unit-tested)
- `src/ib_tap.[ch]`: tap engine: homes the AssistiveTouch pointer and moves it with paced reports
- `src/main.cpp`: modes, HID back-ends, fail-safe (releases everything if the laptop goes quiet for 0.5 s)
