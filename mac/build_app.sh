#!/bin/bash
# Zostaví pwkey.app (okno na zadanie mena a hesla) a nainštaluje ju do ~/Applications.
# Treba len Xcode Command Line Tools (swiftc). Spusti znova po každej zmene pwkey.py.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
APP="$ROOT/build/pwkey.app"
TMP="$(mktemp -d)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
trap 'rm -rf "$TMP"' EXIT

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

echo "• kompilujem…"
swiftc -swift-version 5 -O -parse-as-library -target "$(uname -m)-apple-macos14.0" \
    app/PwkeyApp.swift -o "$APP/Contents/MacOS/pwkey"
cp pwkey.py "$APP/Contents/Resources/pwkey.py"

echo "• ikona…"
swiftc -swift-version 5 app/make_icon.swift -o "$TMP/make_icon"
"$TMP/make_icon" "$TMP/pwkey.iconset"
iconutil -c icns "$TMP/pwkey.iconset" -o "$APP/Contents/Resources/pwkey.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>pwkey</string>
  <key>CFBundleDisplayName</key><string>pwkey</string>
  <key>CFBundleIdentifier</key><string>local.pwkey</string>
  <key>CFBundleExecutable</key><string>pwkey</string>
  <key>CFBundleIconFile</key><string>pwkey</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>PwkeyCommit</key><string>$COMMIT</string>
  <key>PwkeySourceDir</key><string>$ROOT</string>
</dict>
</plist>
PLIST

codesign --force --sign - "$APP" >/dev/null 2>&1

DEST="$HOME/Applications/pwkey.app"
mkdir -p "$HOME/Applications"
rm -rf "$DEST"
ditto "$APP" "$DEST"
echo "✓ hotovo: $DEST (verzia $VERSION, $COMMIT)"
