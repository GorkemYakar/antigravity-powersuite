#!/usr/bin/env bash
set -euo pipefail

# Uninstalls Antigravity PowerSuite on Linux / macOS.
# Usage: ./uninstall.sh [--keep-config]

PLUGIN_DIR="${HOME}/.gemini/config/plugins/antigravity-powersuite"
KEEP_CONFIG=0

for arg in "$@"; do
  case "$arg" in
    --keep-config) KEEP_CONFIG=1 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [ ! -d "$PLUGIN_DIR" ]; then
  echo "Antigravity PowerSuite is not installed at $PLUGIN_DIR."
  exit 0
fi

if [ "$KEEP_CONFIG" -eq 1 ] && [ -f "${PLUGIN_DIR}/hooks/shutdown_telegram_config.json" ]; then
  BACKUP="${HOME}/.gemini/config/shutdown_telegram_config.backup.json"
  cp "${PLUGIN_DIR}/hooks/shutdown_telegram_config.json" "$BACKUP"
  echo "Backed up Telegram config to $BACKUP"
fi

rm -rf "$PLUGIN_DIR"
echo "Removed $PLUGIN_DIR. Restart Antigravity to apply."
