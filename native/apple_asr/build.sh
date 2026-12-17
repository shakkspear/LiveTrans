#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# arm64 (Apple silicon) or x86_64 (Intel, v0.4.9); the installer exports LT_ARCH.
arch="${LT_ARCH:-$(uname -m)}"
flags=(-D LIVETRANS_LEGACY_SPEECH)
sdk_major="$(xcrun --sdk macosx --show-sdk-version | cut -d. -f1)"
if [ "$sdk_major" -ge 26 ]; then flags=(-D LIVETRANS_MODERN_SPEECH); fi
xcrun swiftc -parse-as-library -O -target "$arch-apple-macos14.0" "${flags[@]}" \
  AppleASR.swift -o apple-asr \
  -framework Speech -framework AVFoundation \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist
