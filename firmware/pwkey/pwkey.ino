/*
 * pwkey – Arduino Due ako "USB klávesnica na heslá"
 *
 *   Mac  --USB-->  Programming port (Serial, 115200 baud)
 *   Cieľové PC  <--USB--  Native port (HID klávesnica)
 *
 * Heslo príde zo serialu v HEX, firmware ho napíše na cieľovom PC podľa
 * zvoleného rozloženia klávesnice (US / SK / CZ / ALT = Alt+Numpad kódy)
 * a hneď ho zmaže z RAM. Nič sa neukladá do flash.
 *
 * Protokol (jeden príkaz na riadok, odpoveď jeden riadok):
 *   PING                                  -> PONG pwkey <verzia>
 *   TYPE <US|SK|CZ|MACSK|ALT> <0|1> <ms> <hex>  -> OK <počet znakov> [CAPSOFF] [NUMON] [NOLEDS]
 *                                            (hex môže obsahovať Tab 09: meno <Tab> heslo)
 *   ARM  <US|SK|CZ|MACSK|ALT> <0|1> <ms> <hex>  -> ARMED, potom OK n / TIMEOUT / CANCELLED
 *                                            (napíše sa po stlačení tlačidla na pine 2)
 *   TEST <US|SK|CZ|MACSK|ALT> <ms>              -> napíše všetky ASCII znaky 0x20–0x7E
 *   CANCEL                                -> zruší ARM
 *   Chyba: ERR <dôvod>
 *
 * Doska v Arduino IDE: "Arduino Due (Programming Port)".
 * Žiadna externá knižnica – USB klávesnica je v pwk_keyboard.h (číta LED Caps/Num Lock).
 * Pred písaním vypne Caps Lock (a pri ALT zapne NumLock); ak sa nedá, heslo nenapíše.
 */
#ifdef PWKEY_HOST_TEST
#include <Keyboard.h>        // stub pre testy na Macu
#else
#include "pwk_keyboard.h"    // vlastná HID klávesnica s čítaním LED (Caps/Num Lock)
#endif
#include "layouts.h"

#define FW_VERSION "1.2"

// Ak by tvoja verzia SAM jadra nemala USBDevice.configured(), odkomentuj:
// #define PWKEY_NO_CONFIGURED_CHECK

static const uint32_t BAUD            = 115200;  // NIKDY nie 1200 – to Due vymaže!
static const int      PWK_LED         = 13;
static const int      PWK_BUTTON      = 2;      // voliteľné tlačidlo proti GND
static const size_t   MAX_PW          = 200;    // meno + Tab + heslo
static const uint32_t HOST_SETTLE_MS  = 2500;   // čas pre OS po pripojení klávesnice
static const uint32_t HOST_TIMEOUT_MS = 8000;
static const uint32_t ARM_TIMEOUT_MS  = 60000;
static const uint16_t MIN_DELAY_MS    = 5;
static const uint16_t MAX_DELAY_MS    = 200;

enum LayoutId : uint8_t { L_US, L_SK, L_CZ, L_MACSK, L_ALT, L_INVALID };

static char     lineBuf[2 * MAX_PW + 48];
static size_t   lineLen = 0;
static bool     lineOverflow = false;

static char     pw[MAX_PW + 1];
static size_t   pwLen = 0;

static bool     armed = false;
static LayoutId armLayout;
static bool     armEnter;
static uint16_t armDelay;
static uint32_t armStart;

static uint16_t keyDelay = 20;
static uint32_t configuredSince = 0;

// ---------------------------------------------------------------- pomocné

static void secureWipe(void *p, size_t n) {
  volatile uint8_t *v = (volatile uint8_t *)p;
  while (n--) *v++ = 0;
}

static void wipeSecrets() {
  secureWipe(pw, sizeof(pw));
  secureWipe(lineBuf, sizeof(lineBuf));
  pwLen = 0;
  lineLen = 0;
  armed = false;
  digitalWrite(PWK_LED, LOW);
}

