#!/bin/bash
# Zostaví pwkey.app (okno na zadanie mena a hesla) a nainštaluje ju do ~/Applications.
# Treba len Xcode Command Line Tools (swiftc). Spusti znova po každej zmene pwkey.py.
#
# PWKEY_RELEASE=1: zostavenie pre GitHub Release – univerzálna appka (Apple Silicon + Intel),
# bez cesty k zdrojákom (aktualizuje sa stiahnutím z Releases) a bez inštalácie do ~/Applications.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
APP="$ROOT/build/pwkey.app"
TMP="$(mktemp -d)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
RELEASE="${PWKEY_RELEASE:-0}"
trap 'rm -rf "$TMP"' EXIT

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

echo "• kompilujem…"
if [ "$RELEASE" = 1 ]; then ARCHS="arm64 x86_64"; else ARCHS="$(uname -m)"; fi
BINS=()
for arch in $ARCHS; do
    swiftc -swift-version 5 -O -parse-as-library -target "$arch-apple-macos14.0" \
        app/PwkeyApp.swift app/Vault.swift -o "$TMP/pwkey-$arch"
    BINS+=("$TMP/pwkey-$arch")
done
lipo -create "${BINS[@]}" -output "$APP/Contents/MacOS/pwkey"
cp pwkey.py "$APP/Contents/Resources/pwkey.py"
# zdroják firmvéru, aby appka vedela nahrať firmvér aj bez stiahnutého projektu
mkdir -p "$APP/Contents/Resources/firmware/pwkey"
cp "$ROOT"/firmware/pwkey/*.ino "$ROOT"/firmware/pwkey/*.h "$APP/Contents/Resources/firmware/pwkey/"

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
$( [ "$RELEASE" = 1 ] || echo "  <key>PwkeySourceDir</key><string>$ROOT</string>" )
</dict>
</plist>
PLIST

codesign --force --sign - "$APP" >/dev/null 2>&1

if [ "$RELEASE" = 1 ]; then
    echo "✓ hotovo: $APP (verzia $VERSION, $COMMIT, $(lipo -archs "$APP/Contents/MacOS/pwkey"))"
    exit 0
fi

DEST="$HOME/Applications/pwkey.app"
mkdir -p "$HOME/Applications"
rm -rf "$DEST"
ditto "$APP" "$DEST"
echo "✓ hotovo: $DEST (verzia $VERSION, $COMMIT)"
