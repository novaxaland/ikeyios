#pragma once
struct MockUSB { bool productName(const char *) { return true; } bool manufacturerName(const char *) { return true; } bool begin() { return true; } operator bool() const { return true; } };
extern MockUSB USB;
