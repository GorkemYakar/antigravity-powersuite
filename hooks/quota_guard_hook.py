#!/usr/bin/env python3
"""Antigravity PreInvocation Quota Guard Hook.

Monitors the active model group's 5-hour and weekly remaining quota via `agy usage --json`
with adaptive local caching so normal calls add ~10-20ms overhead.

Behavior (graceful only — NEVER hard-terminates or injects errorMessage loops):
  - Weekly < QUOTA_GUARD_WARN_WEEKLY_PCT (default: 2):
      Gracefully pause the current project only (write CHECKPOINT.md, no timer).
  - 5-Hour <= QUOTA_GUARD_WARN_5H_PCT (default: 15) while Weekly >= 2:
      Gracefully pause the current project AND schedule a one-shot resume timer.

Environment variables:
  - AGY_BIN                     : Path to `agy` executable (auto-detected if omitted)
  - QUOTA_GUARD_WARN_5H_PCT     : 5-hour warning threshold % (default: 15)
  - QUOTA_GUARD_WARN_WEEKLY_PCT : Weekly warning threshold % (default: 2)
  - QUOTA_GUARD_LANG            : Message language: "en" (default) or "tr"
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def resolve_agy_bin() -> str | None:
    env_bin = os.environ.get("AGY_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    found = shutil.which("agy")
    if found:
        return found
    if os.name == "nt":
        win_default = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
        if win_default.exists():
            return str(win_default)
    else:
        for candidate in (Path.home() / ".local" / "bin" / "agy", Path("/usr/local/bin/agy")):
            if candidate.exists():
                return str(candidate)
    return None


WARN_5H_PCT = float(os.environ.get("QUOTA_GUARD_WARN_5H_PCT", "15"))
WARN_WEEKLY_PCT = float(os.environ.get("QUOTA_GUARD_WARN_WEEKLY_PCT", "2"))
LANG = os.environ.get("QUOTA_GUARD_LANG", "en").lower().strip()

# Adaptive cache TTL (seconds) based on active group's remaining quota
TTL_NORMAL = 180   # comfortable margin
TTL_CAUTION = 60   # approaching warning threshold
TTL_LOW = 30       # in warning zone

HOOK_DIR = Path(__file__).resolve().parent
CACHE_FILE = HOOK_DIR / ".quota_cache.json"

THIRD_PARTY_KEYWORDS = (
    "claude",
    "anthropic",
    "sonnet",
    "opus",
    "haiku",
    "gpt",
    "openai",
    "codex",
    "o1",
    "o3",
    "o4",
)
GEMINI_KEYWORDS = (
    "gemini",
    "neon",
    "carbon",
    "helium",
    "hydrogen",
    "orchestrator",
    "flash",
    "pro",
)


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=True))
    sys.stdout.flush()


def load_json(path: Path) -> dict:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def save_json(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def fetch_usage_live() -> dict | None:
    agy_bin = resolve_agy_bin()
    if not agy_bin:
        return None
    try:
        kwargs: dict = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": 10,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            kwargs["startupinfo"] = si

        proc = subprocess.run([agy_bin, "usage", "--json"], **kwargs)
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout)
        groups = data.get("command", {}).get("data", {}).get("groups", [])
        if not groups:
            return None
        return {"ts": time.time(), "groups": groups}
    except Exception:
        return None


def pick_group(groups: list[dict], model_name: str) -> dict | None:
    if not groups:
        return None
    m = (model_name or "").lower().strip()

    is_third_party = any(k in m for k in THIRD_PARTY_KEYWORDS)
    is_gemini = any(k in m for k in GEMINI_KEYWORDS)

    for g in groups:
        gname = (g.get("name") or "").lower()
        if is_third_party and ("claude" in gname or "gpt" in gname):
            return g
        if is_gemini and "gemini" in gname:
            return g

    if m and m != "auto":
        for g in groups:
            desc = (g.get("description") or "").lower()
            if m in desc:
                return g

    for g in groups:
        if "gemini" in (g.get("name") or "").lower():
            return g
    return groups[0]


def extract_buckets(group: dict) -> tuple[dict | None, dict | None]:
    b_5h = None
    b_weekly = None
    for b in group.get("buckets", []):
        w = (b.get("window") or "").lower()
        if w == "5h":
            b_5h = b
        elif w == "weekly":
            b_weekly = b
    return b_5h, b_weekly


def bucket_pct(bucket: dict | None) -> float:
    if not bucket:
        return 100.0
    frac = bucket.get("remaining_fraction")
    if isinstance(frac, (int, float)):
        return round(float(frac) * 100.0, 1)
    return 100.0


def get_usage_cached(model_name: str, force_refresh: bool = False) -> list[dict] | None:
    cache = load_json(CACHE_FILE)
    now = time.time()
    groups = cache.get("groups")
    ts = float(cache.get("ts", 0))

    if groups and not force_refresh:
        active = pick_group(groups, model_name)
        in_low = False
        in_caution = False
        if active:
            b_5h, b_wk = extract_buckets(active)
            p5 = bucket_pct(b_5h)
            pw = bucket_pct(b_wk)
            if p5 <= WARN_5H_PCT or pw < WARN_WEEKLY_PCT:
                in_low = True
            elif p5 <= WARN_5H_PCT * 2 or pw <= WARN_WEEKLY_PCT * 2.5:
                in_caution = True
        ttl = TTL_LOW if in_low else (TTL_CAUTION if in_caution else TTL_NORMAL)
        if (now - ts) < ttl:
            return groups

    fresh = fetch_usage_live()
    if fresh:
        save_json(CACHE_FILE, fresh)
        return fresh["groups"]

    if groups and (now - ts) < 900:
        return groups
    return None


def parse_reset_delta_seconds(reset_iso: str | None) -> int | None:
    if not reset_iso:
        return None
    try:
        dt = datetime.fromisoformat(reset_iso.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return int((dt - now).total_seconds())
    except Exception:
        return None


def format_reset(reset_iso: str | None) -> str:
    if not reset_iso:
        return "bilinmiyor" if LANG == "tr" else "unknown"
    try:
        dt = datetime.fromisoformat(reset_iso.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        delta_sec = int((dt - now).total_seconds())
        if delta_sec <= 0:
            return f"{reset_iso} ({'yenilenmek üzere' if LANG == 'tr' else 'resetting soon'})"
        days, rem = divmod(delta_sec, 86400)
        hours, rem = divmod(rem, 3600)
        mins = rem // 60
        parts = []
        if LANG == "tr":
            if days:
                parts.append(f"{days}g")
            if hours:
                parts.append(f"{hours}s")
            parts.append(f"{mins}dk")
            suffix = f"~{' '.join(parts)} sonra"
        else:
            if days:
                parts.append(f"{days}d")
            if hours:
                parts.append(f"{hours}h")
            parts.append(f"{mins}m")
            suffix = f"in ~{' '.join(parts)}"
        local_dt = dt.astimezone()
        return f"{local_dt.strftime('%Y-%m-%d %H:%M')} ({suffix})"
    except Exception:
        return reset_iso


def get_state_path(payload: dict) -> Path:
    art_dir = payload.get("artifactDirectoryPath")
    if art_dir:
        return Path(art_dir) / "scratch" / ".quota_guard_state.json"
    return HOOK_DIR / ".quota_guard_state.json"


def build_weekly_msg(group_name: str, pct_wk: float, reset_wk: str, reset_wk_iso: str, pct_5h: float, reset_5h: str) -> str:
    if LANG == "tr":
        return (
            f"[QUOTA GUARD - HAFTALIK LİMİT] Aktif model grubu ({group_name}) haftalık kotası "
            f"%{WARN_WEEKLY_PCT:g} eşiğinin altına düştü!\n"
            f"- Haftalık Kalan: %{pct_wk:g} (Yenilenme: {reset_wk} | ISO: {reset_wk_iso})\n"
            f"- 5 Saatlik Kalan: %{pct_5h:g} (Yenilenme: {reset_5h})\n"
            f"TALİMAT: Sadece mevcut projeyi güvenli noktada duraklat. Yeni alt göreve başlama, "
            f"yarım kalan dosya düzenlemesini bozuk bırakma, başlattığın geçici arka plan süreçlerini kapat, "
            f"kaldığın yeri `CHECKPOINT.md` dosyasına kaydet ve turu temizce bitir. "
            f"Zamanlayıcı (`schedule`) KURMA. "
            f"(Not: Kullanıcı son mesajında bu uyarıyı yok saymanı veya kısa bir soru/düzeltme istediyse isteği yerine getir.)"
        )
    return (
        f"[QUOTA GUARD - WEEKLY LIMIT] Active model group ({group_name}) weekly quota dropped "
        f"below {WARN_WEEKLY_PCT:g}%!\n"
        f"- Weekly Remaining: {pct_wk:g}% (Resets: {reset_wk} | ISO: {reset_wk_iso})\n"
        f"- 5-Hour Remaining: {pct_5h:g}% (Resets: {reset_5h})\n"
        f"INSTRUCTION: Gracefully pause the current project at a safe point. Do not start new subtasks, "
        f"leave no broken partial edits, stop temporary background processes you launched, save current "
        f"progress to `CHECKPOINT.md`, and end the turn cleanly. Do NOT schedule a timer. "
        f"(Note: If the user explicitly asked to ignore this warning or asked a quick question/fix, fulfill their request.)"
    )


def build_5h_msg(group_name: str, pct_5h: float, reset_5h: str, reset_5h_iso: str, pct_wk: float, reset_wk: str) -> str:
    delta_5h = parse_reset_delta_seconds(reset_5h_iso)
    if LANG == "tr":
        if delta_5h is not None and delta_5h > 0:
            resume_sec = max(300, delta_5h + 300)
            timer_hint = (
                f"ardından `schedule` aracı ile tek seferlik devam zamanlayıcısı kur "
                f"(`DurationSeconds={resume_sec}`, yenilenmeden +5 dk sonra; "
                f"Prompt: \"5 saatlik kota yenilendi. CHECKPOINT.md dosyasını okuyup kaldığın yerden devam et.\")"
            )
        else:
            timer_hint = "yenilenme saati biliniyorsa +5 dk sonrasına `schedule` aracı ile tek seferlik devam zamanlayıcısı kur"
        return (
            f"[QUOTA GUARD - 5 SAATLİK LİMİT] Aktif model grubu ({group_name}) 5 saatlik kotası "
            f"<= %{WARN_5H_PCT:g} eşiğine düştü!\n"
            f"- 5 Saatlik Kalan: %{pct_5h:g} (Yenilenme: {reset_5h} | ISO: {reset_5h_iso})\n"
            f"- Haftalık Kalan: %{pct_wk:g} (Yenilenme: {reset_wk})\n"
            f"TALİMAT: Mevcut projeyi güvenli noktada duraklat ve zamanlayıcı kur. Yeni alt göreve başlama, "
            f"yarım kalan dosya düzenlemesini bozuk bırakma, başlattığın geçici arka plan süreçlerini kapat, "
            f"kaldığın yeri `CHECKPOINT.md` dosyasına kaydet; {timer_hint} ve turu temizce bitir. "
            f"(Not: Kullanıcı son mesajında bu uyarıyı yok saymanı veya kısa bir soru/düzeltme istediyse isteği yerine getir.)"
        )
    if delta_5h is not None and delta_5h > 0:
        resume_sec = max(300, delta_5h + 300)
        timer_hint = (
            f"then schedule a one-shot resume timer with the `schedule` tool "
            f"(`DurationSeconds={resume_sec}`, reset + 5 min; "
            f"Prompt: \"5-hour quota has reset. Read CHECKPOINT.md and resume from where you left off.\")"
        )
    else:
        timer_hint = "if the reset time is known, schedule a one-shot resume timer for reset + 5 min using `schedule`"
    return (
        f"[QUOTA GUARD - 5-HOUR LIMIT] Active model group ({group_name}) 5-hour quota dropped "
        f"to <= {WARN_5H_PCT:g}%!\n"
        f"- 5-Hour Remaining: {pct_5h:g}% (Resets: {reset_5h} | ISO: {reset_5h_iso})\n"
        f"- Weekly Remaining: {pct_wk:g}% (Resets: {reset_wk})\n"
        f"INSTRUCTION: Gracefully pause the current project at a safe point and set a resume timer. "
        f"Do not start new subtasks, leave no broken partial edits, stop temporary background processes "
        f"you launched, save progress to `CHECKPOINT.md`; {timer_hint}, then end the turn cleanly. "
        f"(Note: If the user explicitly asked to ignore this warning or asked a quick question/fix, fulfill their request.)"
    )


def build_status_msg(group_name: str, pct_5h: float, reset_5h: str, pct_wk: float, reset_wk: str) -> str:
    if LANG == "tr":
        return (
            f"[Canlı Kota] {group_name} | 5 Saatlik: %{pct_5h:g} (Yenilenme: {reset_5h}) | "
            f"Haftalık: %{pct_wk:g} (Yenilenme: {reset_wk})"
        )
    return (
        f"[Live Quota] {group_name} | 5-Hour: {pct_5h:g}% (Resets: {reset_5h}) | "
        f"Weekly: {pct_wk:g}% (Resets: {reset_wk})"
    )


def main() -> None:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        emit({})
        return

    conv_id = str(payload.get("conversationId") or "default")
    model_name = str(payload.get("modelName") or "auto")
    invocation_num = int(payload.get("invocationNum", 0))

    groups = get_usage_cached(model_name)
    if not groups:
        emit({})
        return

    group = pick_group(groups, model_name)
    if not group:
        emit({})
        return

    b_5h, b_weekly = extract_buckets(group)
    pct_5h = bucket_pct(b_5h)
    pct_wk = bucket_pct(b_weekly)
    reset_5h_iso = (b_5h or {}).get("reset_time") or ""
    reset_wk_iso = (b_weekly or {}).get("reset_time") or ""
    reset_5h = format_reset(reset_5h_iso)
    reset_wk = format_reset(reset_wk_iso)
    group_name = group.get("name", "Model")

    state_key = f"{conv_id}::{group_name}"
    state_path = get_state_path(payload)
    all_state = load_json(state_path)
    st = all_state.get(state_key, {})
    now = time.time()

    hit_warn_wk = pct_wk < WARN_WEEKLY_PCT
    hit_warn_5h = pct_5h <= WARN_5H_PCT

    if hit_warn_wk or hit_warn_5h:
        limiting_type = "weekly" if hit_warn_wk else "5h"
        cur_pct = pct_wk if limiting_type == "weekly" else pct_5h

        last_warn_ts = float(st.get("last_warn_ts", 0))
        last_warn_bucket = st.get("last_warn_bucket")
        last_warn_pct = st.get("last_warn_pct")

        should_warn = False
        if last_warn_bucket != limiting_type:
            should_warn = True
        elif (
            invocation_num > 0
            and (now - last_warn_ts) >= 900
            and (last_warn_pct is None or (float(last_warn_pct) - cur_pct) >= 2.0)
        ):
            should_warn = True

        if should_warn:
            st["last_warn_ts"] = now
            st["last_warn_bucket"] = limiting_type
            st["last_warn_pct"] = cur_pct
            all_state[state_key] = st
            save_json(state_path, all_state)

            if limiting_type == "weekly":
                msg = build_weekly_msg(group_name, pct_wk, reset_wk, reset_wk_iso, pct_5h, reset_5h)
            else:
                msg = build_5h_msg(group_name, pct_5h, reset_5h, reset_5h_iso, pct_wk, reset_wk)

            emit({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]})
            return

        emit({})
        return

    if st.get("last_warn_bucket"):
        st.pop("last_warn_bucket", None)
        st.pop("last_warn_ts", None)
        st.pop("last_warn_pct", None)

    if invocation_num == 0:
        last_info_ts = float(st.get("last_info_ts", 0))
        last_5h = st.get("last_info_5h")
        last_wk = st.get("last_info_wk")
        changed = (
            last_5h is None
            or abs(float(last_5h) - pct_5h) >= 5.0
            or abs(float(last_wk) - pct_wk) >= 5.0
            or (now - last_info_ts) >= 600
        )
        if changed:
            st["last_info_ts"] = now
            st["last_info_5h"] = pct_5h
            st["last_info_wk"] = pct_wk
            all_state[state_key] = st
            save_json(state_path, all_state)

            msg = build_status_msg(group_name, pct_5h, reset_5h, pct_wk, reset_wk)
            emit({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]})
            return

    all_state[state_key] = st
    save_json(state_path, all_state)
    emit({})


if __name__ == "__main__":
    main()
