#!/usr/bin/env python3
"""Antigravity Global Shutdown + Telegram Final-Message Hook.

Lifecycle:
1. PreToolUse (matcher: "run_command"):
   - No-ops (`allow`) unless Telegram or webhook delivery is configured (prevents
     surprises when the user installed the plugin without configuring this hook).
   - Detects OS shutdown commands (`shutdown /s`, `shutdown -s`, `Stop-Computer`,
     `shutdown -h`, `systemctl poweroff`, `poweroff`).
   - Queues a shutdown marker in <TEMP>/agy_shutdown_pending_<convId>.json and denies
     immediate execution so the model writes its complete final summary first.
2. Stop (runs automatically when the turn finishes):
   - If a pending marker exists:
     - Aborts cleanly if `terminationReason == "USER_CANCELED"`.
     - Reads the untruncated final assistant message from `transcript_full.jsonl`
       (falling back to `transcript.jsonl`).
     - Sends the formatted message to Telegram Bot API (`sendMessage`).
     - Optionally POSTs a JSON archive to configured `archive_urls`.
     - Unless `dry_run` is true, triggers OS shutdown cleanly.

Configuration:
  Copy `shutdown_telegram_config.example.json` to `shutdown_telegram_config.json`
  (or point `AGY_SHUTDOWN_CONFIG` to a custom JSON file, or set `TELEGRAM_BOT_TOKEN`
  and `TELEGRAM_CHAT_ID` environment variables).
"""

import datetime
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG_PATH = os.environ.get(
    "AGY_SHUTDOWN_CONFIG",
    os.path.join(HOOK_DIR, "shutdown_telegram_config.json"),
)
MAX_CHUNK = 3900

SHUTDOWN_PATTERNS = [
    re.compile(r"(?i)\bshutdown(?:\.exe)?\b[^\r\n]*?(?:/s\b|-s\b|-h\b|--poweroff\b)"),
    re.compile(r"(?i)\bStop-Computer\b"),
    re.compile(r"(?i)\b(?:systemctl\s+poweroff|poweroff)\b"),
]
ABORT_PATTERNS = [
    re.compile(r"(?i)\bshutdown(?:\.exe)?\b[^\r\n]*?(?:/a\b|-a\b|-c\b)"),
]


