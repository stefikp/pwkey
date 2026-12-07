// Náhrada Arduino API + Keyboard knižnice pre test firmvéru na Macu (host build).
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#define OUTPUT 1
#define INPUT_PULLUP 2
#define LOW 0
#define HIGH 1

#define KEY_LEFT_SHIFT 0x81
#define KEY_LEFT_ALT   0x82
#define KEY_RIGHT_ALT  0x86
#define LED_NUM_LOCK   0x01
#define LED_CAPS_LOCK  0x02

inline uint32_t g_clock = 0;
inline uint32_t millis() { return g_clock++; }
inline void delay(uint32_t ms) { g_clock += ms; }
inline void pinMode(int, int) {}
inline void digitalWrite(int, int) {}
inline int g_button = HIGH;
inline int digitalRead(int) { return g_button; }

struct SerialStub {
  std::string in, out;
  void begin(uint32_t) {}
  int available() { return (int)in.size(); }
  int read() { int c = (uint8_t)in[0]; in.erase(0, 1); return c; }
  void print(const char *s) { out += s; }
  void println(const char *s) { out += s; out += "\n"; }
  void println(size_t n) { out += std::to_string(n) + "\n"; }
  void print(size_t n) { out += std::to_string(n); }
};
inline SerialStub Serial;

struct USBDeviceStub { bool connected = true; bool configured() { return connected; } };
inline USBDeviceStub USBDevice;

struct Report { uint8_t mods; uint8_t keys[6]; };
inline std::vector<Report> g_reports;

// Správanie zhodné s Keyboard.cpp (Arduino Keyboard 1.0.6) pre k >= 128.
// Simulácia hostiteľa: stav LED, ktorý by poslal macOS/Windows cez SET_REPORT.
inline uint8_t g_leds = 0;
inline bool g_ledsKnown = true;
inline bool g_locksStuck = false;   // hostiteľ ignoruje Caps/Num Lock

struct KeyboardStub {
  Report r{};
  void begin() {}
  uint8_t leds() const { return g_leds; }
  bool ledsKnown() const { return g_ledsKnown; }
  void send() { g_reports.push_back(r); }
  size_t press(uint8_t k) {
    if (k >= 136) k -= 136;
    else if (k >= 128) { r.mods |= (1 << (k - 128)); k = 0; }
    else { std::fprintf(stderr, "ASCII press nepoužívame\n"); std::abort(); }
    if (k == 0x39 && !g_locksStuck) g_leds ^= LED_CAPS_LOCK;
    if (k == 0x53 && !g_locksStuck) g_leds ^= LED_NUM_LOCK;
    if (k) {
      bool present = false;
      for (auto key : r.keys) present |= (key == k);
      if (!present) {
        int i = 0;
        for (; i < 6; i++) if (!r.keys[i]) { r.keys[i] = k; break; }
        if (i == 6) return 0;
      }
    }
    send();
    return 1;
  }
  size_t release(uint8_t k) {
    if (k >= 136) k -= 136;
    else if (k >= 128) { r.mods &= ~(1 << (k - 128)); k = 0; }
    if (k) for (auto &key : r.keys) if (key == k) key = 0;
    send();
    return 1;
  }
  void releaseAll() { r = Report{}; send(); }
};
inline KeyboardStub Keyboard;
