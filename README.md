<div align="center">

# pwkey

**Type passwords from your Mac on another computer, through an Arduino Due acting as a USB keyboard.**

No more squinting at `I l 1 |` in a long random password. Paste it into a window
on your Mac, click Type, and the Arduino types it on the other computer, key by key.

[**⬇ Download the app**](https://github.com/stefikp/pwkey/releases/latest) · [🇸🇰 Slovenská verzia](README.sk.md)

<img src="docs/pwkey-app.png" alt="The pwkey app window" width="640">

</div>

---

## Why

You manage many computers. Each has its own random local admin password (for example
local admin passwords managed in **Microsoft Intune**) that rotates regularly and is full of
characters that are easy to misread: `I` `l` `1` `|` `O` `0`. Typing those by hand at a
login window is slow and error-prone.

pwkey turns an **Arduino Due** into a USB keyboard that your Mac controls. Whatever you send
from the Mac gets typed on the target computer, exactly, with the right keyboard layout.

## Features

- 🖥️ **Mac app**: fill in user and password, press Enter. Send both, or just the user, or just the password.
- ⌨️ **Configurable keys**: Tab, Enter or nothing between user and password, and at the end.
- 🧾 **Text and commands**: type long, multi-line text such as a Terminal command (up to 2000 characters).
- ⭐ **Remembers things**: recently used user names and saved commands, editable in Settings.
- 🔤 **Correct characters on the target**: layouts for macOS Slovak, Windows Slovak, Czech and US, plus an Alt+Numpad fallback for unknown layouts.
- 🔠 **Caps Lock handling**: the Arduino reads the target's Caps Lock LED and turns it off before typing.
- ⚡ **Instant repeat**: the app keeps the connection open, so the next password types immediately.
- 🔑 **Saved passwords with Touch ID** (optional): store a computer's user and password in the macOS Keychain and fill them in after Touch ID.
- 🔒 **Nothing stored on the device**: the password lives only in the Arduino's RAM and is wiped after typing.
- 🌍 **English or Slovak UI**: English by default, switch in Settings.
- 🔄 **Updates**: tells you when a new app or Arduino firmware version is on GitHub, updates the app and uploads the firmware to the Arduino in one click.
- 🧪 **Tested without hardware**: the firmware is compiled and simulated on the Mac.

## How it works

```
 ┌──────────────┐   USB        ┌──────────────────────────────┐        USB   ┌──────────────────┐
 │  Your Mac    │─────────────▶│ PROGRAMMING          NATIVE  │─────────────▶│  Target computer │
 │  pwkey.app   │ serial 115200│ port      Arduino Due   port │ USB keyboard │  (Mac or PC)     │
 └──────────────┘              └──────────────────────────────┘              └──────────────────┘
```

- **Programming port** (next to the power jack) → **your Mac**
- **Native port** (next to the reset button) → **the target computer**, where the password is needed

A USB keyboard sends *key positions*, not characters. pwkey translates every character into
the key presses that produce it on the **target's** keyboard layout, including Shift, Option
or AltGr where needed.

## What you need

| | |
|---|---|
| Hardware | Arduino Due, two micro-USB cables. Optional: a push button between pin 2 and GND |
| Mac | macOS 14 or newer, Xcode Command Line Tools (`xcode-select --install`) |
| Firmware | Arduino IDE with **Arduino SAM Boards (32-bits ARM Cortex-M3)** |

No extra Python packages or Arduino libraries are needed.

## Quick start

**Easiest: the ready-made app.** It also puts the firmware on the Arduino for you, so you never
have to open Arduino IDE.

1. Download `pwkey-X.Y-macos.zip` from the [latest release](https://github.com/stefikp/pwkey/releases/latest),
   unzip it and move **pwkey.app** to **Applications**.
2. Open it. The app is not notarized by Apple, so the first time go to
   **System Settings → Privacy & Security → Open Anyway** (or run
   `xattr -dr com.apple.quarantine /Applications/pwkey.app`).
3. If macOS says `python3` is missing, run `xcode-select --install` (Xcode Command Line Tools).
4. Install [Arduino IDE](https://www.arduino.cc/en/software). Just install it: pwkey uses the
   `arduino-cli` inside it and adds the Arduino Due board package by itself the first time.
5. Connect the Due's **Programming port** to your Mac and in pwkey click
   **Settings → General → Upload to Arduino…**. It compiles the firmware bundled in the app,
   uploads it and checks it (about a minute; the first time a few more minutes for the board
   package). This works with a brand-new, empty Due too.
6. Continue with [step 3](#3-type-a-password).

Later firmware updates work the same way: when a new app version brings new firmware, an orange
bar offers **Upload to Arduino** (see [Updates](#updates)).

To build everything yourself from source, follow these steps:

### 1. Flash the firmware

Skip this if you use pwkey.app: it does it for you (see above). Manually in Arduino IDE:

1. Arduino IDE → **Boards Manager** → install **Arduino SAM Boards (32-bits ARM Cortex-M3)**.
2. Open `firmware/pwkey/pwkey.ino`.
3. Board: **Arduino Due (Programming Port)**. Port: the `/dev/cu.usbmodem…` of the Programming port.
4. Click **Upload**.

Or let pwkey do it: **Settings → General → Upload to Arduino…** in the app, or
`python3 mac/pwkey.py --flash`. It uses the `arduino-cli` that comes with Arduino IDE
and installs the SAM board package if it is missing.

> [!WARNING]
> Never open the Due's Programming port at **1200 baud**: that erases its flash.
> pwkey always uses 115200.

### 2. Build and install the app

```bash
mac/build_app.sh
```

This builds `pwkey.app` and installs it into `~/Applications`. Find it with Spotlight or drag
it to the Dock. Run the script again after changing `mac/pwkey.py`.

### 3. Type a password

1. Connect the Programming port to your Mac and the Native port to the target computer.
2. Open **pwkey**. The green dot means the Arduino is connected.
3. Fill in **User** and **Password**.
4. On the target computer, click into the user name field.
5. In pwkey, press **Enter** (or click **User + password**).

## The app

| Control | What it does |
|---|---|
| **Computer** → **Saved passwords** | Pick a computer to fill in its saved user and password. Needs Touch ID or your Mac password. See [Saved passwords](#saved-passwords). |
| **Save password…** | Save the current user and password in the macOS Keychain under a computer name. |
| **User** | User name. Every name you send is remembered; pick one with the arrow next to the field. Leave empty to type only the password. |
| **Password** | Kept only while the window is open, unless you save it with **Save password…**. The eye button shows it in a font where `l I 1 \|` look different. |
| **User only** / **Password only** | Type just that field (plus the *At the end* key). |
| **Between user and password** | Tab, Enter or none. With Enter, pwkey waits a moment before the password so the target can switch fields. |
| **At the end** | Tab, Enter or none, after the last field. |
| **Target** | Keyboard layout of the target computer (see [Keyboard layouts](#keyboard-layouts)). |
| **Text or command** | Long or multi-line text, e.g. a Terminal command. Every line ends with Enter; **Press Enter at the end (run)** controls the last one. Type it with **Type text** or ⌘↩. |
| **Saved** / **Save** | Save a command and insert it again later. |

Good to know:

- Fields are **not cleared** after sending, so you can send the same thing again or just replace the password.
- The text field never turns quotes into “smart quotes” or `--` into a dash; commands are typed exactly.
- Text is limited to 2000 plain ASCII characters (no accented letters) and types at about 10–15 characters per second. Empty lines are skipped.
- **Settings** (⌘,): language (English / Slovenčina), saved user names, saved commands, saved passwords.
  Saved commands are stored unencrypted, so don't save commands that contain passwords.
- While the app is open it **holds the serial port**. Quit it before uploading firmware from
  Arduino IDE or using the command-line client.

## Updates

pwkey checks GitHub for a new version when it starts (and every 12 hours while it runs).
You can also use **pwkey → Check for Updates…** or the button in **Settings → General**.

- **New app version:** a blue bar appears at the top of the window. **What's new** shows the
  latest changes. If you built the app yourself, **Update** runs `git pull` in the project
  folder, rebuilds the app and restarts it. If you downloaded it, **Download** opens the latest
  release; replace pwkey.app with the new one.
- **New Arduino firmware:** an orange bar tells you which version the Arduino has and which is
  available. Click **Upload to Arduino**: pwkey releases the port, compiles the firmware,
  uploads it and checks the version the Arduino reports. It takes about a minute; don't unplug
  the Arduino meanwhile. If the upload fails (the Due is then empty), just click **Try again**.
  Requires Arduino IDE to be installed. If the bar says *Update pwkey first*, update the app,
  then upload.
- Turn off automatic checks in **Settings → General**. The check only downloads two public
  files from this repository; nothing about you or your computers is sent.

## Command-line client

`mac/pwkey.py` does the same from the terminal and reads the password from the clipboard.
Its messages are in Slovak.

```bash
python3 mac/pwkey.py --ping      # check the connection
python3 mac/pwkey.py -u admin -e # type "admin", Tab, password from the clipboard, Enter
```

| Option | Meaning |
|---|---|
| `-e`, `--enter` | press Enter after the password |
| `-u admin` | type the user name and Tab first |
| `-l MACSK` / `SK` / `US` / `CZ` / `ALT` | layout of the target computer (default `MACSK`) |
| `--arm` | type only after the button on the Arduino is pressed (see below) |
| `--spell` | print the password character by character with names (in Slovak) |
| `--test` | type all printable ASCII characters (layout test) |
| `--flash` | compile the firmware and upload it to the Arduino (needs Arduino IDE) |
| `-d 40` | slower typing (ms between key presses, default 20) |
| `--keep` | do not clear the clipboard afterwards |
| `--notify` | show a macOS notification with the result |

Defaults can be set with environment variables: `PWKEY_LAYOUT`, `PWKEY_ENTER=1`,
`PWKEY_USER`, `PWKEY_DELAY`, `PWKEY_PORT`. `--no-user` ignores `PWKEY_USER` once.

**Keyboard shortcut:** create a shortcut in the **Shortcuts** app with a *Run Shell Script* action

```
/opt/homebrew/bin/python3 "$HOME/pwkey/mac/pwkey.py" -u admin -e --notify
```

and assign it a key combination (e.g. ⌃⌥⌘V). Then: copy the password, click into the user
field on the target, press the shortcut.

**Optional confirm button:** wire a button between **pin 2** and **GND**. With `--arm` the
Arduino accepts the password, blinks LED 13 and types only after you press the button
(within 60 s). This protects against typing into the wrong window.

## Keyboard layouts

Choose the layout that is set **on the target computer**:

| Target computer | App: Target | CLI |
|---|---|---|
| **Mac, Slovak keyboard** | Mac – Slovak | `-l MACSK` (default) |
| Windows, Slovak | Windows – Slovak | `-l SK` |
| Windows, English (US) | Windows – English (US) | `-l US` |
| Windows, Czech | Windows – Czech | `-l CZ` |
| Windows, unknown layout | Windows – Alt codes | `-l ALT` (Alt + numpad codes, needs Num Lock) |

- The macOS table is generated straight from macOS (`tools/mac_layout_dump.py` →
  `tools/macos_slovak.json` → `tools/gen_layouts.py`). The Windows tables follow the
  official KBDSL / KBDCZ layouts.
- **Test before real use:** on a logged-in computer with the same layout, open a plain-text
  editor and run `python3 mac/pwkey.py --test`. Compare the output character by character.
- Adding another layout means adding a table to `tools/gen_layouts.py` and regenerating `layouts.h`.

> [!NOTE]
> The macOS Slovak layout has been verified on real hardware at the macOS login window.
> The Windows tables are verified only by the simulated tests so far.

### Saved passwords

Optional. If you type the same computer's password more than once, save it:

1. Fill in **User** and **Password** and click **Save password…**. Keep the suggested user name,
   or enter a computer name instead (e.g. `MacBook-042`).
   You can also save a password for a name in **Settings → Names**: select it and click **Password…**.
2. Next time pick it from **Saved passwords**, or pick the user name from the arrow next to **User**
   (names with a saved password have a 🔑). macOS asks for **Touch ID** (or your Mac
   password), then pwkey fills in the user and password. The date shows when it was saved.
3. Manage them in **Settings → Passwords**: see the list, delete one, and choose when old ones are
   **deleted automatically** (7, 30 (default), 90 days, 1 year or never). Handy when passwords rotate.

Where they live:

- In the **macOS Keychain** (login keychain) of your Mac, encrypted, one item per computer named
  `pwkey: <computer>`. Not in the app's preferences, not in the Arduino, never on GitHub.
- Other apps can't read them without a macOS Keychain prompt.
- Because the app is ad-hoc signed, macOS may ask once after each update whether pwkey may
  use its saved items. Choose **Always Allow**.

## Security

- The password is sent over USB serial to the Arduino, kept only in its RAM and overwritten with zeros right after typing. Nothing is written to flash.
- The app doesn't save the password unless you choose **Save password…**. Saved passwords go to the macOS Keychain and are filled in only after Touch ID or your Mac password ([details](#saved-passwords)).
- The command-line client clears the clipboard after a successful send (unless `--keep`).
- The serial port is opened exclusively, so no other program can read from or write to it at the same time.
- Saved user names and commands are stored unencrypted in the app's preferences.
- Like any USB keyboard, the Arduino types into whatever window has focus. Use `--arm` with a button if that worries you.

## Troubleshooting

| Problem | Fix |
|---|---|
| Red dot / *Arduino Due not found* | Connect the **Programming** port (not Native) to your Mac |
| *target not connected* | The Native port is not plugged into the target, or the target has not loaded the keyboard yet |
| Wrong symbols (`+ľščť` instead of digits, Y↔Z swapped) | Wrong **Target** layout |
| *caps lock is on and could not be turned off* | Turn Caps Lock off on the target by hand |
| *The computer does not report Caps Lock state* | The target did not send its LED state; check Caps Lock by hand |
| `ALT` mode types garbage | Turn Num Lock on |
| *The port is in use by another program* | Quit the pwkey app (or the Arduino IDE serial monitor) |
| Characters get lost | Type slower: `-d 40` |
| `<` `>` appear instead of `\` `\|` on a Mac | macOS treats the keyboard as ISO; open an issue |
| Compile error about `USBDevice.configured` | Uncomment `#define PWKEY_NO_CONFIGURED_CHECK` in `pwkey.ino` |

## Development

```bash
python3 tests/test_all.py      # 28 tests, no hardware needed (uses clang++)
python3 tools/gen_layouts.py   # regenerate firmware/pwkey/layouts.h after changing layouts
```

The tests compile the firmware on the Mac against stubbed Arduino APIs, feed it commands and
decode the resulting HID reports with models of each keyboard layout. For all 95 printable
ASCII characters in every layout they check that exactly the original text comes out. They
also check Caps Lock handling, that the password does not stay in RAM, and the Mac client
end to end over a pseudo-terminal.

Regenerate the screenshot (uses demo data, needs no Arduino):

```bash
mac/build_app.sh && PWKEY_DEMO=1 PWKEY_SNAPSHOT="$PWD/docs/pwkey-app.png" \
  build/pwkey.app/Contents/MacOS/pwkey -lang en -user admin -sep tab -end enter -cmdEnter YES -layout MACSK
```

**Releasing a new version:** raise the number in `VERSION` (app) and, if the firmware changed,
`FW_VERSION` in `firmware/pwkey/pwkey.ino`, then push to `main`. The
[Release workflow](.github/workflows/release.yml) runs the tests, builds a universal
pwkey.app (`PWKEY_RELEASE=1 mac/build_app.sh`) and publishes GitHub Release `vX.Y` with the zip.
Installed apps will offer the update. Commits that don't change `VERSION` (e.g. documentation)
don't trigger it.

### Project layout

| Path | What it is |
|---|---|
| `firmware/pwkey/pwkey.ino` | Arduino Due firmware |
| `firmware/pwkey/pwk_keyboard.h` | USB HID keyboard that also reads the Caps/Num Lock LEDs |
| `firmware/pwkey/layouts.h` | keyboard layout tables (generated) |
| `mac/pwkey.py` | command-line client and the app's helper process (Python standard library only) |
| `mac/app/` | SwiftUI source of pwkey.app (`Vault.swift`: saved passwords in the Keychain) |
| `mac/build_app.sh` | builds and installs pwkey.app |
| `VERSION` | app version, used by the update check |
| `tools/` | layout generator and macOS layout dump |
| `tests/` | hardware-free tests |

### Serial protocol

115200 baud, one command per line, text as hex:

```
PING                                       -> PONG pwkey 1.2
TYPE <US|SK|CZ|MACSK|ALT> <0|1> <ms> <hex> -> OK <n> [CAPSOFF] [NUMON] [NOLEDS]   (0|1 = Enter)
ARM  <US|SK|CZ|MACSK|ALT> <0|1> <ms> <hex> -> ARMED … OK <n> | TIMEOUT | CANCELLED
TEST <US|SK|CZ|MACSK|ALT> <ms>             -> OK 95
CANCEL
```

The app talks to `mac/pwkey.py --serve` with one JSON object per line
(`{"op": "status"}`, `{"op": "type", …}`, `{"op": "text", …}`), which keeps the serial port open.

## License

[MIT](LICENSE)
