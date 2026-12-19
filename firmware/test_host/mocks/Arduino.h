// Minimal stand-in for the Arduino API, only for a host compile check of main.cpp.
#pragma once
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cstdarg>
#define LOW 0
#define HIGH 1
#define INPUT_PULLUP 2
struct MockSerial {
    void begin(unsigned long) {}
    int available() { return 0; }
    int read() { return -1; }
    void print(const char *) {}
    void println(const char * = "") {}
    void flush() {}
    int printf(const char *fmt, ...) { va_list a; va_start(a, fmt); char b[256]; int n = vsnprintf(b, sizeof b, fmt, a); va_end(a); return n; }
};
extern MockSerial Serial;
inline uint32_t millis() { return 0; }
inline void delay(uint32_t) {}
inline void pinMode(int, int) {}
inline int digitalRead(int) { return HIGH; }
struct MockESP { void restart() {} };
extern MockESP ESP;
