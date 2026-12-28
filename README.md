# Antigravity PowerSuite

[![CI](https://github.com/GorkemYakar/antigravity-powersuite/actions/workflows/ci.yml/badge.svg)](https://github.com/GorkemYakar/antigravity-powersuite/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Modular lifecycle hooks and optional automation utilities for **Google Antigravity** (App, IDE, and `agy` CLI).  
All Python hooks use only the Python standard library (zero third-party pip dependencies).

## Modules

Every module is **independent and optional** — install only what you need.

| Module | What it does | Extra Requirements | OS Support |
| :--- | :--- | :--- | :--- |
| **`quota-guard`** | Reads `agy usage --json` with adaptive caching and injects live 5-hour & weekly quota status into the agent; triggers graceful `CHECKPOINT.md` pause + auto-resume timer on low quota. | `agy` CLI + Python 3.10+ | Windows, macOS, Linux |
| **`shutdown-telegram`** | Intercepts OS shutdown commands so the agent finishes writing its full final report first, delivers the untruncated report to Telegram, and then powers off. | Python 3.10+ + Telegram Bot token | Windows (native), Linux/macOS* |
| **`lazy-graphify`** *(optional)* | Resume-capable PowerShell wrapper around upstream **[Graphify](https://github.com/Graphify-Labs/graphify)** for automatic AST-only code graph updates. | Upstream `graphifyy` CLI + PowerShell | Windows |

*\*On Linux/macOS, `shutdown-telegram` uses `systemctl poweroff` / `osascript` and may require desktop session or sudoers permissions for unattended shutdown.*

---

## Installation

### Windows (PowerShell)
```powershell
git clone https://github.com/GorkemYakar/antigravity-powersuite.git
cd antigravity-powersuite

# Install only Quota Guard (default)
.\install.ps1

# Or pick specific modules
.\install.ps1 -Modules quota-guard,shutdown-telegram -WithTelegramConfig

# Or install all 3 modules (only if you also use Graphify)
.\install.ps1 -Modules all -WithTelegramConfig
```

### Linux / macOS
```bash
git clone https://github.com/GorkemYakar/antigravity-powersuite.git
cd antigravity-powersuite

# Install Quota Guard (default)
./install.sh

# Or Quota Guard + Shutdown-to-Telegram
./install.sh quota-guard shutdown-telegram
```

Both installers place the plugin under `~/.gemini/config/plugins/antigravity-powersuite/` and generate a clean `hooks.json` for only the modules you selected. Restart Antigravity after installing.

### Uninstall
- **Windows:** `.\uninstall.ps1` *(add `-KeepConfig` to back up your Telegram config)*
- **Linux / macOS:** `./uninstall.sh` *(add `--keep-config` to back up your Telegram config)*

---

## Module Guides

### 1. Quota Guard (`hooks/quota_guard_hook.py`)
Runs on `PreInvocation` and caches `agy usage --json` locally (180s normal, 60s caution, 30s low) so normal turns add ~10–20 ms.

- **Normal turns:** Injects a one-line quota summary when remaining quota shifts by ≥5% or every 10 minutes (tracked separately per conversation and model group: Gemini vs. Claude/GPT).
- **5-Hour limit (`<= 15%`):** Instructs the agent to finish the current step safely, write `CHECKPOINT.md`, and schedule a one-shot resume timer (`reset_time + 5 min`).
- **Weekly limit (`< 2%`):** Instructs the agent to pause safely and write `CHECKPOINT.md` without scheduling a timer.
- **Non-blocking:** Never hard-terminates a turn or blocks quick user follow-ups.

**Configuration (optional environment variables):**

| Variable | Default | Purpose |
| :--- | :---: | :--- |
| `QUOTA_GUARD_WARN_5H_PCT` | `15` | 5-hour remaining % threshold |
| `QUOTA_GUARD_WARN_WEEKLY_PCT` | `2` | Weekly remaining % threshold |
| `QUOTA_GUARD_LANG` | `en` | Injected message language (`en` or `tr`) |
| `AGY_BIN` | *(auto-detected)* | Custom path to `agy` binary |

---

### 2. Shutdown-to-Telegram (`hooks/shutdown_telegram_hook.py`)
Solves a common overnight-agent problem: asking an agent to *"finish the task and shut down the PC"* normally powers off the machine **before** the final summary is written or sent.

**How it works:**
1. **`PreToolUse` (`run_command`):** If the hook is configured and detects a shutdown command (`shutdown /s`, `Stop-Computer`, `systemctl poweroff`, etc.), it queues a marker file in `<TEMP>` and temporarily denies immediate execution so the agent finishes its final response.
2. **`Stop`:** Once the turn ends, it reads the untruncated final assistant message from `transcript_full.jsonl`, converts Markdown to clean plain text (auto-chunked at 3900 chars), sends it via Telegram Bot API, optionally POSTs a copy to `archive_urls`, and then shuts down the machine.
3. **Safety:** If the hook is not configured, it passes through untouched (`allow`). If you cancel the turn (`USER_CANCELED`), the queued shutdown is aborted automatically.

**Setup:**
1. Message `@BotFather` on Telegram → `/newbot` → copy your **Bot Token**.
2. Get your numeric **Chat ID** (e.g., via `@userinfobot` or sending a message to your bot and checking `https://api.telegram.org/bot<TOKEN>/getUpdates`).
3. Copy `hooks/shutdown_telegram_config.example.json` to `hooks/shutdown_telegram_config.json` (in `~/.gemini/config/plugins/antigravity-powersuite/hooks/`) and fill in your values:
   ```json
   {
     "bot_token": "YOUR_TELEGRAM_BOT_TOKEN",
     "allowed_chat_ids": [123456789],
     "host_label": "my-pc",
     "shutdown_delay_seconds": 5,
     "dry_run": true,
     "archive_urls": [],
     "shared_secret": ""
   }
   ```
4. Test with `"dry_run": true` first (sends the Telegram message without shutting down). Set `"dry_run": false` when ready.

---

### 3. Autonomous Lazy-Graphify (`scripts/lazy-graphify.ps1`) — *Optional*

**What is Graphify?**  
[Graphify](https://github.com/Graphify-Labs/graphify) is a separate, open-source tool by Graphify Labs that parses codebases (using Tree-sitter AST) and docs into a local, queryable knowledge graph so AI agents can inspect architecture and dependencies with far fewer tokens.

**What does this module add?**  
This repo does **not** bundle or modify Graphify itself. `scripts/lazy-graphify.ps1` is an optional Windows PowerShell wrapper that:
- Skips directories with no source code (zero-cost bypass).
- Automatically cleans up stale lock/chunk files after interrupted runs and resumes incrementally (`--code-only`, zero LLM cost).
- Falls back to `~/.graphify/global-graph.json` when working outside a workspace.
- Exits cleanly with `[GRAPHIFY_STATUS] NOT_INSTALLED` if Graphify is not installed (never installs packages behind your back).

**How to install upstream Graphify (if you want this module):**
```powershell
pip install graphifyy
# or: uv tool install graphifyy
```
*(If you don't use Graphify, simply omit `lazy-graphify` during install — the other two modules do not depend on it.)*

---

## Credits & Acknowledgements

- **[Graphify](https://github.com/Graphify-Labs/graphify)** ([graphify.com](https://graphify.com) · [Docs](https://docs.graphify.com) · PyPI: [`graphifyy`](https://pypi.org/project/graphifyy/)) — The open-source knowledge graph engine wrapped by our optional `lazy-graphify` module. All credit for Graphify's AST extraction, clustering, and query engine belongs to the Graphify authors.
- **Google Antigravity** — Lifecycle hooks (`PreInvocation`, `PreToolUse`, `Stop`) and native plugin architecture.

## Related Projects

- **[antigravity-telegram-suite](https://github.com/emreturkmencom/antigravity-telegram-suite)** — If you want full two-way Telegram remote control for Antigravity (live chat, model switching, screenshots, auto-accept) beyond our lightweight one-way shutdown report hook.

## License
MIT © 2026 GorkemYakar
