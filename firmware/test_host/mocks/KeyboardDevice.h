#pragma once
#include "BleCompositeHID.h"
class KeyboardConfiguration : public BaseCompositeDeviceConfiguration {};
class KeyboardDevice : public BaseCompositeDevice {
public:
    KeyboardDevice(const KeyboardConfiguration &) {}
    void keyPress(uint8_t) {}
    void keyRelease(uint8_t) {}
    void modifierKeyPress(uint8_t) {}
    void modifierKeyRelease(uint8_t) {}
    void sendKeyReport(bool = false) {}
};
