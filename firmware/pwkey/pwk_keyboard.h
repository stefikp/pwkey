// pwk_keyboard.h – USB HID klávesnica pre Arduino Due s čítaním LED (Caps/Num Lock).
//
// Nahrádza knižnicu Keyboard: rovnaké press()/release()/releaseAll() pre kódy >= 128
// (modifikátory KEY_* a 136 + HID usage), navyše leds()/ledsKnown(). Hostiteľ (macOS,
// Windows) posiela stav LED cez HID SET_REPORT (Output report) a ten tu zachytíme.
#pragma once
#include <Arduino.h>
#include <HID.h>  // len konštanty a štruktúry deskriptorov; objekt HID() sa nevytvára

#define KEY_LEFT_SHIFT 0x81
#define KEY_LEFT_ALT   0x82
#define KEY_RIGHT_ALT  0x86

#define LED_NUM_LOCK   0x01
#define LED_CAPS_LOCK  0x02

static const uint8_t PWK_REPORT_DESC[] = {
  0x05, 0x01,        // USAGE_PAGE (Generic Desktop)
  0x09, 0x06,        // USAGE (Keyboard)
  0xA1, 0x01,        // COLLECTION (Application)
  0x05, 0x07,        //   USAGE_PAGE (Keyboard)
  0x19, 0xE0,        //   USAGE_MINIMUM (Left Control)
  0x29, 0xE7,        //   USAGE_MAXIMUM (Right GUI)
  0x15, 0x00,        //   LOGICAL_MINIMUM (0)
  0x25, 0x01,        //   LOGICAL_MAXIMUM (1)
  0x75, 0x01,        //   REPORT_SIZE (1)
  0x95, 0x08,        //   REPORT_COUNT (8)
  0x81, 0x02,        //   INPUT (Data,Var,Abs)        – modifikátory
  0x95, 0x01,        //   REPORT_COUNT (1)
  0x75, 0x08,        //   REPORT_SIZE (8)
  0x81, 0x03,        //   INPUT (Cnst,Var,Abs)        – rezervovaný bajt
  0x95, 0x05,        //   REPORT_COUNT (5)
  0x75, 0x01,        //   REPORT_SIZE (1)
  0x05, 0x08,        //   USAGE_PAGE (LEDs)
  0x19, 0x01,        //   USAGE_MINIMUM (Num Lock)
  0x29, 0x05,        //   USAGE_MAXIMUM (Kana)
  0x91, 0x02,        //   OUTPUT (Data,Var,Abs)       – LED od hostiteľa
  0x95, 0x01,        //   REPORT_COUNT (1)
  0x75, 0x03,        //   REPORT_SIZE (3)
  0x91, 0x03,        //   OUTPUT (Cnst,Var,Abs)       – výplň
  0x95, 0x06,        //   REPORT_COUNT (6)
  0x75, 0x08,        //   REPORT_SIZE (8)
  0x15, 0x00,        //   LOGICAL_MINIMUM (0)
  0x25, 0x73,        //   LOGICAL_MAXIMUM (115)
  0x05, 0x07,        //   USAGE_PAGE (Keyboard)
  0x19, 0x00,        //   USAGE_MINIMUM (0)
  0x29, 0x73,        //   USAGE_MAXIMUM (115)
  0x81, 0x00,        //   INPUT (Data,Ary,Abs)        – až 6 kláves
  0xC0               // END_COLLECTION
};

class PwkKeyboard : public PluggableUSBModule {
public:
  PwkKeyboard() : PluggableUSBModule(1, 1, epType) {
    epType[0] = EP_TYPE_INTERRUPT_IN;
    PluggableUSB().plug(this);
  }

  void begin() {}
  uint8_t leds() const { return _leds; }
  bool ledsKnown() const { return _ledsKnown; }

  size_t press(uint8_t k) {
    if (k >= 136) k -= 136;
    else if (k >= 128) { _report[0] |= (1 << (k - 128)); k = 0; }
    else return 0;  // ASCII nepoužívame – rozloženie rieši layouts.h
    if (k) {
      bool present = false;
      for (uint8_t i = 2; i < 8; i++) present |= (_report[i] == k);
      if (!present) {
        uint8_t i = 2;
        for (; i < 8; i++) if (!_report[i]) { _report[i] = k; break; }
        if (i == 8) return 0;
      }
    }
    send();
    return 1;
  }

  size_t release(uint8_t k) {
    if (k >= 136) k -= 136;
    else if (k >= 128) { _report[0] &= ~(1 << (k - 128)); k = 0; }
    else return 0;
    if (k) for (uint8_t i = 2; i < 8; i++) if (_report[i] == k) _report[i] = 0;
    send();
    return 1;
  }

  void releaseAll() {
    memset(_report, 0, sizeof(_report));
    send();
  }

protected:
  int getInterface(uint8_t* interfaceCount) {
    *interfaceCount += 1;
    HIDDescriptor d = {
      D_INTERFACE(pluggedInterface, 1, USB_DEVICE_CLASS_HUMAN_INTERFACE, HID_SUBCLASS_NONE, HID_PROTOCOL_NONE),
      D_HIDREPORT(sizeof(PWK_REPORT_DESC)),
      D_ENDPOINT(USB_ENDPOINT_IN(pluggedEndpoint), USB_ENDPOINT_TYPE_INTERRUPT, 0x40, 0x01)
    };
    return USBD_SendControl(0, &d, sizeof(d));
  }

  int getDescriptor(USBSetup& setup) {
    if (setup.bmRequestType != REQUEST_DEVICETOHOST_STANDARD_INTERFACE) return 0;
    if (setup.wValueH != HID_REPORT_DESCRIPTOR_TYPE) return 0;
    if (setup.wIndex != pluggedInterface) return 0;
    return USBD_SendControl(0, PWK_REPORT_DESC, sizeof(PWK_REPORT_DESC));
  }

  bool setup(USBSetup& setup) {
    if (pluggedInterface != setup.wIndex) return false;
    uint8_t request = setup.bRequest;
    uint8_t requestType = setup.bmRequestType;

    if (requestType == REQUEST_DEVICETOHOST_CLASS_INTERFACE) {
      // rovnako ako pôvodná knižnica HID
      if (request == HID_GET_REPORT || request == HID_GET_PROTOCOL) return true;
    }
    if (requestType == REQUEST_HOSTTODEVICE_CLASS_INTERFACE) {
      if (request == HID_SET_PROTOCOL) { _protocol = setup.wValueL; return true; }
      if (request == HID_SET_IDLE)     { _idle = setup.wValueL; return true; }
      if (request == HID_SET_REPORT) {
        // wValueH = typ reportu (2 = Output), dáta: 1 bajt LED (bez report ID)
        uint8_t buf[8] = {0};
        uint32_t n = setup.wLength;
        if (n == 0) return true;
        if (n > sizeof(buf)) n = sizeof(buf);
        USBD_RecvControl(buf, n);
        if (setup.wValueH == 2) {
          _leds = buf[0];
          _ledsKnown = true;
        }
        return true;
      }
    }
    return false;
  }

  uint8_t getShortName(char* name) {
    memcpy(name, "PWKEY", 5);
    return 5;
  }

private:
  void send() { USBD_Send(pluggedEndpoint, _report, sizeof(_report)); }

  uint32_t epType[1];
  uint8_t _report[8] = {0};  // [0]=modifikátory, [1]=rezervované, [2..7]=klávesy
  volatile uint8_t _leds = 0;
  volatile bool _ledsKnown = false;
  uint8_t _protocol = 1;
  uint8_t _idle = 1;
};

static PwkKeyboard Keyboard;
