#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# arm64 (Apple silicon) or x86_64 (Intel, v0.4.9); the installer exports LT_ARCH.
arch="${LT_ARCH:-$(uname -m)}"
shared=..
if [[ -f ../../src/Theme.swift ]]; then shared=../../src; fi
app="${1:-$PWD/实时字幕.app}"
stage="$PWD/.build/NativeSubtitleBundle"
incoming="${app}.incoming-$$"
mkdir -p "$stage/Contents/MacOS" "$stage/Contents/Resources" "$(dirname "$app")"
echo "Compiling LiveTransOverlay ($arch, macOS 14.0)…"
# macOS Bash 3.2 treats an empty array as unset under set -u on older SDKs.
flags=(-O)
glass_header="${SDKROOT:-$(xcrun --show-sdk-path)}/System/Library/Frameworks/AppKit.framework/Headers/NSGlassEffectView.h"
if [[ -f "$glass_header" ]]; then
  flags+=(-D LT_HAS_GLASS)
  if grep -q 'effectIsInteractive' "$glass_header"; then flags+=(-D LT_GLASS_INTERACTIVE); fi
fi
xcrun swiftc "${flags[@]}" -target "$arch-apple-macos14.0" \
  Overlay.swift CaptionMotion.swift Transport.swift Verification.swift "$shared/I18n.swift" "$shared/Theme.swift" "$shared/StudyPanels.swift" -o "$stage/Contents/MacOS/LiveTransOverlay" \
  -framework AppKit -framework Carbon -framework Foundation -framework QuartzCore
cp "$shared/fonts.json" "$stage/Contents/Resources/fonts.json"
cp "$shared/theme.json" "$stage/Contents/Resources/theme.json"
cp "$shared/i18n.json" "$stage/Contents/Resources/i18n.json"
cp Info.plist "$stage/Contents/Info.plist"
# This is a generated build tree. Sign before adding .app: FileProvider/Finder
# regenerates FinderInfo on .app folders and otherwise races codesign.
xattr -cr "$stage"
codesign --force --sign - "$stage"
codesign --verify --deep --strict --verbose=2 "$stage"
ditto --norsrc --noextattr "$stage" "$incoming"
# Replace the entire bundle so macOS never sees an overwritten signed inode.
# Preserve the previous generated app as a reversible build artifact.
if [ -e "$app" ]; then mv "$app" "$PWD/.build/previousBundle-$$"; fi
mv "$incoming" "$app"
echo "Built: $app"
file "$app/Contents/MacOS/LiveTransOverlay"
