import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = REPO_ROOT / "hooks"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class TestQuotaGuardHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = load_module("quota_guard_hook", HOOKS_DIR / "quota_guard_hook.py")

    def test_pick_group_gemini_vs_claude(self):
        groups = [
            {"name": "Gemini Models", "description": "Gemini 3 / Neon", "buckets": []},
            {"name": "Claude / GPT Models", "description": "Claude Sonnet / GPT", "buckets": []},
        ]
        self.assertEqual(self.qg.pick_group(groups, "Gemini Neon (Medium)")["name"], "Gemini Models")
        self.assertEqual(self.qg.pick_group(groups, "claude-sonnet-4")["name"], "Claude / GPT Models")
        self.assertEqual(self.qg.pick_group(groups, "gpt-5")["name"], "Claude / GPT Models")
        self.assertEqual(self.qg.pick_group(groups, "auto")["name"], "Gemini Models")

    def test_extract_buckets_and_pct(self):
        group = {
            "buckets": [
                {"window": "5h", "remaining_fraction": 0.145, "reset_time": "2099-01-01T00:00:00Z"},
                {"window": "weekly", "remaining_fraction": 0.782, "reset_time": "2099-01-07T00:00:00Z"},
            ]
        }
        b5, bwk = self.qg.extract_buckets(group)
        self.assertEqual(self.qg.bucket_pct(b5), 14.5)
        self.assertEqual(self.qg.bucket_pct(bwk), 78.2)
        self.assertEqual(self.qg.bucket_pct(None), 100.0)

    def test_cli_handles_invalid_json_gracefully(self):
        proc = subprocess.run(
            [sys.executable, str(HOOKS_DIR / "quota_guard_hook.py")],
            input="{not valid json",
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout.strip()), {})


class TestShutdownTelegramHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = load_module("shutdown_telegram_hook", HOOKS_DIR / "shutdown_telegram_hook.py")

    def test_shutdown_pattern_detection(self):
        self.assertTrue(self.st.is_shutdown_command("shut" + "down /s /t 0"))
        self.assertTrue(self.st.is_shutdown_command("Stop-Computer -Force"))
        self.assertTrue(self.st.is_shutdown_command("systemctl poweroff"))
        self.assertFalse(self.st.is_shutdown_command("shut" + "down /a"))
        self.assertFalse(self.st.is_shutdown_command("echo hello"))

    def test_is_configured_checks_placeholder(self):
        self.assertFalse(self.st.is_configured({}))
        self.assertFalse(
            self.st.is_configured({"bot_token": "YOUR_TELEGRAM_BOT_TOKEN", "allowed_chat_ids": [123]})
        )
        self.assertTrue(self.st.is_configured({"bot_token": "123456:ABC", "allowed_chat_ids": [123]}))
        self.assertTrue(self.st.is_configured({"dry_run": True}))

    def test_sanitize_and_split_markdown(self):
        md = "# Title\n\n**Bold** and `code` and [Link](https://example.com)\n- Item 1\n- Item 2"
        clean = self.st.sanitize_telegram_text(md)
        self.assertIn("Title", clean)
        self.assertIn("Bold and code and Link (https://example.com)", clean)
        self.assertIn("• Item 1", clean)
        self.assertNotIn("**", clean)

        long_text = ("word " * 1000).strip()
        chunks = self.st.split_message(long_text, limit=500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 500 for c in chunks))

    def test_unconfigured_pre_tool_use_allows(self):
        env = {k: v for k, v in os.environ.items() if k not in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "AGY_SHUTDOWN_DRY_RUN")}
        with tempfile.TemporaryDirectory() as td:
            env["AGY_SHUTDOWN_CONFIG"] = str(Path(td) / "nonexistent.json")
            payload = json.dumps({
                "hookEventName": "PreToolUse",
                "conversationId": "ci-unconf",
                "toolCall": {"args": {"CommandLine": "shut" + "down /s /t 0"}},
            })
            proc = subprocess.run(
                [sys.executable, str(HOOKS_DIR / "shutdown_telegram_hook.py")],
                input=payload,
                text=True,
                capture_output=True,
                env=env,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout.strip())["decision"], "allow")

    def test_configured_dry_run_pre_tool_use_and_stop(self):
        env = dict(os.environ, AGY_SHUTDOWN_DRY_RUN="1")
        conv_id = "ci-dryrun-test"
        with tempfile.TemporaryDirectory() as td:
            env["AGY_SHUTDOWN_CONFIG"] = str(Path(td) / "nonexistent.json")
            transcript = Path(td) / "transcript.jsonl"
            transcript.write_text(
                json.dumps({"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "All tasks done."}) + "\n",
                encoding="utf-8",
            )
            pre_payload = json.dumps({
                "hookEventName": "PreToolUse",
                "conversationId": conv_id,
                "toolCall": {"args": {"CommandLine": "shut" + "down /s /t 0"}},
            })
            proc1 = subprocess.run(
                [sys.executable, str(HOOKS_DIR / "shutdown_telegram_hook.py")],
                input=pre_payload,
                text=True,
                capture_output=True,
                env=env,
                timeout=10,
            )
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(json.loads(proc1.stdout.strip())["decision"], "deny")

            marker = Path(self.st.marker_path(conv_id))
            self.assertTrue(marker.exists())

            stop_payload = json.dumps({
                "hookEventName": "Stop",
                "conversationId": conv_id,
                "terminationReason": "COMPLETE",
                "transcriptPath": str(transcript),
            })
            proc2 = subprocess.run(
                [sys.executable, str(HOOKS_DIR / "shutdown_telegram_hook.py")],
                input=stop_payload,
                text=True,
                capture_output=True,
                env=env,
                timeout=10,
            )
            self.assertEqual(proc2.returncode, 0)
            self.assertFalse(marker.exists())


class TestManifests(unittest.TestCase):
    def test_json_files_valid(self):
        for rel in ("plugin.json", "hooks.json", "hooks/shutdown_telegram_config.example.json"):
            data = json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)


if __name__ == "__main__":
    unittest.main()
