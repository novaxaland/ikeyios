#include "Arduino.h"
#include "USB.h"
MockSerial Serial; MockESP ESP; MockUSB USB;
void setup(); void loop();
int main() { setup(); for (int i = 0; i < 3; i++) loop(); return 0; }
