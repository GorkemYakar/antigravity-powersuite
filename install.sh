#!/usr/bin/env bash
set -euo pipefail

# Modular installer for Antigravity PowerSuite on Linux / macOS.
# Usage:
#   ./install.sh                              # Installs quota-guard only (default)
#   ./install.sh quota-guard shutdown-telegram

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_DIR="${HOME}/.gemini/config/plugins/antigravity-powersuite"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) is required." >&2
  exit 1
fi
PY_BIN="$(command -v python3)"

MODULES=("$@")
if [ ${#MODULES[@]} -eq 0 ]; then
  MODULES=("quota-guard")
fi

USE_QUOTA=0
USE_SHUTDOWN=0
for m in "${MODULES[@]}"; do
  case "$m" in
    quota-guard) USE_QUOTA=1 ;;
    shutdown-telegram) USE_SHUTDOWN=1 ;;
    all) USE_QUOTA=1; USE_SHUTDOWN=1 ;;
    lazy-graphify)
      echo "Note: lazy-graphify.ps1 is Windows PowerShell only. On Linux/macOS use upstream 'graphify' CLI directly." >&2
      ;;
    *)
      echo "Unknown module: $m (valid: quota-guard, shutdown-telegram, all)" >&2
      exit 1
      ;;
  esac
done

mkdir -p "${PLUGIN_DIR}/hooks"
cp "${REPO_ROOT}/plugin.json" "${PLUGIN_DIR}/plugin.json"

HOOKS_JSON="{"
SEP=""

if [ "$USE_QUOTA" -eq 1 ]; then
  cp "${REPO_ROOT}/hooks/quota_guard_hook.py" "${PLUGIN_DIR}/hooks/quota_guard_hook.py"
  chmod +x "${PLUGIN_DIR}/hooks/quota_guard_hook.py"
  HOOKS_JSON+="${SEP}\"quota-guard\":{\"PreInvocation\":[{\"type\":\"command\",\"command\":\"\\\"${PY_BIN}\\\" hooks/quota_guard_hook.py\",\"timeout\":12}]}"
  SEP=","
  echo "  [+] Enabled: quota-guard"
fi

if [ "$USE_SHUTDOWN" -eq 1 ]; then
  cp "${REPO_ROOT}/hooks/shutdown_telegram_hook.py" "${PLUGIN_DIR}/hooks/shutdown_telegram_hook.py"
  cp "${REPO_ROOT}/hooks/shutdown_telegram_config.example.json" "${PLUGIN_DIR}/hooks/shutdown_telegram_config.example.json"
  chmod +x "${PLUGIN_DIR}/hooks/shutdown_telegram_hook.py"
  HOOKS_JSON+="${SEP}\"shutdown-telegram\":{\"PreToolUse\":[{\"matcher\":\"run_command\",\"hooks\":[{\"type\":\"command\",\"command\":\"\\\"${PY_BIN}\\\" hooks/shutdown_telegram_hook.py\",\"timeout\":15}]}],\"Stop\":[{\"type\":\"command\",\"command\":\"\\\"${PY_BIN}\\\" hooks/shutdown_telegram_hook.py\",\"timeout\":60}]}"
  echo "  [+] Enabled: shutdown-telegram"
fi

HOOKS_JSON+="}"

python3 -c "import json,sys; print(json.dumps(json.loads(sys.argv[1]), indent=2))" "$HOOKS_JSON" > "${PLUGIN_DIR}/hooks.json"

echo "Installed to ${PLUGIN_DIR}. Restart Antigravity to activate."
