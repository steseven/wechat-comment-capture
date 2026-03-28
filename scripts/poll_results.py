#!/usr/bin/env python3
"""
轮询共享 state 文件，等待 finalize_capture.py 产出最终结果。
用法:
  python3 poll_results.py [--state state.json] [--timeout 300]

输出:
  最终结果 JSON（stdout）
  进度摘要（stderr）

默认行为:
  仅作为前台 observer / compatibility wrapper；
  不再负责 build_report_context / build_report / cleanup / 写最终信号。
"""

import argparse
import json
import sys
import time
from pathlib import Path

try:
    from skill_paths import FINALIZE_STATE_FILE as DEFAULT_STATE_FILE
except ImportError:
    SCRIPT_DIR = Path(__file__).resolve().parent
    DEFAULT_STATE_FILE = SCRIPT_DIR.parent / "runtime" / "wechat_comment_capture_state.json"


def load_state(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", default=str(DEFAULT_STATE_FILE), help="共享收尾状态文件")
    parser.add_argument("--timeout", type=int, default=300, help="最长等待秒数")
    parser.add_argument("--since", type=float, default=0.0, help="兼容旧参数；当前仅记录日志")
    parser.add_argument("--service", default="Wi-Fi", help="兼容旧参数；observer 模式下不会使用")
    parser.add_argument("--no-cleanup", action="store_true", help="兼容旧参数；observer 模式下不会使用")
    parser.add_argument("--build-report", action="store_true", help="兼容旧参数；observer 模式下不会使用")
    parser.add_argument("--signal", default="", help="兼容旧参数；observer 模式下不会使用")
    parser.add_argument("--require-final", action="store_true", help="兼容旧参数；observer 模式下不会使用")
    args = parser.parse_args()

    state_path = Path(args.state)
    deadline = time.time() + args.timeout
    last_error = None

    print(f"[poll_results] 等待 finalize state: {state_path}", file=sys.stderr)
    if args.since:
        print(f"[poll_results] since={args.since}", file=sys.stderr)
    print(f"[poll_results] 超时: {args.timeout}s", file=sys.stderr)

    while time.time() < deadline:
        state = load_state(state_path)
        if not state:
            time.sleep(2)
            continue

        error = state.get("error")
        if error and error != last_error:
            print(f"[poll_results] 当前状态错误: {error}", file=sys.stderr)
            last_error = error

        if state.get("done") and state.get("result"):
            result = state["result"]
            summary = result.get("summary") or {}
            if summary:
                print(f"[poll_results] 一楼评论: {summary.get('top_level_comments', 0)}", file=sys.stderr)
                print(f"[poll_results] 楼中楼: {summary.get('nested_replies', 0)}", file=sys.stderr)
                print(f"[poll_results] 总计: {summary.get('total', 0)}", file=sys.stderr)
            if result.get("comment_file"):
                print(f"[poll_results] 评论文件: {result['comment_file']}", file=sys.stderr)
            if result.get("excel_file"):
                print(f"[poll_results] Excel: {result['excel_file']}", file=sys.stderr)
            report_context = result.get("report_context") or {}
            if isinstance(report_context, dict) and report_context.get("report_context"):
                print(f"[poll_results] report_context: {report_context['report_context']}", file=sys.stderr)
            report = result.get("report") or {}
            if isinstance(report, dict) and report.get("report_html"):
                print(f"[poll_results] HTML 报告: {report['report_html']}", file=sys.stderr)
            print(json.dumps(result, ensure_ascii=False))
            return 0

        if error == "timeout":
            print("[poll_results] 超时，未拿到最终 merged comments", file=sys.stderr)
            return 1
        if error and str(error).startswith("finalize_failed:"):
            print(f"[poll_results] 收尾失败: {error}", file=sys.stderr)
            return 1

        time.sleep(2)

    print("[poll_results] 前台等待超时，finalizer 可能仍在后台继续。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
