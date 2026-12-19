#!/bin/bash
set -euo pipefail
PACKAGE="$(cd "$(dirname "$0")" && pwd -P)"
source "$PACKAGE/src/i18n.sh"
if [ "${1:-}" = "--ui-smoke" ]; then ui uninstall_ask; ui notes_hint; exit 0; fi
INSTALL="$HOME/Library/Application Support/实时翻译"
if [ "${LIVETRANS_TEST_MODE:-0}" = 1 ]; then
    : "${LIVETRANS_TEST_INSTALL_DIR:?LIVETRANS_TEST_INSTALL_DIR required}"
    INSTALL="$LIVETRANS_TEST_INSTALL_DIR"
    if [ "$INSTALL" = "$HOME/Library/Application Support/实时翻译" ]; then ui test_guard; exit 2; fi
fi
if [ ! -f "$INSTALL/.livetrans-install.json" ] || [ ! -x "$INSTALL/.venv/bin/python" ]; then
    ui install_not_found path "$INSTALL"; exit 1
fi
# Use this package's archive safeguards even when removing an older installation.
"$INSTALL/.venv/bin/python" -B "$PACKAGE/src/setup_install.py" uninstall "$INSTALL" "$@"
if [ "${1:-}" != --yes ] && [ -t 0 ]; then read -r -p "$(ui press_enter)" _; fi