static void updateHostState() {
#ifdef PWKEY_NO_CONFIGURED_CHECK
  if (configuredSince == 0) configuredSince = 1;  // počítame od štartu
#else
  if (USBDevice.configured()) {
    if (configuredSince == 0) configuredSince = millis() | 1;
  } else {
    configuredSince = 0;
  }
#endif
}

static bool hostReady() {
  updateHostState();
  return configuredSince != 0 && (millis() - configuredSince) >= HOST_SETTLE_MS;
}

static bool waitForHost() {
  uint32_t start = millis();
  while (!hostReady()) {
    if (millis() - start > HOST_TIMEOUT_MS) return false;
    delay(10);
  }
  return true;
}

static LayoutId parseLayout(const char *s) {
  if (!s) return L_INVALID;
  if (!strcmp(s, "US")) return L_US;
  if (!strcmp(s, "SK")) return L_SK;
  if (!strcmp(s, "CZ")) return L_CZ;
  if (!strcmp(s, "MACSK")) return L_MACSK;
  if (!strcmp(s, "ALT")) return L_ALT;
  return L_INVALID;
}

static int hexNibble(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

// Dekóduje hex do pw[]. Povolené sú tlačiteľné ASCII znaky a Tab (meno <Tab> heslo).
static const char *decodePassword(const char *hex) {
  if (!hex) return "missing password";
  size_t n = strlen(hex);
  if (n == 0 || (n % 2)) return "bad hex length";
  if (n / 2 > MAX_PW) return "password too long";
  for (size_t i = 0; i < n / 2; i++) {
    int hi = hexNibble(hex[2 * i]), lo = hexNibble(hex[2 * i + 1]);
    if (hi < 0 || lo < 0) { secureWipe(pw, sizeof(pw)); return "bad hex"; }
    char c = (char)((hi << 4) | lo);
    if ((c < 0x20 || c > 0x7E) && c != '\t') { secureWipe(pw, sizeof(pw)); return "non-printable char"; }
    pw[i] = c;
  }
  pwLen = n / 2;
  pw[pwLen] = 0;
  return NULL;
}

static bool parseDelay(const char *s, uint16_t *out) {
  if (!s) return false;
  long v = strtol(s, NULL, 10);
  if (v < MIN_DELAY_MS || v > MAX_DELAY_MS) return false;
  *out = (uint16_t)v;
  return true;
}

// ---------------------------------------------------------------- písanie

static void tapUsage(uint8_t usage, uint8_t flags) {
  if (flags & KF_SHIFT) Keyboard.press(KEY_LEFT_SHIFT);
  if (flags & KF_ALTGR) Keyboard.press(KEY_RIGHT_ALT);  // AltGr na Windows
  if (flags & KF_OPT)   Keyboard.press(KEY_LEFT_ALT);   // Option na macOS
  if (flags & (KF_SHIFT | KF_ALTGR | KF_OPT)) delay(keyDelay);
  Keyboard.press(136 + usage);                          // 136+ = surový HID kód
  delay(keyDelay);
  Keyboard.release(136 + usage);                        // najprv pusti kláves…
  delay(keyDelay);
  if (flags & (KF_SHIFT | KF_ALTGR | KF_OPT)) {         // …až potom modifikátory
    Keyboard.releaseAll();
    delay(keyDelay);
  }
}

static void typeAltCode(char c) {
  // Alt + 0NNN na numerickej klávesnici – nezávisí od rozloženia (vyžaduje NumLock ON)
  static const uint8_t KP[10] = {0x62, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x5E, 0x5F, 0x60, 0x61};
  uint8_t code = (uint8_t)c;
  uint8_t digits[4] = {0, (uint8_t)(code / 100), (uint8_t)((code / 10) % 10), (uint8_t)(code % 10)};
  Keyboard.press(KEY_LEFT_ALT);
  delay(keyDelay);
  for (uint8_t i = 0; i < 4; i++) {
    Keyboard.press(136 + KP[digits[i]]);
    delay(keyDelay);
    Keyboard.release(136 + KP[digits[i]]);
    delay(keyDelay);
  }
  Keyboard.release(KEY_LEFT_ALT);
  delay(keyDelay);
}

static void typeChar(char c, LayoutId layout) {
  if (c == '\t') { tapUsage(0x2B, 0); return; }  // Tab – rovnaký vo všetkých rozloženiach
  if (layout == L_ALT) { typeAltCode(c); return; }
  const uint8_t (*table)[2] = (layout == L_SK) ? LAYOUT_SK
                            : (layout == L_MACSK) ? LAYOUT_MACSK
                            : (layout == L_CZ) ? LAYOUT_CZ
                            : LAYOUT_US;
  const uint8_t *e = table[(uint8_t)c - 0x20];
  tapUsage(e[0], e[1]);
  if (e[1] & KF_DEAD) tapUsage(0x2C, 0);  // mŕtva klávesa + medzera = samotný znak
}

static void typeBuffer(const char *s, size_t n, LayoutId layout, bool enter) {
  digitalWrite(PWK_LED, HIGH);
  Keyboard.releaseAll();
  delay(keyDelay);
  for (size_t i = 0; i < n; i++) typeChar(s[i], layout);
  if (enter) tapUsage(0x28, 0);
  Keyboard.releaseAll();
  digitalWrite(PWK_LED, LOW);
}

// ---------------------------------------------------------------- Caps/Num Lock

static const uint8_t USAGE_CAPS_LOCK = 0x39;
static const uint8_t USAGE_NUM_LOCK  = 0x53;

// Dostane LED (mask) do stavu wantOn stlačením klávesy usage a počká na potvrdenie
// od hostiteľa. Vráti 0 = netreba / stav neznámy, 1 = prepnuté, -1 = nepodarilo sa.
static int8_t ensureLock(uint8_t mask, bool wantOn, uint8_t usage) {
  if (!Keyboard.ledsKnown()) return 0;
  if (((Keyboard.leds() & mask) != 0) == wantOn) return 0;
  static const uint16_t HOLD_MS[2] = {150, 400};  // macOS môže mať oneskorenie Caps Lock
  for (uint8_t attempt = 0; attempt < 2; attempt++) {
    Keyboard.press(136 + usage);
    delay(HOLD_MS[attempt]);
    Keyboard.release(136 + usage);
    uint32_t start = millis();
    while (millis() - start < 800) {
      if (((Keyboard.leds() & mask) != 0) == wantOn) { delay(50); return 1; }
      delay(5);
    }
  }
  return -1;
}

// Pripraví hostiteľa, napíše text a odpovie na serial. Tajný text potom zmaže.
static void deliver(const char *s, size_t n, LayoutId layout, bool enter, bool secret) {
  if (!waitForHost()) {
    if (secret) wipeSecrets();
    Serial.println("ERR target PC not connected (native USB port)");
    return;
  }
  Keyboard.releaseAll();
  int8_t caps = ensureLock(LED_CAPS_LOCK, false, USAGE_CAPS_LOCK);
  int8_t num = (layout == L_ALT) ? ensureLock(LED_NUM_LOCK, true, USAGE_NUM_LOCK) : 0;
  if (caps < 0 || num < 0) {
    if (secret) wipeSecrets();
    Serial.println(caps < 0 ? "ERR caps lock is on and could not be turned off"
                            : "ERR num lock is off and could not be turned on");
    return;
  }
  typeBuffer(s, n, layout, enter);
  if (secret) wipeSecrets();
  Serial.print("OK ");
  Serial.print(n);
  if (caps > 0) Serial.print(" CAPSOFF");
  if (num > 0) Serial.print(" NUMON");
  if (!Keyboard.ledsKnown()) Serial.print(" NOLEDS");
  Serial.println("");
}

// ---------------------------------------------------------------- príkazy

static void cmdTypeOrArm(bool arm) {
  LayoutId layout = parseLayout(strtok(NULL, " "));
  const char *enterTok = strtok(NULL, " ");
  const char *delayTok = strtok(NULL, " ");
  const char *hex = strtok(NULL, " ");
  uint16_t d;
  if (layout == L_INVALID) { Serial.println("ERR bad layout"); return; }
  if (!enterTok || (strcmp(enterTok, "0") && strcmp(enterTok, "1"))) { Serial.println("ERR bad enter flag"); return; }
  if (!parseDelay(delayTok, &d)) { Serial.println("ERR bad delay"); return; }
  const char *err = decodePassword(hex);
  if (err) { Serial.print("ERR "); Serial.println(err); return; }
  bool enter = enterTok[0] == '1';

  if (arm) {
    armed = true; armLayout = layout; armEnter = enter; armDelay = d; armStart = millis();
    Serial.println("ARMED");
    return;
  }
  keyDelay = d;
  deliver(pw, pwLen, layout, enter, true);
}

static void cmdTest() {
  LayoutId layout = parseLayout(strtok(NULL, " "));
  uint16_t d;
  if (layout == L_INVALID) { Serial.println("ERR bad layout"); return; }
  if (!parseDelay(strtok(NULL, " "), &d)) { Serial.println("ERR bad delay"); return; }
  keyDelay = d;
  char all[95];
  for (int i = 0; i < 95; i++) all[i] = (char)(0x20 + i);
  deliver(all, sizeof(all), layout, false, false);
}

static void handleLine() {
  lineBuf[lineLen] = 0;
  char *cmd = strtok(lineBuf, " ");
  if (!cmd) { /* prázdny riadok */ }
  else if (!strcmp(cmd, "PING"))   { Serial.println("PONG pwkey " FW_VERSION); }
  else if (!strcmp(cmd, "TYPE"))   { cmdTypeOrArm(false); }
  else if (!strcmp(cmd, "ARM"))    { cmdTypeOrArm(true); }
  else if (!strcmp(cmd, "TEST"))   { cmdTest(); }
  else if (!strcmp(cmd, "CANCEL")) {
    bool was = armed; wipeSecrets();
    Serial.println(was ? "CANCELLED" : "OK 0");
  }
  else { Serial.println("ERR unknown command"); }
  secureWipe(lineBuf, sizeof(lineBuf));
  lineLen = 0;
}

static void pollSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      if (lineOverflow) { Serial.println("ERR line too long"); secureWipe(lineBuf, sizeof(lineBuf)); lineLen = 0; }
      else handleLine();
      lineOverflow = false;
    } else if (lineLen < sizeof(lineBuf) - 1) {
      lineBuf[lineLen++] = c;
    } else {
      lineOverflow = true;
    }
  }
}

static void pollArmed() {
  if (!armed) return;
  uint32_t now = millis();
  digitalWrite(PWK_LED, ((now - armStart) / 150) % 2);  // rýchle blikanie = čaká na tlačidlo
  if (now - armStart > ARM_TIMEOUT_MS) { wipeSecrets(); Serial.println("TIMEOUT"); return; }
  if (digitalRead(PWK_BUTTON) == LOW) {
    delay(30);
    if (digitalRead(PWK_BUTTON) != LOW) return;
    while (digitalRead(PWK_BUTTON) == LOW) delay(5);    // čakaj na pustenie
    keyDelay = armDelay;
    deliver(pw, pwLen, armLayout, armEnter, true);
  }
}

// ---------------------------------------------------------------- setup/loop

void setup() {
  pinMode(PWK_LED, OUTPUT);
  pinMode(PWK_BUTTON, INPUT_PULLUP);
  digitalWrite(PWK_LED, LOW);
  Serial.begin(BAUD);
  Keyboard.begin();
  Serial.println("READY pwkey " FW_VERSION);
}

void loop() {
  updateHostState();
  pollSerial();
  pollArmed();
}
