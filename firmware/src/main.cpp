/*
 * iPhone Bridge - dongle firmware (ESP32 / ESP32-S3)
 *
 * The laptop app sends small binary frames over the board's USB-serial port
 * (see ib_protocol.h). The dongle turns them into Bluetooth LE or USB HID
 * reports that the iPhone accepts without any app on the phone:
 *
 *   mode 0  XBOX_BLE  Bluetooth LE controller using the Xbox Series controller
 *                     identity and report layout (for games with controller support)
 *   mode 1  KBM_BLE   Bluetooth LE keyboard + mouse (AssistiveTouch pointer, taps)
 *   mode 2  KBM_USB   USB keyboard + mouse through the ESP32-S3 native USB port
 *                     (USB-C iPhones, or Lightning with Apple's camera adapter)
 *
 * The mode is stored in flash. Change it from the laptop app, or hold the
 * BOOT button for 2 seconds to step to the next mode.
 *
 * SPDX-License-Identifier: MIT
 */
#include <Arduino.h>
#include <Preferences.h>

#include <BleCompositeHID.h>
#include <XboxGamepadDevice.h>
#include <KeyboardDevice.h>
#include <MouseDevice.h>

#if IB_HAS_USB_HID
#include <USB.h>
#include <USBHIDKeyboard.h>
#include <USBHIDMouse.h>
#endif

#include "ib_protocol.h"
#include "ib_tap.h"

#ifndef IB_FW_VERSION
#define IB_FW_VERSION "dev"
#endif
#ifndef IB_BOARD
#define IB_BOARD "esp32"
#endif
#ifndef IB_SERIAL_BAUD
#define IB_SERIAL_BAUD 460800
#endif
#ifndef IB_XBOX_NAME
#define IB_XBOX_NAME "Xbox Wireless Controller"
#endif
#ifndef IB_KBM_NAME
#define IB_KBM_NAME "iPhone Bridge"
#endif
#ifndef IB_BOOT_PIN
#define IB_BOOT_PIN 0
#endif

static const uint32_t FAILSAFE_MS = 500;      // release everything if the laptop goes quiet
static const uint32_t MOUSE_PACE_MS = 4;      // max one pass-through mouse report per 4 ms
static const uint32_t STATUS_EVERY_MS = 1000; // status line to the laptop
static const uint32_t BOOT_HOLD_MS = 2000;    // hold BOOT this long to change mode

static const char *modeName(uint8_t m) {
    switch (m) {
    case IB_MODE_XBOX_BLE: return "xbox_ble";
    case IB_MODE_KBM_BLE: return "kbm_ble";
    case IB_MODE_KBM_USB: return "kbm_usb";
    default: return "unknown";
    }
}

// ---------------------------------------------------------------------------
// Output back-ends
// ---------------------------------------------------------------------------
class Output {
public:
    virtual ~Output() {}
    virtual void begin() = 0;
    virtual bool connected() = 0;
    virtual bool hasGamepad() { return false; }
    virtual bool hasKbm() { return false; }
    virtual void gamepad(const ib_gamepad_t &) {}
    virtual void keyboard(const ib_keyboard_t &) {}
    virtual void mouse(uint8_t /*buttons*/, int8_t /*dx*/, int8_t /*dy*/, int8_t /*wheel*/) {}
    virtual void releaseAll() = 0;
};

class XboxBleOutput : public Output {
public:
    void begin() override {
        auto *cfg = new XboxSeriesXControllerDeviceConfiguration();
        cfg->setAutoReport(false);
        BLEHostConfiguration host = cfg->getIdealHostConfiguration();
        _pad = new XboxGamepadDevice(cfg);
        _hid = new BleCompositeHID(IB_XBOX_NAME, "Microsoft", 100);
        _hid->addDevice(_pad);
        _hid->begin(host);
    }
    bool connected() override { return _hid && _hid->isConnected(); }
    bool hasGamepad() override { return true; }

