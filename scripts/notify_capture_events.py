#!/usr/bin/env python3
"""Tail capture event JSONL and proactively send user-facing updates via OpenClaw CLI."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path


def load_event(line: str):
    try:
        return json.loads(line)
    except Exception:
        return None


def _find_openclaw() -> str:
    """Resolve the openclaw executable, preferring .cmd on Windows."""
    if platform.system() == "Windows":
        found = shutil.which("openclaw.cmd") or shutil.which("openclaw")
        return found or "openclaw.cmd"
    return shutil.which("openclaw") or "openclaw"


OPENCLAW_BIN = os.environ.get("OPENCLAW_BIN", _find_openclaw())


def send_message(channel: str, target: str, text: str, account: str = "") -> None:
    cmd = [OPENCLAW_BIN, "message", "send", "--channel", channel, "--message", text]
    if account:
        cmd.extend(["--account", account])
    if target:
        cmd.extend(["--target", target])
    subprocess.run(cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")


def semantic_key(event: dict) -> tuple:
    return (
        event.get("status"),
        event.get("phase"),
        None if event.get("phase") == "capturing_replies" else event.get("count"),
        event.get("reply_targets_done"),
        event.get("reply_targets_total"),
        event.get("current_reply_cid"),
        event.get("current_reply_fetched"),
        event.get("current_reply_target"),
        event.get("current_retry"),
        event.get("comment_file"),
        event.get("excel_file"),
        event.get("report_context"),
        event.get("report_html"),
        event.get("excel_error"),
        event.get("message") if event.get("status") == "error" else None,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    parser.add_argument("--channel", required=True)
    parser.add_argument("--account", default="")
    parser.add_argument("--target", required=True)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()

    events_path = Path(args.events)
    deadline = time.time() + args.timeout
    last_sent_semantic_key = None
    offset = 0

    while time.time() < deadline:
        if events_path.exists():
            with events_path.open("r", encoding="utf-8", errors="replace") as f:
                f.seek(offset)
                lines = f.readlines()
                offset = f.tell()
            for line in lines:
                event = load_event(line.strip())
                if not event:
                    continue
                text = event.get("rendered_message") or event.get("message")
                if not text:
                    continue
                key = semantic_key(event)
                if key == last_sent_semantic_key:
                    continue
                send_message(args.channel, args.target, text, args.account)
                last_sent_semantic_key = key
                if event.get("status") in {"done", "timeout", "error"}:
                    return 0
        time.sleep(3)

    send_message(args.channel, args.target, "⚠️ 抓取通知器超时退出，请检查当前抓取状态。", args.account)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
