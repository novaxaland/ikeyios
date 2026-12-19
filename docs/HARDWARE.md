# Hardware

## Recommended: ESP32-S3-DevKitC-1

- Bluetooth LE for the controller and keyboard+mouse modes
- **Two USB-C ports**: `COM` (USB-serial chip) goes to the laptop, `USB` (native USB) can go to the
  iPhone for the cable mode (`kbm_usb`)
- Any memory size works (N8, N8R8, N16R8 ...). Clones of this board are fine if they have both ports.

## Also works: classic ESP32 DevKit (ESP32-WROOM-32)

- Bluetooth modes only (`xbox_ble`, `kbm_ble`)
- One micro-USB or USB-C port, to the laptop
- Build with `pio run -e esp32 -t upload`

## Not supported

- **ESP32-S2**: no Bluetooth.
- ESP32-C3 / C6 / H2: have Bluetooth LE and would likely work for the Bluetooth modes, but there is no
  build target for them yet (pull requests welcome).

## Cables and adapters

- A USB **data** cable for the laptop side (some cheap cables only charge).
- Cable mode with a **USB-C iPhone** (iPhone 15 and newer): a USB-C to USB-C data cable from the board's
  `USB` port to the phone.
- Cable mode with a **Lightning iPhone**: Apple's *Lightning to USB Camera Adapter* (or the USB 3 version)
  plus a USB-A to USB-C cable to the board's `USB` port.

## Power

The board is powered by the laptop. In cable mode the iPhone side only carries data; both grounds are
joined through the board, which is normal for USB.

## Range and latency

Bluetooth LE reports go out at the connection interval the iPhone picks (usually 7.5 to 15 ms). Keep the
dongle within a couple of metres of the phone. A USB extension cable helps when the laptop's metal case
blocks the signal.
