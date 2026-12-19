# iPhone Bridge

**Play iPhone games with your laptop's keyboard and mouse, and see the iPhone screen on the laptop.**
Open source, by NOVAX STUDIO.

[کوردی (سۆرانی) لە خوارەوەیە ↓](#کوردی)

```
            Wi-Fi (AirPlay screen mirror)
  iPhone ───────────────────────────────────▶ Laptop: UxPlay window shows the iPhone screen
     ▲                                           │
     │ Bluetooth LE  (or USB on ESP32-S3)        │ keyboard + mouse captured by the iPhone Bridge app
     │                                           ▼
  ESP32 dongle ◀────────── USB serial ──────── iPhone Bridge app (key mapping, profiles)
```

## Why a dongle?

iOS has no way for another device or app to inject touches, so a "scrcpy for iPhone" that taps the
screen for you is not possible on a normal (not jailbroken) iPhone. What iOS *does* accept without any
app on the phone:

1. **Screen mirroring** to an AirPlay receiver: the laptop runs [UxPlay](https://github.com/FDH2/UxPlay).
2. **Bluetooth keyboards, mice and game controllers.** A laptop can't pretend to be one of these over
   Bluetooth (Windows blocks it), so a cheap **ESP32 board** does that part. The app tells the dongle what
   to send over a USB cable.

## What you get

| | Controller mode (`xbox_ble`) | Keyboard + mouse (`kbm_ble`, `kbm_usb`) |
|---|---|---|
| How the iPhone sees the dongle | An Xbox Series style Bluetooth controller | A Bluetooth (or USB) keyboard and mouse |
| Works in | Games that support game controllers | Everything: typing, the AssistiveTouch pointer, games that read a keyboard |
| Keyboard/mouse mapping | WASD → left stick, mouse → right stick (aim), any key → any button, toggle, turbo | Your keys type; your mouse moves the pointer; **tap points** let a key tap a spot on screen |
| Status | **Experimental**: iOS accepts only known controllers and may not accept this one, see [limits](docs/LIMITATIONS.md) | Standard keyboard and mouse that iOS supports |

Desktop app features:

- Window with live controller preview, profile picker, dongle status, one-click screen mirror
- Key mapping editor (press a key to bind it), mouse-aim tuning (sensitivity, curve, dead-zone jump,
  smoothing), toggle and turbo keys, walk key
- Tap-point editor: click on a phone outline to place a tap, drag to move, calibration test buttons
- 6 ready profiles: shooter, action/adventure, racing, platformer, keyboard+mouse with taps, USB
- **F8** turns capture on and off at any time; on Windows, captured input is blocked from the laptop
- Fail-safe: if the app stops, the dongle releases every key within half a second
- Command line mode for scripting and testing without a window, and a `--dry-run` mode without hardware

## What you need

- A laptop with Windows 10/11 or Linux (macOS should work but is untested), Python 3.9+
- **ESP32-S3-DevKitC-1** board (recommended, about the price of a meal), or any classic ESP32 DevKit
  (Bluetooth modes only). See [docs/HARDWARE.md](docs/HARDWARE.md).
- A USB data cable for the board
- iPhone and laptop on the same Wi-Fi for the screen mirror

## Quick start

```sh
# 1. flash the dongle (once)
pip install platformio
cd firmware && pio run -e esp32s3 -t upload && cd ..

# 2. install and open the app
cd desktop
pip install -e ".[gui]"
iphone-bridge
```

Then:

1. Press **Connect** (the dongle's port is picked automatically).
2. Pick a profile. The dongle switches to the mode the profile needs and restarts.
3. On the iPhone: **Settings → Bluetooth** → pair **Xbox Wireless Controller** (controller mode) or
   **iPhone Bridge** (keyboard + mouse). For the pointer, turn on
   **Settings → Accessibility → Touch → AssistiveTouch**.
4. Install UxPlay ([docs/MIRRORING.md](docs/MIRRORING.md)), press **Start screen mirror**, and on the
   iPhone open **Control Center → Screen Mirroring → iPhone Bridge**.
5. Press **F8**. Your keyboard and mouse now control the iPhone. **F8** again gives them back.

No window? `iphone-bridge run -p shooter --mirror` does the same from a terminal.

## Honest limits (read before buying parts)

- **Controller mode is not guaranteed on iOS.** iOS shows a fixed list of supported controllers under
  *Settings → General → Game Controller*. The dongle copies the Xbox Series controller's IDs and report
  layout, which is the best chance, but this has **not been tested on an iPhone yet**. If iOS doesn't
  accept it, keyboard + mouse mode still works.
- Even when accepted, only **games with controller support** react to it.
- iOS can't be given multi-touch from outside. **Tap points** move the AssistiveTouch pointer and click:
  one finger, portrait only (iOS has a bug that stops the pointer at the middle of the screen in
  landscape), and each tap takes roughly half a second when it re-homes the pointer.
- The screen mirror goes over Wi-Fi and has some delay. iOS doesn't mirror DRM video or passcode screens.
- On Windows, UxPlay has to be built with MSYS2 (steps in its README).
- Full list: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Project layout

```
firmware/        ESP32 / ESP32-S3 dongle (PlatformIO, Arduino) + host unit tests in C
desktop/         Python app: iphone_bridge/ (engine, capture, link, mirror, GUI) + tests/
  iphone_bridge/profiles/   built-in profiles (JSON)
docs/            hardware, mirroring, profiles, protocol, limits
.github/         CI: Python tests on Windows and Linux, firmware tests and PlatformIO build
```

## Development

```sh
cd desktop && pip install -e ".[gui,dev]" && pytest      # 41 tests, no hardware needed
make -C firmware/test_host test compile-check            # C tests for the dongle
iphone-bridge run -p shooter --dry-run                   # prints the frames instead of sending them
```

Write your own profile: [docs/PROFILES.md](docs/PROFILES.md). Serial format: [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Credits and licenses

- iPhone Bridge: MIT (see `LICENSE`).
- Dongle Bluetooth HID: [ESP32-BLE-CompositeHID](https://github.com/Mystfit/ESP32-BLE-CompositeHID) (MIT),
  [NimBLE-Arduino](https://github.com/h2zero/NimBLE-Arduino) (Apache-2.0).
- Screen mirroring: [UxPlay](https://github.com/FDH2/UxPlay) (GPL-3.0), run as a separate program, not bundled.
- Python: [pyserial](https://github.com/pyserial/pyserial), [pynput](https://github.com/moses-palmer/pynput)
  (LGPL-3.0), [PySide6](https://doc.qt.io/qtforpython/) (LGPL-3.0).
- The "tap at a point" pointer homing idea follows the approach described by Espressif's ESP32-S3 iPhone
  agent article (December 2026).

Xbox is a trademark of Microsoft. iPhone, iOS and AirPlay are trademarks of Apple. This project is not
affiliated with either company.

---

<div dir="rtl" align="right">

## کوردی

# iPhone Bridge (پردی ئایفۆن)

**یارییەکانی ئایفۆن بە کیبۆرد و ماوسی لاپتۆپ بکە، و شاشەی ئایفۆن لەسەر لاپتۆپ ببینە.**
پرۆژەیەکی کراوەیە (open source) لەلایەن NOVAX STUDIO.

### چۆن کار دەکات؟

- **شاشە:** ئایفۆن بە AirPlay لە ڕێگەی Wi-Fi شاشەکەی دەنێرێت بۆ لاپتۆپ. لاپتۆپ بەرنامەی UxPlay ی
  لەسەر دەبێت.
- **کۆنترۆڵ:** ئایفۆن ڕێگە نادات هیچ ئەپێک یان ئامێرێک دەست لە شاشەکەی بدات (touch). بەڵام کیبۆرد،
  ماوس و دەستەی یاری (controller) ی بلوتوز وەردەگرێت. لاپتۆپ خۆی ناتوانێت ببێتە ئەوانە، بۆیە
  بۆردێکی بچووکی **ESP32** بەکاردێنین کە بە USB دەچێتە لاپتۆپەکە و بە بلوتوز دەچێتە ئایفۆنەکە.

### سێ مۆد هەیە

1. **مۆدی کۆنترۆڵەر (`xbox_ble`):** ئایفۆن دۆنگڵەکە وەک کۆنترۆڵەری Xbox دەبینێت. WASD بۆ ڕۆیشتن،
   ماوس بۆ نیشانگرتن، هەر دوگمەیەک بۆ هەر دوگمەیەکی کۆنترۆڵەر. تەنها لەو یاریانە کار دەکات کە
   کۆنترۆڵەریان تێدایە. **ئەمە هێشتا تاقی نەکراوەتەوە لەسەر ئایفۆن**، چونکە iOS تەنها لیستێکی دیاریکراو
   لە کۆنترۆڵەر وەردەگرێت.
2. **کیبۆرد + ماوس بە بلوتوز (`kbm_ble`):** کیبۆردەکەت دەنووسێت لەسەر ئایفۆن و ماوسەکەت نیشاندەری
   AssistiveTouch دەجوڵێنێت (کلیک = دەستلێدان). دەتوانیت **خاڵی دەستلێدان** دابنێیت: دوگمەیەک
   دادەگریت و ئایفۆن ئەو شوێنەی شاشە دەگرێت.
3. **کیبۆرد + ماوس بە وایەر (`kbm_usb`):** هەمان شت بە کێبڵی USB، تەنها بە بۆردی ESP32-S3.

### پێویستیەکان

- لاپتۆپی Windows یان Linux، و Python 3.9 یان نوێتر
- بۆردی **ESP32-S3-DevKitC-1** (باشترینە) یان هەر ESP32 یەکی ئاسایی
- کێبڵی USB ی داتا
- ئایفۆن و لاپتۆپ لەسەر هەمان Wi-Fi بن

### دەستپێکردن

```sh
pip install platformio
cd firmware && pio run -e esp32s3 -t upload && cd ..
cd desktop
pip install -e ".[gui]"
iphone-bridge
```

دواتر:

1. دوگمەی **Connect** دابگرە.
2. پرۆفایلێک هەڵبژێرە (بۆ نموونە Shooter). دۆنگڵەکە خۆی دەگۆڕێت و دەکوژێتەوە و هەڵدەبێتەوە.
3. لە ئایفۆن: **Settings ← Bluetooth** و **Xbox Wireless Controller** یان **iPhone Bridge** هەڵبژێرە.
   بۆ ماوس، **Settings ← Accessibility ← Touch ← AssistiveTouch** هەڵبکە.
4. UxPlay دابمەزرێنە (بڕوانە `docs/MIRRORING.md`)، دوگمەی **Start screen mirror** دابگرە، و لە
   ئایفۆن **Control Center ← Screen Mirroring ← iPhone Bridge** هەڵبژێرە.
5. **F8** دابگرە: ئێستا کیبۆرد و ماوس ئایفۆن کۆنترۆڵ دەکەن. دووبارە **F8** = دەگەڕێنەوە بۆ لاپتۆپ.

### سنوورەکان (بە ڕاستی)

- مۆدی کۆنترۆڵەر گەرەنتی نییە لەسەر iOS. ئەگەر ئایفۆن وەری نەگرت، مۆدی کیبۆرد و ماوس هەر کار دەکات.
- تەنها ئەو یاریانەی کۆنترۆڵەریان تێدایە بە مۆدی کۆنترۆڵەر کار دەکەن.
- خاڵی دەستلێدان: یەک پەنجە، تەنها کاتێک ئایفۆن ڕاست وەستاوە (portrait)، و هەر دەستلێدانێک نزیکەی
  نیو چرکە دەخایەنێت.
- شاشە بە Wi-Fi دێت و کەمێک دواکەوتنی هەیە.
- لە Windows، دەبێت UxPlay بە MSYS2 دروست بکرێت.

### مۆڵەت

MIT. بە ئازادی بەکاریبهێنە، بیگۆڕە و بڵاوی بکەرەوە.

</div>
