#!/bin/bash
set -euo pipefail
umask 077
PACKAGE="$(cd "$(dirname "$0")" && pwd -P)"
installer_language_override="${LIVETRANS_UI_LANG:-}"
source "$PACKAGE/src/i18n.sh"
if [ "$#" = 0 ] && [ -t 0 ] && [ -z "$installer_language_override" ]; then
    ui_select_install_language
fi
ui install_title
if [ "${1:-}" = "--ui-smoke" ]; then ui permission_hint; ui stop_hint; exit 0; fi
YES=0
if [ "${1:-}" = "--yes" ]; then YES=1; elif [ "$#" -gt 0 ]; then ui unknown_argument; exit 2; fi
finish_pause() { if [ "$YES" = 0 ] && [ -t 0 ]; then read -r -p "$(ui press_enter)" _; fi; }
trap 'code=$?; if [ "$code" -ne 0 ]; then ui install_failed code "$code"; fi; finish_pause' EXIT
# 只清除这份解压包的隔离标记，不触碰其他下载。
/usr/bin/xattr -dr com.apple.quarantine "$PACKAGE" 2>/dev/null || true
# v0.4.9: Apple silicon or Intel. A Terminal opened with Rosetta would report x86_64 on Apple silicon and install the
# slower Intel build, so it is refused (test mode may opt in to exercise the Intel path on Apple silicon).
if [ "$(/usr/sbin/sysctl -n sysctl.proc_translated 2>/dev/null || true)" = 1 ] && \
   ! { [ "${LIVETRANS_TEST_MODE:-0}" = 1 ] && [ "${LIVETRANS_TEST_ALLOW_ROSETTA:-0}" = 1 ]; }; then
    ui rosetta_terminal; exit 1
fi
ARCH="$(uname -m)"
case "$ARCH" in arm64) ;; x86_64) ui intel_mode ;; *) ui arch_unsupported; exit 1 ;; esac
export LT_ARCH="$ARCH"
major="$(sw_vers -productVersion | cut -d. -f1)"
if [ "$major" -lt 14 ]; then ui mac_required; exit 1; fi
if [ "$major" -lt 26 ]; then ui legacy_asr; fi
# 许可和开发者路径的问题要先处理，切换 SDK 无法解决。
stop_for_toolchain_error() {
    local error
    error="$(printf '%s' "$1" | LC_ALL=C tr '[:upper:]' '[:lower:]')"
    case "$error" in
        *license*) ui xcode_license_required ;;
        *"invalid active developer path"*|*"xcode-select: error"*|*"unable to find utility"*"swiftc"*|\
        *"swiftc"*"not found"*|*"xcrun"*"not found"*|*"xcrun"*"no such file or directory"*)
            ui xcode_path_invalid ;;
        *) return 0 ;;
    esac
    if [ -n "$2" ]; then /bin/rm -rf "$2"; fi
    exit 1
}

# 默认 SDK 与编译器不匹配时，从新到旧尝试其他 SDK。用户指定了 SDKROOT 时只探测该 SDK。
pick_sdk() {
    local xcrun="${LIVETRANS_XCRUN:-/usr/bin/xcrun}" probe sdk default_sdk dirs error
    if [ ! -x "$xcrun" ] && ! command -v "$xcrun" >/dev/null 2>&1; then
        ui xcode_path_invalid; exit 1
    fi
    probe="$(mktemp -d)"
    printf 'print("ok")\n' > "$probe/p.swift"
    if error="$("$xcrun" swiftc -target "$ARCH-apple-macos14.0" "$probe/p.swift" -o "$probe/p" 2>&1 >/dev/null)"; then
        /bin/rm -rf "$probe"; return 0
    fi
    stop_for_toolchain_error "$error" "$probe"
    if [ -z "${SDKROOT:-}" ]; then
        if ! default_sdk="$("$xcrun" --show-sdk-path 2>"$probe/sdk-error")"; then
            stop_for_toolchain_error "$(cat "$probe/sdk-error")" "$probe"
            default_sdk=/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk
        fi
        dirs="$(dirname "$default_sdk")"
        while IFS= read -r sdk; do
            if error="$(SDKROOT="$sdk" "$xcrun" swiftc -target "$ARCH-apple-macos14.0" "$probe/p.swift" -o "$probe/p" 2>&1 >/dev/null)"; then
                /bin/rm -rf "$probe"; export SDKROOT="$sdk"; ui sdk_switched path "$sdk"; return 0
            fi
            stop_for_toolchain_error "$error" "$probe"
        done < <( { ls -d "$dirs"/MacOSX[0-9]*.sdk /Library/Developer/CommandLineTools/SDKs/MacOSX[0-9]*.sdk \
                    /Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX[0-9]*.sdk 2>/dev/null || true; } \
                  | awk -F/ '{v=$NF; sub(/^MacOSX/,"",v); sub(/\.sdk$/,"",v); split(v,p,"."); if (p[1]+0>=14) printf "%d %d %s\n", p[1], p[2]+0, $0}' \
                  | sort -k1,1nr -k2,2nr | cut -d' ' -f3- | awk '!seen[$0]++')
    fi
    /bin/rm -rf "$probe"; ui sdk_unusable; exit 1
}

