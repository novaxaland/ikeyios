// Signatures copied from Mystfit/ESP32-BLE-CompositeHID (pinned commit) for a host compile check only.
#pragma once
#include <cstdint>
class BLEHostConfiguration {};
class BaseCompositeDeviceConfiguration { public: void setAutoReport(bool) {} };
class BaseCompositeDevice { public: virtual ~BaseCompositeDevice() {} };
class BleCompositeHID {
public:
    BleCompositeHID(const char *, const char *, uint8_t) {}
    void begin() {}
    void begin(const BLEHostConfiguration &) {}
    void addDevice(BaseCompositeDevice *) {}
    bool isConnected() { return false; }
};
