## Download

**[pwkey-VERSION-macos.zip](https://github.com/stefikp/pwkey/releases/download/vVERSION/pwkey-VERSION-macos.zip)**: universal app for Apple Silicon and Intel Macs, macOS 14 or newer.

## Install

1. Unzip it and move **pwkey.app** to **Applications**.
2. Open it. The app is not notarized by Apple, so the first time macOS refuses to open it:
   go to **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.
   Or run this once in Terminal:
   ```
   xattr -dr com.apple.quarantine /Applications/pwkey.app
   ```
3. pwkey needs `python3` from the Xcode Command Line Tools. If it is missing, run `xcode-select --install`.
4. Install [Arduino IDE](https://www.arduino.cc/en/software) (just install it, no need to open it).
5. Connect the Due's Programming port and click **Settings → General → Upload to Arduino…**.
   pwkey compiles the bundled firmware, adds the Due board package if needed and uploads it.
   No separate firmware download; works with a new, empty Due too.

Updating: when a new version is out, pwkey shows a **Download** button that opens this page.
Replace the old pwkey.app with the new one.

*Slovensky:* rozbaľ zip, presuň pwkey.app do Aplikácií a pri prvom otvorení povoľ v
**Nastavenia systému → Súkromie a bezpečnosť → Napriek tomu otvoriť**. Návod je v
[README.sk.md](https://github.com/stefikp/pwkey/blob/main/README.sk.md).
