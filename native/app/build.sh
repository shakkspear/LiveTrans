#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# arm64 (Apple silicon) or x86_64 (Intel, v0.4.9); the installer exports LT_ARCH.
arch="${LT_ARCH:-$(uname -m)}"
shared=..
if [[ -f ../../src/Theme.swift ]]; then shared=../../src; fi
out="${1:-$PWD/build/LiveTrans}"
mkdir -p "$(dirname "$out")"
echo "Compiling LiveTrans app ($arch, macOS 14.0)…"
glass_flags=()
glass_header="${SDKROOT:-$(xcrun --show-sdk-path)}/System/Library/Frameworks/AppKit.framework/Headers/NSGlassEffectView.h"
if [[ -f "$glass_header" ]]; then
  glass_flags+=(-D LT_HAS_GLASS)
  if grep -q 'effectIsInteractive' "$glass_header"; then glass_flags+=(-D LT_GLASS_INTERACTIVE); fi
fi
xcrun swiftc "${glass_flags[@]}" -parse-as-library -O -target "$arch-apple-macos14.0" \
  LiveTransApp.swift NativeControls.swift StudyShortcuts.swift "$shared/I18n.swift" "$shared/Theme.swift" "$shared/StudyPanels.swift" -o "$out" \
  -framework Carbon -framework AppKit -framework WebKit -framework Foundation -framework AVFoundation -framework Speech
file "$out"
