#!/bin/sh
# Pictal Quote is a separate local app. Installation never launches the reader.
set -eu
umask 077
cd "$(dirname "$0")"
case "$#:${1:-}" in
    0:) quota=0 ;;
    1:--quota) quota=1 ;;
    *) exit 2 ;;
esac
test "$(uname -s)" = Darwin
base="$HOME/FilmAgencyData"
name="Pictal Quote"
identifier=PilotQuote
set --
if [ "$quota" -eq 1 ]; then
    name="Pictal Quota"
    identifier=PilotQuota
    set -- -D QUOTA_VERIFY
fi
target="$base/$name.app"
test -d "$base" && test ! -L "$base" || { echo "Expected a local FilmAgencyData directory." >&2; exit 2; }
test ! -e "$target" && test ! -L "$target" || { echo "$name already exists." >&2; exit 2; }
stage=$(mktemp -d "$base/.quote.XXXXXXXX")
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
/usr/bin/swiftc "$@" -D PRICE_TEST loopling_price.swift -o "$stage/check"
"$stage/check"
rm "$stage/check"
/usr/bin/swiftc "$@" -O loopling_price.swift -o "$bundle/Contents/MacOS/$name"
/usr/bin/codesign --force --sign - "$bundle"
/usr/bin/codesign --verify --strict "$bundle"
# Exclusive creation also protects against concurrent installers.
mkdir "$target"
mv "$bundle/Contents" "$target/Contents"
rmdir "$bundle" "$stage"
