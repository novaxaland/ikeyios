#pragma once
#include "BleCompositeHID.h"
class XboxGamepadDeviceConfiguration : public BaseCompositeDeviceConfiguration {};
class XboxSeriesXControllerDeviceConfiguration : public XboxGamepadDeviceConfiguration {
public: BLEHostConfiguration getIdealHostConfiguration() const { return {}; } };
class XboxGamepadDevice : public BaseCompositeDevice {
public:
    XboxGamepadDevice(XboxGamepadDeviceConfiguration *) {}
    void press(uint16_t) {}
    void release(uint16_t) {}
    void setLeftThumb(int16_t, int16_t) {}
    void setRightThumb(int16_t, int16_t) {}
    void setTriggers(uint16_t, uint16_t) {}
    void pressDPadDirection(uint8_t) {}
    void pressShare() {}
    void releaseShare() {}
    void sendGamepadReport(bool = false) {}
};
