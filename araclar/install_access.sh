#!/bin/sh
# Run locally on macOS. No installer downloads, prompts or automatic login.
set -eu
umask 077
cd "$(dirname "$0")"
test "$(uname -s)" = Darwin
case "$#:$*" in
    0:) name="Pictal Access"; identifier=PilotAccess; set -- ;;
    1:--history) name="Pictal History"; identifier=PilotHistory; set -- -D HISTORY_ONLY ;;
    *) echo "Usage: sh araclar/install_access.sh [--history]" >&2; exit 2 ;;
esac
base="$HOME/FilmAgencyData"
mkdir -p "$base"
target="$base/$name.app"
test ! -e "$target" || { echo "$name already exists." >&2; exit 2; }
stage=$(mktemp -d "$base/.access.XXXXXXXX")
bundle="$stage/$name.app"
mkdir -p "$bundle/Contents/MacOS"
cat > "$bundle/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleName</key><string>$name</string>
<key>CFBundleIdentifier</key><string>studio.pictal.$identifier</string>
<key>CFBundleExecutable</key><string>$name</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
</dict></plist>
PLIST
/usr/bin/swiftc -O "$@" provider_access.swift -o "$bundle/Contents/MacOS/$name"
/usr/bin/codesign --force --sign - "$bundle"
/usr/bin/codesign --verify --strict "$bundle"
mv "$bundle" "$target"
rmdir "$stage"
