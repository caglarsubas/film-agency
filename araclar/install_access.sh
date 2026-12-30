#!/bin/sh
# Run locally on macOS. No installer downloads, prompts or automatic login.
set -eu
umask 077
cd "$(dirname "$0")"
test "$(uname -s)" = Darwin
base="$HOME/FilmAgencyData"
mkdir -p "$base"
target="$base/Pictal Access.app"
test ! -e "$target" || { echo "Pictal Access already exists." >&2; exit 2; }
stage=$(mktemp -d "$base/.access.XXXXXXXX")
bundle="$stage/Pictal Access.app"
mkdir -p "$bundle/Contents/MacOS"
cat > "$bundle/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Pictal Access</string>
<key>CFBundleIdentifier</key><string>studio.pictal.PilotAccess</string>
<key>CFBundleExecutable</key><string>Pictal Access</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
</dict></plist>
PLIST
/usr/bin/swiftc -O provider_access.swift -o "$bundle/Contents/MacOS/Pictal Access"
/usr/bin/codesign --force --sign - "$bundle"
/usr/bin/codesign --verify --strict "$bundle"
mv "$bundle" "$target"
rmdir "$stage"