def load_config() -> dict:
    if os.path.exists(DEFAULT_CONFIG_PATH):
        try:
            with open(DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def is_configured(cfg: dict) -> bool:
    token = (cfg.get("bot_token") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chats = cfg.get("allowed_chat_ids") or ([os.environ["TELEGRAM_CHAT_ID"]] if os.environ.get("TELEGRAM_CHAT_ID") else [])
    has_telegram = bool(token and token != "YOUR_TELEGRAM_BOT_TOKEN" and chats)
    has_webhook = bool(cfg.get("archive_urls"))
    has_dry_run = bool(cfg.get("dry_run")) or os.environ.get("AGY_SHUTDOWN_DRY_RUN") == "1"
    return has_telegram or has_webhook or has_dry_run


def marker_path(conversation_id: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", conversation_id or "default")
    return os.path.join(tempfile.gettempdir(), f"agy_shutdown_pending_{safe}.json")


def is_shutdown_command(cmd: str) -> bool:
    if not cmd:
        return False
    if any(p.search(cmd) for p in ABORT_PATTERNS):
        return False
    return any(p.search(cmd) for p in SHUTDOWN_PATTERNS)


def sanitize_telegram_text(text: str) -> str:
    """Convert raw Markdown syntax into readable plain text for Telegram."""
    if not text:
        return ""
    s = text.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"(?m)^[ \t]*```[^\n]*\n?", "", s)
    s = re.sub(r"!\[([^\]]*)\]\([^)\n]+\)", lambda m: m.group(1).strip(), s)

    def _replace_link(m: re.Match) -> str:
        clean_label = m.group(1).strip().strip("`*_ ")
        target = m.group(2).strip()
        if re.match(r"^https?://", target, re.IGNORECASE):
            if not clean_label or clean_label.rstrip("/") == target.rstrip("/"):
                return target
            return f"{clean_label} ({target})"
        if clean_label:
            return clean_label
        return os.path.basename(target.split("#")[0].split("?")[0]) or target

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _replace_link, s)
    s = re.sub(r"``([^`\n]+)``", r"\1", s)
    s = re.sub(r"`([^`\n]+)`", r"\1", s)
    for _ in range(3):
        prev = s
        s = re.sub(r"\*\*(?!\s)((?:(?!\*\*).)+?)(?<!\s)\*\*", r"\1", s)
        s = re.sub(r"(?<!\w)__(?!\s)((?:(?!__).)+?)(?<!\s)__(?!\w)", r"\1", s)
        s = re.sub(r"~~(?!\s)((?:(?!~~).)+?)(?<!\s)~~", r"\1", s)
        if s == prev:
            break
    s = re.sub(r"(?<!\w)\*(?!\s)([^*\n]+?)(?<!\s)\*(?!\w)", r"\1", s)
    s = re.sub(r"(?<!\w)_(?!\s)([^_\n]+?)(?<!\s)_(?!\w)", r"\1", s)

    out_lines: list[str] = []
    for line in s.split("\n"):
        if re.match(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$", line):
            continue
        if re.match(r"^\s*(?:[-*_]\s*){3,}$", line):
            out_lines.append("")
            continue
        line = re.sub(r"^\s*#{1,6}\s+(.+?)\s*#*$", r"\1", line)
        line = re.sub(r"^(\s*)>\s?", r"\1", line)
        if re.match(r"^\s*\|.+\|\s*$", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            line = " · ".join(c for c in cells if c)
        m_bullet = re.match(r"^(\s*)[-*+]\s+(.+)$", line)
        if m_bullet:
            indent = "  " if len(m_bullet.group(1)) >= 2 else ""
            line = f"{indent}• {m_bullet.group(2)}"
        out_lines.append(line.rstrip())

    return re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()


def split_message(text: str, limit: int = MAX_CHUNK) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 3:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 3:
            cut = remaining.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    return chunks


def extract_final_assistant_message(transcript_path: str) -> str:
    candidates: list[str] = []
    if transcript_path:
        parent = os.path.dirname(transcript_path)
        full_path = os.path.join(parent, "transcript_full.jsonl")
        if os.path.exists(full_path):
            candidates.append(full_path)
        if os.path.exists(transcript_path):
            candidates.append(transcript_path)

    for path in candidates:
        last_msg = ""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if (
                        obj.get("source") == "MODEL"
                        and obj.get("type") == "PLANNER_RESPONSE"
                        and isinstance(obj.get("content"), str)
                        and obj["content"].strip()
                    ):
                        last_msg = obj["content"].strip()
            if last_msg:
                return last_msg
        except Exception:
            continue
    return "(Final assistant message could not be read from transcript.)"


def send_telegram_direct(cfg: dict, header: str, body: str) -> bool:
    bot_token = (cfg.get("bot_token") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_ids = cfg.get("allowed_chat_ids") or []
    if not chat_ids and os.environ.get("TELEGRAM_CHAT_ID"):
        chat_ids = [os.environ["TELEGRAM_CHAT_ID"]]
    if not bot_token or bot_token == "YOUR_TELEGRAM_BOT_TOKEN" or not chat_ids:
        return False

    clean_body = sanitize_telegram_text(body)
    full_text = f"{header}\n\n{clean_body}".strip()
    chunks = split_message(full_text)
    all_ok = True
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    for chat_id in chat_ids:
        for idx, chunk in enumerate(chunks, start=1):
            label = f"({idx}/{len(chunks)})\n{chunk}" if len(chunks) > 1 else chunk
            sent = False
            for attempt in range(1, 4):
                try:
                    payload = json.dumps(
                        {"chat_id": chat_id, "text": label, "disable_web_page_preview": True}
                    ).encode("utf-8")
                    req = urllib.request.Request(
                        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
                    )
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        res = json.loads(resp.read().decode("utf-8"))
                        if res.get("ok"):
                            sent = True
                            break
                except Exception:
                    time.sleep(1.5 * attempt)
            if not sent:
                all_ok = False
    return all_ok


def archive_to_webhook(cfg: dict, payload_obj: dict) -> None:
    urls = cfg.get("archive_urls") or []
    if not urls:
        return
    secret = cfg.get("shared_secret", "")
    data = json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
    for url in urls:
        try:
            headers = {"Content-Type": "application/json"}
            if secret:
                headers["X-Bridge-Secret"] = secret
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=3):
                return
        except Exception:
            continue


def trigger_os_shutdown(delay: int) -> None:
    system = platform.system().lower()
    if system == "windows":
        subprocess.Popen(
            [
                "shutdown",
                "/s",
                "/t",
                str(delay),
                "/c",
                "Antigravity finished the task and delivered the final summary to Telegram.",
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    elif system == "linux":
        if shutil.which("systemctl"):
            subprocess.Popen(["systemctl", "poweroff"])
        else:
            subprocess.Popen(["shutdown", "-h", f"+{max(1, delay // 60)}"])
    elif system == "darwin":
        subprocess.Popen(["osascript", "-e", 'tell app "System Events" to shut down'])


def handle_pre_tool_use(event: dict) -> dict:
    cfg = load_config()
    if not is_configured(cfg):
        return {"decision": "allow"}

    tool_call = event.get("toolCall") or {}
    args = tool_call.get("args") or {}
    cmd = str(args.get("CommandLine") or args.get("command") or "")
    if not is_shutdown_command(cmd):
        return {"decision": "allow"}

    conv_id = str(event.get("conversationId") or "default")
    mpath = marker_path(conv_id)
    state = {
        "conversationId": conv_id,
        "command": cmd,
        "workspacePaths": event.get("workspacePaths") or [],
        "cwd": event.get("cwd") or "",
        "queuedAt": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    return {
        "decision": "deny",
        "reason": (
            "Shutdown command intercepted and queued by shutdown-telegram hook. "
            "Write your complete final summary to the user now without calling further tools and end the turn. "
            "As soon as the turn finishes, the Stop hook will deliver your untruncated final message to Telegram "
            "and then execute the shutdown."
        ),
    }


def handle_stop(event: dict) -> dict:
    conv_id = str(event.get("conversationId") or "default")
    mpath = marker_path(conv_id)
    if not os.path.exists(mpath):
        return {}

    try:
        with open(mpath, "r", encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}

    try:
        os.remove(mpath)
    except Exception:
        pass

    reason = str(event.get("terminationReason") or "")
    if reason == "USER_CANCELED":
        return {}

    cfg = load_config()
    transcript_path = str(event.get("transcriptPath") or "")
    final_msg = extract_final_assistant_message(transcript_path)

    host_label = cfg.get("host_label") or socket.gethostname()
    workspaces = event.get("workspacePaths") or state.get("workspacePaths") or []
    ws_label = ", ".join(workspaces) if workspaces else (event.get("cwd") or "General chat")
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = f"[{host_label} — Shutdown Report]\n{ts}\n{ws_label}"

    tg_ok = send_telegram_direct(cfg, header, final_msg)

    archive_to_webhook(
        cfg,
        {
            "host": host_label,
            "conversation_id": conv_id,
            "workspace": ws_label,
            "timestamp": ts,
            "telegram_sent": tg_ok,
            "message": final_msg,
        },
    )

    dry_run = bool(cfg.get("dry_run", False)) or os.environ.get("AGY_SHUTDOWN_DRY_RUN") == "1"
    if not dry_run:
        delay = int(cfg.get("shutdown_delay_seconds", 5))
        trigger_os_shutdown(delay)

    return {}


def main():
    try:
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    try:
        raw = sys.stdin.read()
        event = json.loads(raw) if raw.strip() else {}
    except Exception:
        print("{}")
        return

    hook_name = event.get("hookEventName") or ""
    if hook_name == "PreToolUse":
        out = handle_pre_tool_use(event)
    elif hook_name == "Stop":
        out = handle_stop(event)
    else:
        out = {}

    print(json.dumps(out, ensure_ascii=True))


if __name__ == "__main__":
    main()
