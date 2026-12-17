#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# arm64 (Apple silicon) or x86_64 (Intel, v0.4.9); the installer exports LT_ARCH.
arch="${LT_ARCH:-$(uname -m)}"
sdk="${SDKROOT:-$(xcrun --show-sdk-path)}"
flags=()
framework="$sdk/System/Library/Frameworks/Translation.framework"
if [[ -d "$framework/Modules" ]] && grep -qs 'installedSource' "$framework/Modules/Translation.swiftmodule/"*.swiftinterface; then
    flags+=(-D LT_HAS_TRANSLATION)
    if grep -qs 'installedSource.*preferredStrategy' "$framework/Modules/Translation.swiftmodule/"*.swiftinterface; then
        flags+=(-D LT_HAS_TRANSLATION_STRATEGY)
    fi
fi
xcrun swiftc "${flags[@]}" -parse-as-library -O -target "$arch-apple-macos14.0" AssistRuntime.swift -o "$1" -framework AVFoundation