check_disk_space() {
    local free_kb required_bytes=6000000000 required available
    if [ "${LIVETRANS_TEST_MODE:-0}" = 1 ] && [ -n "${LIVETRANS_TEST_FREE_KB:-}" ]; then
        free_kb="$LIVETRANS_TEST_FREE_KB"
    elif ! free_kb="$(/bin/df -Pk "$HOME" 2>/dev/null | /usr/bin/awk 'NR == 2 {print $4}')"; then
        free_kb=''
    fi
    case "$free_kb" in ''|*[!0-9]*) ui disk_check_failed; exit 1 ;; esac
    # Intel downloads Whisper small (0.48 GB) instead of large-v3 (3.1 GB).
    if [ "$ARCH" = x86_64 ]; then required_bytes=3000000000; fi
    if /usr/bin/python3 -I -B "$PACKAGE/src/model_cache.py" >/dev/null 2>&1; then
        required_bytes=1500000000
    fi
    if [ "$free_kb" -lt "$(( (required_bytes + 1023) / 1024 ))" ]; then
        required="$(LC_ALL=C /usr/bin/awk -v bytes="$required_bytes" 'BEGIN {printf "%g", bytes / 1e9}')"
        available="$(LC_ALL=C /usr/bin/awk -v kb="$free_kb" 'BEGIN {printf "%.2f", int(kb * 1024 / 1e7) / 100}')"
        case "$UI_LANG" in fr|es) required="${required/./,}"; available="${available/./,}" ;; esac
        ui disk_space_insufficient required "$required" available "$available"
        exit 1
    fi
}

pick_sdk
check_disk_space
INSTALL="$HOME/Library/Application Support/实时翻译"
APP="$HOME/Applications/LiveTrans.app"  # v0.4.1: renamed from 实时翻译.app (the old bundle is replaced)
SERVICE=anthropic-api-key
ACCOUNT=livetrans
if [ "${LIVETRANS_TEST_MODE:-0}" = 1 ]; then
    : "${LIVETRANS_TEST_INSTALL_DIR:?LIVETRANS_TEST_INSTALL_DIR required}"
    : "${LIVETRANS_TEST_APP_PATH:?LIVETRANS_TEST_APP_PATH required}"
    : "${LIVETRANS_TEST_KEYCHAIN_SERVICE:?LIVETRANS_TEST_KEYCHAIN_SERVICE required}"
    : "${LIVETRANS_TEST_KEYCHAIN_ACCOUNT:?LIVETRANS_TEST_KEYCHAIN_ACCOUNT required}"
    INSTALL="$LIVETRANS_TEST_INSTALL_DIR"; APP="$LIVETRANS_TEST_APP_PATH"
    SERVICE="$LIVETRANS_TEST_KEYCHAIN_SERVICE"; ACCOUNT="$LIVETRANS_TEST_KEYCHAIN_ACCOUNT"
    if [ "$SERVICE" = anthropic-api-key ] || [ "$ACCOUNT" = livetrans ]; then ui test_guard; exit 2; fi
    if [ "$INSTALL" = "$HOME/Library/Application Support/实时翻译" ] || [ "$APP" = "$HOME/Applications/LiveTrans.app" ] || [ "$APP" = "$HOME/Applications/实时翻译.app" ]; then ui test_guard; exit 2; fi
