#pragma once
#include "BleCompositeHID.h"
class MouseConfiguration : public BaseCompositeDeviceConfiguration {};
class MouseDevice : public BaseCompositeDevice {
public:
    MouseDevice(const MouseConfiguration &) {}
    void mousePress(uint8_t) {}
    void mouseRelease(uint8_t) {}
    void mouseMove(signed char, signed char, signed char = 0, signed char = 0) {}
    void sendMouseReport(bool = false) {}
};