    void gamepad(const ib_gamepad_t &g) override {
        if (!_pad) return;
        for (uint16_t bit = 1; bit; bit <<= 1) {
            if (g.buttons & bit) _pad->press(bit);
            else _pad->release(bit);
        }
        // The laptop sends +y = down (screen style). Xbox reports use the same convention.
        _pad->setLeftThumb(g.lx, g.ly);
        _pad->setRightThumb(g.rx, g.ry);
        _pad->setTriggers(g.lt, g.rt);
        _pad->pressDPadDirection(g.hat);
        if (g.share) _pad->pressShare();
        else _pad->releaseShare();
        if (connected()) _pad->sendGamepadReport();
    }

    void releaseAll() override {
        ib_gamepad_t zero = {};
        gamepad(zero);
    }

private:
    XboxGamepadDevice *_pad = nullptr;
    BleCompositeHID *_hid = nullptr;
};

class KbmBleOutput : public Output {
public:
    void begin() override {
        KeyboardConfiguration kc;
        kc.setAutoReport(false);
        MouseConfiguration mc;
        mc.setAutoReport(false);
        _kb = new KeyboardDevice(kc);
        _ms = new MouseDevice(mc);
        _hid = new BleCompositeHID(IB_KBM_NAME, "NOVAX STUDIO", 100);
        _hid->addDevice(_kb);
        _hid->addDevice(_ms);
        _hid->begin();
    }
    bool connected() override { return _hid && _hid->isConnected(); }
    bool hasKbm() override { return true; }

    void keyboard(const ib_keyboard_t &k) override {
        if (!_kb) return;
        // modifiers
        uint8_t up = _last.modifiers & ~k.modifiers, down = k.modifiers & ~_last.modifiers;
        if (up) _kb->modifierKeyRelease(up);
        if (down) _kb->modifierKeyPress(down);
        // keys: release what disappeared, press what is new
        for (int i = 0; i < 6; i++) {
            uint8_t code = _last.keys[i];
            if (code && !contains(k, code)) _kb->keyRelease(code);
        }
        for (int i = 0; i < 6; i++) {
            uint8_t code = k.keys[i];
            if (code && !contains(_last, code)) _kb->keyPress(code);
        }
        _last = k;
        if (connected()) _kb->sendKeyReport();
    }

    void mouse(uint8_t buttons, int8_t dx, int8_t dy, int8_t wheel) override {
        if (!_ms) return;
        for (uint8_t b = 0; b < 3; b++) {
            bool want = buttons & (1 << b), had = _buttons & (1 << b);
            if (want && !had) _ms->mousePress(b + 1);
            if (!want && had) _ms->mouseRelease(b + 1);
        }
        _buttons = buttons;
        _ms->mouseMove(dx, dy, 0, wheel);
        if (connected()) _ms->sendMouseReport();
    }

    void releaseAll() override {
        ib_keyboard_t none = {};
        keyboard(none);
        mouse(0, 0, 0, 0);
    }

private:
    static bool contains(const ib_keyboard_t &k, uint8_t code) {
        for (int i = 0; i < 6; i++)
            if (k.keys[i] == code) return true;
        return false;
    }
    KeyboardDevice *_kb = nullptr;
    MouseDevice *_ms = nullptr;
    BleCompositeHID *_hid = nullptr;
    ib_keyboard_t _last = {};
    uint8_t _buttons = 0;
};

#if IB_HAS_USB_HID
class KbmUsbOutput : public Output {
public:
    void begin() override {
        USB.productName(IB_KBM_NAME);
        USB.manufacturerName("NOVAX STUDIO");
        _kb.begin();
        _ms.begin();
        USB.begin();
    }
    bool connected() override { return (bool)USB; }
    bool hasKbm() override { return true; }

    void keyboard(const ib_keyboard_t &k) override {
        KeyReport r = {};
        r.modifiers = k.modifiers;
        memcpy(r.keys, k.keys, 6);
        _kb.sendReport(&r);
    }

