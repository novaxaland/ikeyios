#pragma once
#include <cstdint>
typedef struct { uint8_t modifiers; uint8_t reserved; uint8_t keys[6]; } KeyReport;
class USBHIDKeyboard { public: void begin() {} void sendReport(KeyReport *) {} };
