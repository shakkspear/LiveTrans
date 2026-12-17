#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# arm64 (Apple silicon) or x86_64 (Intel, v0.4.9); the installer exports LT_ARCH.
arch="${LT_ARCH:-$(uname -m)}"
mkdir -p build
xcrun swiftc -O -target "$arch-apple-macos14.0" SystemAudio.swift -o build/LiveTransAudio \
  -framework AppKit -framework AVFoundation -framework CoreAudio \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist
codesign --force --sign - --identifier local.livetrans.audio build/LiveTransAudio
codesign --verify --strict build/LiveTransAudio