    void mouse(uint8_t buttons, int8_t dx, int8_t dy, int8_t wheel) override {
        // USBHIDMouse keeps its own button state; sync it bit by bit.
        static const uint8_t bits[3] = {MOUSE_LEFT, MOUSE_RIGHT, MOUSE_MIDDLE};
        for (uint8_t b = 0; b < 3; b++) {
            bool want = buttons & (1 << b), had = _buttons & (1 << b);
            if (want && !had) _ms.press(bits[b]);
            if (!want && had) _ms.release(bits[b]);
        }
        _buttons = buttons;
        if (dx || dy || wheel) _ms.move(dx, dy, wheel);
    }

    void releaseAll() override {
        ib_keyboard_t none = {};
        keyboard(none);
        mouse(0, 0, 0, 0);
    }

private:
    USBHIDKeyboard _kb;
    USBHIDMouse _ms;
    uint8_t _buttons = 0;
};
#endif

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
static Preferences prefs;
static Output *out = nullptr;
static uint8_t mode = IB_MODE_XBOX_BLE;
static ib_parser_t parser;
static ib_tap_engine_t tap;

static uint32_t lastFrameMs = 0, lastMouseMs = 0, lastStatusMs = 0;
static bool inputsActive = false;
static int32_t accX = 0, accY = 0, accWheel = 0;
static uint8_t mouseButtons = 0, sentMouseButtons = 0;
static uint32_t bootPressedAt = 0;

static void tapEmit(void *, uint8_t buttons, int8_t dx, int8_t dy) {
    if (out && out->hasKbm()) out->mouse(buttons, dx, dy, 0);
}

static void releaseAll() {
    ib_tap_cancel(&tap, tapEmit, nullptr);
    accX = accY = accWheel = 0;
    mouseButtons = sentMouseButtons = 0;
    if (out) out->releaseAll();
    inputsActive = false;
}

static void saveModeAndRestart(uint8_t newMode) {
    if (newMode >= IB_MODE_COUNT) return;
#if !IB_HAS_USB_HID
    if (newMode == IB_MODE_KBM_USB) {
        Serial.println("@IB ERR usb_mode_needs_esp32s3");
        return;
    }
#endif
    releaseAll();
    prefs.putUChar("mode", newMode);
    Serial.printf("@IB REBOOT mode=%s\n", modeName(newMode));
    Serial.flush();
    delay(100);
    ESP.restart();
}

static void printStatus() {
    Serial.printf("@IB STATUS fw=%s board=%s mode=%s connected=%d frames=%lu crc_errors=%lu tap_busy=%d\n",
                  IB_FW_VERSION, IB_BOARD, modeName(mode), out && out->connected() ? 1 : 0,
                  (unsigned long)parser.frames_ok, (unsigned long)parser.crc_errors, ib_tap_busy(&tap));
}

static void handleFrame(const ib_frame_t &f) {
    lastFrameMs = millis();
    switch (f.type) {
    case IB_MSG_GAMEPAD: {
        ib_gamepad_t g;
        if (ib_decode_gamepad(&f, &g) && out && out->hasGamepad()) {
            out->gamepad(g);
            inputsActive = true;
        }
        break;
    }
    case IB_MSG_KEYBOARD: {
        ib_keyboard_t k;
        if (ib_decode_keyboard(&f, &k) && out && out->hasKbm()) {
            out->keyboard(k);
            inputsActive = true;
        }
        break;
    }
    case IB_MSG_MOUSE: {
        ib_mouse_t m;
        if (ib_decode_mouse(&f, &m) && out && out->hasKbm() && !ib_tap_busy(&tap)) {
            accX += m.dx;
            accY += m.dy;
            accWheel += m.wheel;
            mouseButtons = m.buttons;
            inputsActive = true;
        }
        break;
    }
    case IB_MSG_TAP: {
        ib_tap_t t;
        if (ib_decode_tap(&f, &t) && out && out->hasKbm()) {
            accX = accY = accWheel = 0; // a tap owns the pointer
            if (!ib_tap_push(&tap, &t)) Serial.println("@IB ERR tap_queue_full");
            inputsActive = true;
        }
        break;
    }
    case IB_MSG_TAP_CONFIG: {
        ib_tap_config_t c;
        if (ib_decode_tap_config(&f, &c)) ib_tap_set_config(&tap, &c);
        break;
    }
    case IB_MSG_MODE:
        if (f.len >= 1 && f.payload[0] != mode) saveModeAndRestart(f.payload[0]);
        else printStatus();
        break;
    case IB_MSG_PING:
        Serial.print("@IB PONG ");
        for (uint8_t i = 0; i < f.len; i++) Serial.printf("%02x", f.payload[i]);
        Serial.println();
        break;
    case IB_MSG_RELEASE_ALL:
        releaseAll();
        break;
    default:
        Serial.printf("@IB ERR unknown_type=%u\n", f.type);
    }
}