fi
case "$INSTALL" in /*) ;; *) ui unsafe_path path "$INSTALL"; exit 2;; esac
case "$SERVICE$ACCOUNT" in *[!A-Za-z0-9._-]*) ui test_guard; exit 2;; esac
case "$INSTALL" in /|"$HOME"|"$HOME/Library"|"$HOME/Documents"|"$PACKAGE") ui unsafe_path path "$INSTALL"; exit 2;; esac
if [ -e "$INSTALL" ] && [ "$(cat "$INSTALL/.livetrans-owner" 2>/dev/null || true)" != livetrans-share-v1 ]; then ui unsafe_path path "$INSTALL"; exit 2; fi
if [ -L "$INSTALL" ]; then ui unsafe_path path "$INSTALL"; exit 2; fi
mkdir -p "$INSTALL/bin"
printf '%s\n' livetrans-share-v1 > "$INSTALL/.livetrans-owner"
export UV_PYTHON_INSTALL_DIR="$INSTALL/python"
export UV_PYTHON_BIN_DIR="$INSTALL/bin"
export UV_CACHE_DIR="$INSTALL/uv-cache"
export UV_NO_MODIFY_PATH=1
export PYTHONDONTWRITEBYTECODE=1
export PATH="$INSTALL/bin:$PATH"
UV="$INSTALL/bin/uv"
if [ ! -x "$UV" ]; then
    ui uv_download
    # 这里 curl 仅下载官方安装器；不用于抓网页。
    /usr/bin/curl --fail --location --retry 3 --connect-timeout 20 --max-time 180 \
        https://astral.sh/uv/0.12.3/install.sh -o "$INSTALL/uv-install.sh"
    UV_UNMANAGED_INSTALL="$INSTALL/bin" /bin/sh "$INSTALL/uv-install.sh"
else ui uv_cached; fi
# Name the CPU explicitly: Python's architecture decides MLX (arm64) or CTranslate2 (x86_64), and must match ARCH.
case "$ARCH" in arm64) PYTHON_REQUEST=cpython-3.12.13-macos-aarch64 ;; *) PYTHON_REQUEST=cpython-3.12.13-macos-x86_64 ;; esac
"$UV" --no-config python install "$PYTHON_REQUEST"
# An environment restored from a Mac with the other CPU (Migration Assistant, Time Machine) is rebuilt.
if [ -x "$INSTALL/.venv/bin/python" ] && \
   [ "$("$INSTALL/.venv/bin/python" -I -c 'import platform; print(platform.machine())' 2>/dev/null || true)" != "$ARCH" ]; then
    /bin/rm -rf "$INSTALL/.venv"
fi
if [ ! -x "$INSTALL/.venv/bin/python" ]; then
    "$UV" --no-config venv --managed-python --python "$PYTHON_REQUEST" "$INSTALL/.venv"
else ui venv_cached; fi
PY="$INSTALL/.venv/bin/python"
# 首次先写归属标记，使中断后仍能重跑；测试标识不包含密钥。
"$PY" -B "$PACKAGE/src/setup_install.py" configure "$INSTALL" "$APP" "$SERVICE" "$ACCOUNT"
for name in theme.py theme.json Theme.swift fonts.json AppIcon.png host.css host.js classroom.css classroom.js audio_input.py assist.py StudyPanels.swift claude_key.py glossary.py livetrans.py apple_stream.py webview.py host.py model_cache.py prepare_model.py setup_install.py storage.py requirements.txt requirements-intel.txt session.py I18n.swift i18n.json i18n.py i18n.sh; do
    [ -e "$INSTALL/$name" ] && chmod u+w "$INSTALL/$name"
    cp "$PACKAGE/src/$name" "$INSTALL/$name"
done
for name in CHANGELOG.md README.txt LICENSE.txt THIRD_PARTY_NOTICES.txt; do
    [ -e "$INSTALL/$name" ] && chmod u+w "$INSTALL/$name"
done
cp "$PACKAGE/CHANGELOG.md" "$INSTALL/CHANGELOG.md"
cp "$PACKAGE/README.txt" "$INSTALL/README.txt"
cp "$PACKAGE/LICENSE.txt" "$INSTALL/LICENSE.txt"
for name in THIRD_PARTY_NOTICES.txt; do
    cp "$PACKAGE/docs/$name" "$INSTALL/$name"
done
# 说明和授权文件设为只读：用「文本编辑」打开时显示已锁定，避免误改后自动保存。
chmod 444 "$INSTALL/LICENSE.txt" "$INSTALL/CHANGELOG.md" "$INSTALL/README.txt"
cp "$PACKAGE/src/bin/livetrans" "$INSTALL/bin/livetrans"
chmod 700 "$INSTALL/bin/livetrans"
mkdir -p "$INSTALL/apple_asr"
for name in AppleASR.swift Info.plist build.sh; do cp "$PACKAGE/native/apple_asr/$name" "$INSTALL/apple_asr/$name"; done
# requirements.txt is the complete pinned set; pip sync installs exactly it (no dependency resolution),
# so packages that mlx-whisper declares but never imports at runtime (torch and its helpers) stay out.
# Intel uses requirements-intel.txt (faster-whisper on CTranslate2 instead of MLX, which has no Intel build).
REQUIREMENTS="$INSTALL/requirements.txt"
if [ "$ARCH" = x86_64 ]; then REQUIREMENTS="$INSTALL/requirements-intel.txt"; fi
"$UV" --no-config pip sync --python "$PY" "$REQUIREMENTS"
# .venv files are APFS clones of the cache, so cleaning costs nothing; drop what an older version cached.
"$UV" --no-config cache clean torch sympy networkx mpmath jinja2 markupsafe >/dev/null 2>&1 || true
"$UV" --no-config cache prune >/dev/null 2>&1 || true
ui compile_app
mkdir -p "$INSTALL/app"
for name in LiveTransApp.swift NativeControls.swift StudyShortcuts.swift AssistRuntime.swift build-assist.sh Info.plist build.sh AppIcon.icns; do cp "$PACKAGE/native/app/$name" "$INSTALL/app/$name"; done
/bin/bash "$INSTALL/app/build.sh"
/bin/bash "$INSTALL/app/build-assist.sh" "$INSTALL/assist-runtime"
mkdir -p "$INSTALL/system_audio"
for name in SystemAudio.swift Info.plist build.sh; do cp "$PACKAGE/native/system_audio/$name" "$INSTALL/system_audio/$name"; done
/bin/bash "$INSTALL/system_audio/build.sh"
ui compile_asr 
/bin/bash "$INSTALL/apple_asr/build.sh"
ui compile_overlay
mkdir -p "$INSTALL/overlay"
for name in Overlay.swift CaptionMotion.swift Transport.swift Verification.swift Info.plist build.sh README.md; do
    cp "$PACKAGE/native/overlay/$name" "$INSTALL/overlay/$name"
done
INSTALL_OVERLAY_READY=0
if /bin/bash "$INSTALL/overlay/build.sh"; then
    INSTALL_OVERLAY_READY=1
    # build.sh keeps the replaced bundle for manual rollback; an installation does not need those copies.
    /usr/bin/find "$INSTALL/overlay/.build" -maxdepth 1 -name 'previousBundle-*' -exec /bin/rm -rf {} + 2>/dev/null || true
    ui overlay_ready
else
    ui overlay_build_failed
fi
ui prepare_english
"$INSTALL/apple_asr/apple-asr" --install-assets --probe
# Japanese lectures (v0.2.4): SpeechAnalyzer ja-JP needs macOS 26; older systems fall back to Whisper segments.
if [ "$ARCH" = x86_64 ]; then ui japanese_asr_unavailable_intel
elif [ "$major" -ge 26 ]; then
    ui prepare_japanese
    "$INSTALL/apple_asr/apple-asr" --locale ja-JP --install-assets --probe || true
else ui japanese_asr_unavailable; fi
KEY=''
if [ "$YES" = 1 ]; then
    if [ "${LIVETRANS_TEST_MODE:-0}" = 1 ]; then KEY="${LIVETRANS_TEST_API_KEY:-}"; fi
else
    ui key_prompt
    ui key_skip_hint
    read -r -s -p "$(ui key_input) " KEY || KEY=""
    echo
fi
if [ -n "$KEY" ]; then
    case "$KEY" in *[!A-Za-z0-9_-]*) ui key_invalid; KEY='';; esac
fi
if [ -n "$KEY" ]; then
    # The key reaches security(1) on stdin (printf is a shell builtin), never on a command line that ps can show.
    printf 'add-generic-password -U -s "%s" -a "%s" -j "livetrans:key_unverified" -w "%s"\n' "$SERVICE" "$ACCOUNT" "$KEY" | /usr/bin/security -i >/dev/null 2>&1
    /usr/bin/security find-generic-password -s "$SERVICE" -a "$ACCOUNT" >/dev/null 2>&1 || { ui install_failed code keychain; exit 1; }
    ui key_saved
else ui key_not_saved; fi
unset KEY LIVETRANS_TEST_API_KEY ANTHROPIC_API_KEY
"$PY" -B "$INSTALL/prepare_model.py"
"$PY" -B "$INSTALL/setup_install.py" app "$INSTALL"
if [ "$INSTALL_OVERLAY_READY" = 1 ]; then
    "$PY" -B "$INSTALL/setup_install.py" clean-install-cache "$INSTALL" || ui storage_cleanup_failed
fi
# v0.4.1: all permissions once, at install, filed under the App. Unattended (--yes) installs leave the prompts to
# the App's first launch, which asks only for permissions that were never answered.
if [ "${LIVETRANS_TEST_MODE:-0}" != 1 ]; then
    if [ "${LIVETRANS_SKIP_DOCK_MIGRATION:-0}" != 1 ]; then
        "$PY" -B "$INSTALL/setup_install.py" dock "$INSTALL" || ui dock_migration_failed
    fi
    if [ "$YES" = 0 ] || [ "${LIVETRANS_ASK_PERMISSIONS:-0}" = 1 ]; then
        ui permissions_request
        "$PY" -B "$INSTALL/setup_install.py" permissions "$INSTALL" || ui permissions_deferred
    else ui permissions_deferred; fi
fi
if [ "$YES" = 0 ]; then
    read -r -p "$(ui desktop_ask) " reply
    case "$reply" in y|Y|是) "$PY" -B "$INSTALL/setup_install.py" desktop "$INSTALL";; esac
fi
echo
ui installed path "$APP"
ui app_hint
ui gatekeeper_hint
ui permission_hint
ui stop_hint
ui notes_hint
