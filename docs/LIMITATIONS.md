# Limits, honestly

## What iOS allows

A normal (not jailbroken) iPhone does **not** let another device or app create touches. Android tools like
scrcpy rely on that; on iOS it doesn't exist. iPhone Bridge therefore uses only what iOS accepts from any
accessory, without an app on the phone:

| iOS accepts | iPhone Bridge uses it for |
|---|---|
| AirPlay screen mirroring | Seeing the iPhone screen on the laptop |
| Bluetooth / USB keyboards | Typing, and games that read a hardware keyboard |
| Bluetooth / USB mice (AssistiveTouch pointer) | Pointing, clicking (= one tap), **tap points** |
| Supported game controllers | The controller mode |

## Controller mode (`xbox_ble`): experimental

- iOS only accepts game controllers it knows (Xbox, PlayStation, Switch Pro, MFi and some others).
  Generic Bluetooth gamepads pair but don't show up as controllers. Apple engineers confirmed on the
  developer forums that the system filters controllers to a list of known devices.
- The dongle copies the **Xbox Series controller (model 1914)** Bluetooth IDs (vendor 0x045E, product 0x0B13)
  and its report layout, using the ESP32-BLE-CompositeHID library. Windows, Linux and Android accept this.
  **Whether iOS accepts it has not been tested yet.** iOS may check more than the IDs.
- How to check: pair the dongle, then open **Settings → General → Game Controller**. If it is listed, the
  controller mode works. If not, use the keyboard + mouse mode.
- Even when accepted, only **games with controller support** react. Check the game's settings, or the
  App Store page, for controller support.
- Rumble from the game is received but not used.

## Keyboard + mouse modes (`kbm_ble`, `kbm_usb`)

- Pairing as a keyboard and mouse is standard and works on current iOS.
- Turn on **AssistiveTouch** (Settings → Accessibility → Touch) to get a pointer. A left click is a tap.
- Few iPhone games read a hardware keyboard. Text fields, menus and apps all work.
- **Tap points** drive the pointer into the top-left corner, then move it with equal steps so iOS
  pointer acceleration stays constant, then click:
  - **One finger at a time.** No pinch, no holding two buttons on screen at once.
  - **Portrait only.** In landscape, iOS stops the AssistiveTouch pointer at the middle of the screen
    (Apple bug reported since iOS 16.5 and still present in iOS 18.5).
  - **Slow-ish.** Re-homing takes about 0.4 s, plus the move. Turning off "home every tap" in the profile
    makes taps faster but they can drift. Good for menus, card games, turn-based and idle games; not for
    fast shooters.
  - Needs calibration once per phone and tracking-speed setting (Tap points → Calibration).
- USB mode needs the ESP32-S3 board's native USB port cabled to the iPhone.

## Screen mirror

- Wi-Fi only (see `MIRRORING.md` for why). Expect some delay.
- No DRM video, no passcode screen; mirroring stops when the phone locks.

## Laptop side

- **Windows**: captured keys and clicks are blocked from other programs while capture is on.
  Turn off *Enhance pointer precision* in Windows mouse settings for steadier aim.
- **Linux**: needs an X11 session (pynput does not capture under pure Wayland). Some desktops ignore
  input blocking; the cursor is re-centred instead.
- **macOS**: untested. The terminal or Python needs Accessibility and Input Monitoring permission.
- The mouse is read as cursor movement, not raw input, so very fast flicks can be clipped at the
  screen edge on some systems.

## What was tested

- Protocol, tap engine and dongle frame parser: unit tests in C (`firmware/test_host`).
- Desktop app: 41 Python tests (mapping, profiles, protocol, a Python-to-C frame check, the send loop,
  the window built off-screen).
- The firmware's `main.cpp` compiles against stand-in headers. The real PlatformIO build runs in the
  GitHub Actions workflow; it could not be run where this was written.
- **Not tested yet:** a real ESP32, a real iPhone, UxPlay on Windows. Please report results in issues.
