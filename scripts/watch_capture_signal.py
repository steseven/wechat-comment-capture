#!/usr/bin/env python3
"""Watch capture_signal.json and emit deduplicated progress events.

This helper is designed for the AI/runtime layer to run in the background.
It prints one JSON object per meaningful update to stdout.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

# Force UTF-8 stdout on Windows (default is GBK which can't encode emoji)
if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

try:
    from skill_paths import SIGNAL_FILE as DEFAULT_SIGNAL_FILE, FINALIZE_STATE_FILE
except ImportError:
    SCRIPT_DIR = Path(__file__).resolve().parent
    DEFAULT_SIGNAL_FILE = SCRIPT_DIR.parent / "runtime" / "capture_signal.json"
    FINALIZE_STATE_FILE = SCRIPT_DIR.parent / "runtime" / "wechat_comment_capture_state.json"

REPLY_PROGRESS_FIELDS = (
    "reply_targets_done",
    "reply_targets_total",
    "current_reply_cid",
    "current_reply_fetched",
    "current_reply_target",
    "current_retry",
)


def load_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def event_key(payload: dict) -> tuple:
    """Dedup key — intentionally excludes timestamp so repeated writes of the
    same semantic state collapse into one event."""
    return (
        payload.get("status"),
        payload.get("phase"),
        None if payload.get("phase") == "capturing_replies" else payload.get("count"),
        payload.get("reply_targets_done"),
        payload.get("reply_targets_total"),
        payload.get("current_reply_cid"),
        payload.get("current_reply_fetched"),
        payload.get("current_reply_target"),
        payload.get("current_retry"),
        payload.get("comment_file"),
        payload.get("excel_file"),
        payload.get("report_context"),
        payload.get("report_html"),
        payload.get("excel_error"),
        payload.get("message") if payload.get("status") == "error" else None,
    )


def merge_reply_progress(payload: dict, cached_reply_progress: dict) -> dict:
    if payload.get("phase") != "capturing_replies":
        return dict(payload)

    merged = dict(payload)
    for field in REPLY_PROGRESS_FIELDS:
        if merged.get(field) is None and cached_reply_progress.get(field) is not None:
            merged[field] = cached_reply_progress[field]
    return merged


def cache_reply_progress(payload: dict, cached_reply_progress: dict) -> dict:
    if payload.get("phase") != "capturing_replies":
        return cached_reply_progress
    if payload.get("reply_targets_done") is None or payload.get("reply_targets_total") is None:
        return cached_reply_progress

    updated = dict(cached_reply_progress)
    for field in REPLY_PROGRESS_FIELDS:
        if payload.get(field) is not None:
            updated[field] = payload.get(field)
    return updated


def render_reply_progress(payload: dict) -> str:
    done = payload.get("reply_targets_done")
    total = payload.get("reply_targets_total")
    if done is None or total in (None, ""):
        return "🔄 正在补抓楼中楼，继续中..."

    details = []
    fetched = payload.get("current_reply_fetched")
    target = payload.get("current_reply_target")
    retry = payload.get("current_retry")

    if fetched is not None and target not in (None, "", 0):
        details.append(f"当前线程 {fetched}/{target}")
    if retry not in (None, "", 0):
        details.append(f"重试 {retry} 次")

    suffix = f"（{'，'.join(details)}）" if details else ""
    return f"🔄 正在补抓楼中楼：{done}/{total}{suffix}。"


def render_message(payload: dict) -> str | None:
    """Return a user-facing message, or None to suppress the event."""
    status = payload.get("status")
    phase = payload.get("phase")
    article = payload.get("article") or "这篇文章"
    count = payload.get("count") or 0
    total_hint = payload.get("total_hint") or 0

    if status == "started" and phase == "ready":
        return None
    if status == "started" and phase == "article_detected":
        if article and len(article) > 4 and article != "视频号":
            return f"✅ 已检测到文章《{article}》，正在抓取评论..."
        return "✅ 已检测到文章，正在抓取评论..."
    if status == "capturing" and phase == "capturing_top":
        if total_hint:
            return f"🔄 正在抓取一楼评论：已获取 {count} 条，目标约 {total_hint} 条。"
        return f"🔄 正在抓取一楼评论：已获取 {count} 条。"
    if phase == "capturing_replies":
        return render_reply_progress(payload)
    if status == "capturing" and phase == "generating_excel":
        if payload.get("excel_error"):
            return "⚠️ Excel 生成失败，但后续收尾会继续进行。"
        return "📄 正在生成 Excel 评论明细..."
    if status == "capturing" and phase == "finalizing":
        return "🔄 评论抓取已接近完成，正在做最终合并..."
    if phase == "merging_final_comments":
        return "📦 已拿到最终评论文件，正在整理最终结果..."
    if phase == "building_report_context":
        return "🧠 正在生成 report_context..."
    if phase == "building_html_report":
        return "🖼️ 正在生成 HTML 评论报告..."
    if phase == "final_artifacts_ready":
        return "📁 最终产物已准备完成，正在完成最后收尾..."
    if status == "done":
        final_count = payload.get("count") or 0
        artifacts = []
        if payload.get("excel_file"):
            artifacts.append("Excel")
        if payload.get("report_context"):
            artifacts.append("report_context")
        if payload.get("report_html"):
            artifacts.append("HTML")
        artifact_text = "、".join(artifacts) if artifacts else "最终产物"
        return f"🎉 完成！共获取 {final_count} 条评论，{artifact_text} 已准备好。"
    if status == "timeout" and phase == "watcher_timeout":
        return "⚠️ 监控超时退出，抓取可能仍在继续，请检查日志或状态文件。"
    if status == "timeout":
        return "⚠️ 等待最终结果超时，请确认是否从聊天记录重新打开了文章。"
    if status == "error":
        return f"⚠️ 抓取异常：{payload.get('message') or '未知错误'}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--signal", default=str(DEFAULT_SIGNAL_FILE))
    parser.add_argument("--state", default=str(FINALIZE_STATE_FILE))
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--heartbeat", type=int, default=60)
    parser.add_argument("--heartbeat-phase", default="capturing_replies")
    args = parser.parse_args()

    signal_path = Path(args.signal)
    state_path = Path(args.state)
    deadline = time.time() + args.timeout
    last_event = None
    last_heartbeat = 0.0
    last_visible_payload = None
    cached_reply_progress = {}

    while time.time() < deadline:
        raw_payload = load_json(signal_path)
        if raw_payload:
            payload = merge_reply_progress(dict(raw_payload), cached_reply_progress)
            cached_reply_progress = cache_reply_progress(payload, cached_reply_progress)
            rendered = render_message(payload)

            if rendered is None:
                last_event = event_key(payload)
                if payload.get("status") in {"done", "timeout", "error"}:
                    return 0
            else:
                payload["rendered_message"] = rendered
                key = event_key(payload)
                if key != last_event:
                    print(json.dumps(payload, ensure_ascii=False), flush=True)
                    last_event = key
                    last_heartbeat = time.time()
                    last_visible_payload = dict(payload)
                elif payload.get("phase") == args.heartbeat_phase and last_visible_payload is None:
                    last_visible_payload = dict(payload)

            if payload.get("status") in {"done", "timeout", "error"}:
                return 0

            now = time.time()
            if (
                args.heartbeat > 0
                and payload.get("phase") == args.heartbeat_phase
                and now - last_heartbeat >= args.heartbeat
            ):
                heartbeat_source = None
                if last_visible_payload and last_visible_payload.get("phase") == args.heartbeat_phase:
                    heartbeat_source = dict(last_visible_payload)
                elif rendered is not None:
                    heartbeat_source = dict(payload)
                if heartbeat_source:
                    heartbeat_source["kind"] = "heartbeat"
                    print(json.dumps(heartbeat_source, ensure_ascii=False), flush=True)
                    last_heartbeat = now

        state = load_json(state_path)
        if state and state.get("error") == "timeout":
            payload = {
                "status": "timeout",
                "phase": "waiting_final",
                "message": "capture timed out",
                "timestamp": time.time(),
                "rendered_message": "⚠️ 等待最终结果超时，请确认是否重新打开了文章。",
            }
            print(json.dumps(payload, ensure_ascii=False), flush=True)
            return 0

        time.sleep(3)

    payload = {
        "status": "timeout",
        "phase": "watcher_timeout",
        "message": "watcher timed out",
        "timestamp": time.time(),
        "rendered_message": "⚠️ 监控超时退出，抓取可能仍在继续，请检查日志或状态文件。",
    }
    print(json.dumps(payload, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
