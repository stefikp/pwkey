// Spustí firmware pwkey.ino na Macu so stubmi. Vstup: príkazy po riadkoch na stdin.
// Špeciálne riadky:  !BUTTON = stlačenie tlačidla, !NOHOST = cieľové PC odpojené,
//   !CAPS = Caps Lock zapnutý, !NUMOFF/!NUMON, !NOLEDS = hostiteľ neposiela LED,
//   !STUCK = hostiteľ ignoruje Caps/Num Lock.
// Výstup:  "S <riadok zo Serialu>"  a  "R <mods> <k0..k5>" pre každý HID report.
#define PWKEY_HOST_TEST
#include "Keyboard.h"

static int g_pressReads = 0;
#define digitalRead(pin) (g_pressReads > 0 ? (g_pressReads--, LOW) : HIGH)
#include "../firmware/pwkey/pwkey.ino"
#undef digitalRead

#include <iostream>

int main() {
  setup();
  std::string line;
  while (std::getline(std::cin, line)) {
    if (line == "!BUTTON") { g_pressReads = 20; }
    else if (line == "!NOHOST") { USBDevice.connected = false; }
    else if (line == "!CAPS")   { g_leds |= LED_CAPS_LOCK; }
    else if (line == "!NUMON")  { g_leds |= LED_NUM_LOCK; }
    else if (line == "!NUMOFF") { g_leds &= ~LED_NUM_LOCK; }
    else if (line == "!NOLEDS") { g_ledsKnown = false; }
    else if (line == "!STUCK")  { g_locksStuck = true; }
    else { Serial.in += line + "\n"; }
    for (int i = 0; i < 1000 && (Serial.available() || g_pressReads); i++) loop();
    for (int i = 0; i < 5; i++) loop();
  }
  size_t pos = 0, nl;
  while ((nl = Serial.out.find('\n', pos)) != std::string::npos) {
    std::cout << "S " << Serial.out.substr(pos, nl - pos) << "\n";
    pos = nl + 1;
  }
  for (const auto &r : g_reports) {
    std::cout << "R " << (int)r.mods;
    for (auto k : r.keys) std::cout << " " << (int)k;
    std::cout << "\n";
  }
  std::cout << "L " << (int)g_leds << "\n";
  // Heslo nesmie zostať v RAM.
  for (size_t i = 0; i < sizeof(pw); i++) if (pw[i]) { std::cout << "LEAK\n"; break; }
  for (size_t i = 0; i < sizeof(lineBuf); i++) if (lineBuf[i]) { std::cout << "LEAK\n"; break; }
  return 0;
}