static void pumpMouse(uint32_t now) {
    if (!out || !out->hasKbm() || ib_tap_busy(&tap)) return;
    if (!accX && !accY && !accWheel && mouseButtons == sentMouseButtons) return;
    if (now - lastMouseMs < MOUSE_PACE_MS) return;
    lastMouseMs = now;
    int8_t dx = ib_take_step(&accX, 127);
    int8_t dy = ib_take_step(&accY, 127);
    int8_t wh = ib_take_step(&accWheel, 127);
    out->mouse(mouseButtons, dx, dy, wh);
    sentMouseButtons = mouseButtons;
}

static void pollBootButton(uint32_t now) {
    bool down = digitalRead(IB_BOOT_PIN) == LOW;
    if (!down) { bootPressedAt = 0; return; }
    if (!bootPressedAt) bootPressedAt = now ? now : 1;
    if (now - bootPressedAt >= BOOT_HOLD_MS) {
        uint8_t next = (mode + 1) % IB_MODE_COUNT;
#if !IB_HAS_USB_HID
        if (next == IB_MODE_KBM_USB) next = IB_MODE_XBOX_BLE;
#endif
        saveModeAndRestart(next);
    }
}

void setup() {
    Serial.begin(IB_SERIAL_BAUD);
    pinMode(IB_BOOT_PIN, INPUT_PULLUP);
    ib_parser_init(&parser);
    ib_tap_init(&tap);

    prefs.begin("ibridge", false);
    mode = prefs.getUChar("mode", IB_MODE_XBOX_BLE);
    if (mode >= IB_MODE_COUNT) mode = IB_MODE_XBOX_BLE;
#if !IB_HAS_USB_HID
    if (mode == IB_MODE_KBM_USB) mode = IB_MODE_KBM_BLE;
#endif

    switch (mode) {
#if IB_HAS_USB_HID
    case IB_MODE_KBM_USB: out = new KbmUsbOutput(); break;
#endif
    case IB_MODE_KBM_BLE: out = new KbmBleOutput(); break;
    default: out = new XboxBleOutput(); break;
    }
    out->begin();
    Serial.printf("@IB HELLO fw=%s board=%s mode=%s usb_hid=%d\n", IB_FW_VERSION, IB_BOARD, modeName(mode),
                  IB_HAS_USB_HID);
}

void loop() {
    while (Serial.available()) {
        int r = ib_parser_feed(&parser, (uint8_t)Serial.read());
        if (r == IB_FEED_FRAME) handleFrame(parser.frame);
    }
    uint32_t now = millis();

    if (inputsActive && now - lastFrameMs > FAILSAFE_MS) {
        releaseAll();
        Serial.println("@IB FAILSAFE released_all");
    }

    pumpMouse(now);
    ib_tap_poll(&tap, now, tapEmit, nullptr);
    pollBootButton(now);

    if (now - lastStatusMs >= STATUS_EVERY_MS) {
        lastStatusMs = now;
        printStatus();
    }
    delay(1);
}
