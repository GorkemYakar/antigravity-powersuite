# Antigravity PowerSuite

> Production-tested **lifecycle hooks & automation plugin** for **Google Antigravity** (App, IDE, and `agy` CLI).  
> Zero third-party Python dependencies (100% Python stdlib).

## What's Inside

### 1. Live Quota Guard (`hooks/quota_guard_hook.py`)
A `PreInvocation` hook that queries `agy usage --json` with **adaptive local caching** (~10–20 ms overhead) and injects live 5-hour & weekly quota awareness directly into the active agent:

- **Live Status Injection:** Automatically informs the model when quota changes by ≥5% or every 10 minutes — isolated per conversation and model group (Gemini vs. Claude/GPT).
- **5-Hour Limit Guard (`<= 15%`):** Gracefully instructs the agent to finish cleanly, write `CHECKPOINT.md`, and **automatically schedule a one-shot resume timer** for `reset_time + 5 min`.
- **Weekly Limit Guard (`< 2%`):** Gracefully pauses the project and writes `CHECKPOINT.md` without scheduling a timer.
- **Zero Hard-Termination Loops:** Debounced and non-blocking so you can always override it or ask quick follow-up questions.
- **Bilingual:** Set `QUOTA_GUARD_LANG=en` (default) or `QUOTA_GUARD_LANG=tr`.

### 2. Safe Shutdown-to-Telegram (`hooks/shutdown_telegram_hook.py`)
Ever asked an overnight agent to *"finish the task and shut down the PC"*, only for the PC to power off **before** the final summary was written or sent?

- **`PreToolUse` Interceptor:** Detects shutdown commands (`shutdown /s`, `Stop-Computer`, `shutdown -h`, `poweroff`), queues the shutdown marker, and temporarily denies premature execution so the model writes its full final report first.
- **`Stop` Hook Delivery:** The instant the turn completes, reads the **untruncated** final assistant message from `transcript_full.jsonl`, formats Markdown into clean Telegram plain text (auto-chunked), sends it directly to Telegram Bot API, optionally archives it to any webhook (`archive_urls`), and **then** shuts down cleanly.
- **Cancel-Safe:** Aborts shutdown automatically if the turn was canceled (`USER_CANCELED`). Includes `dry_run: true` for safe testing.

### 3. Autonomous Lazy-Graphify (`scripts/lazy-graphify.ps1` + `rules/AGENTS.md`)
An update-proof, self-healing PowerShell wrapper for `graphify` AST knowledge graphs:
- Zero-LLM-cost incremental code graph updates (`--code-only`) with automatic recovery from interrupted runs.
- Automatic fallback to `~/.graphify/global-graph.json` when working outside a workspace.
- Zero-cost bypass on folders with no source code.

---

## Quick Install

### Option A — Native Antigravity Plugin (Recommended)
```powershell
git clone https://github.com/GorkemYakar/antigravity-powersuite.git
cd antigravity-powersuite
.\install.ps1
```
This installs the plugin into `~/.gemini/config/plugins/antigravity-powersuite/`. Restart Antigravity to activate.

### Option B — Manual Copy
Copy the repository folder directly into:
- **Windows:** `%USERPROFILE%\.gemini\config\plugins\antigravity-powersuite\`
- **Linux / macOS:** `~/.gemini/config/plugins/antigravity-powersuite/`

---

## Configuration

### Quota Guard (Environment Variables)
| Variable | Default | Description |
| :--- | :---: | :--- |
| `QUOTA_GUARD_WARN_5H_PCT` | `15` | 5-hour remaining quota % threshold to checkpoint + schedule resume |
| `QUOTA_GUARD_WARN_WEEKLY_PCT` | `2` | Weekly remaining quota % threshold to gracefully pause |
| `QUOTA_GUARD_LANG` | `en` | Injected message language (`en` or `tr`) |
| `AGY_BIN` | *(auto)* | Custom path to `agy` binary |

### Shutdown-to-Telegram
1. Copy `hooks/shutdown_telegram_config.example.json` to `hooks/shutdown_telegram_config.json`.
2. Fill in your `bot_token` and `allowed_chat_ids`.
3. Test with `"dry_run": true` first, then set `"dry_run": false` when ready.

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

---

## License
MIT © 2026 Antigravity PowerSuite Contributors
