#!/usr/bin/env python3
"""Finalize a capture from saved state, even if the original shell session dies."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

PYTHON_BIN = sys.executable or "python"

try:
    from skill_paths import (
        OUTPUT_DIR as DEFAULT_DIR,
        PID_FILE,
        REPORT_SCRIPT,
        REPORT_CONTEXT_SCRIPT,
        IS_WINDOWS,
        IS_MACOS,
        SIGNAL_FILE as DEFAULT_SIGNAL_FILE,
    )
except ImportError:
    SCRIPT_DIR = Path(__file__).resolve().parent
    DEFAULT_DIR = SCRIPT_DIR.parent / "output" / "wechat_comments"
    PID_FILE = SCRIPT_DIR.parent / "runtime" / "wechat_comment_capture.pid"
    REPORT_SCRIPT = SCRIPT_DIR / "build_comment_report.py"
    REPORT_CONTEXT_SCRIPT = SCRIPT_DIR / "build_report_context.py"
    DEFAULT_SIGNAL_FILE = SCRIPT_DIR.parent / "runtime" / "capture_signal.json"
    IS_WINDOWS = False
    IS_MACOS = False


def run_command(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def is_final_comment_file(json_path: Path) -> bool:
    try:
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return False
        source = data.get("capture_source", "")
        api = data.get("api_response") if isinstance(data.get("api_response"), dict) else data
        return source == "merged" or bool(api.get("_merged"))
    except Exception:
        return False


def find_latest_json(directory: Path, since: float = 0.0, require_final: bool = False):
    candidates = []
    for f in directory.glob("comments_*.json"):
        mtime = f.stat().st_mtime
        if mtime <= since:
            continue
        if require_final and not is_final_comment_file(f):
            continue
        candidates.append((mtime, f))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def summarize(json_path: Path) -> dict:
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        api = data.get("api_response") if isinstance(data.get("api_response"), dict) else data
        comments = api.get("elected_comment") or api.get("comments") or []
    else:
        comments = data if isinstance(data, list) else []
    total_top = len(comments)
    total_replies = sum(len((c.get("reply_new") or {}).get("reply_list") or []) for c in comments if isinstance(c, dict))
    return {
        "file": str(json_path),
        "top_level_comments": total_top,
        "nested_replies": total_replies,
        "total": total_top + total_replies,
    }


def build_report(comment_path: Path, directory: Path):
    if not REPORT_SCRIPT.exists():
        return None, "报告脚本不存在，跳过 HTML 生成"
    result = run_command([
        PYTHON_BIN,
        str(REPORT_SCRIPT),
        "--comment",
        str(comment_path),
        "--out-dir",
        str(directory),
    ])
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "未知错误").strip()
        return None, f"HTML 报告生成失败: {detail}"
    try:
        return json.loads(result.stdout), None
    except json.JSONDecodeError:
        return None, f"HTML 报告输出无法解析: {(result.stdout or '').strip()}"


def build_report_context(comment_path: Path, directory: Path):
    if not REPORT_CONTEXT_SCRIPT.exists():
        return None, "report_context 脚本不存在，跳过 full-context 打包"
    result = run_command([
        PYTHON_BIN,
        str(REPORT_CONTEXT_SCRIPT),
        "--comment",
        str(comment_path),
        "--out-dir",
        str(directory),
    ])
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "未知错误").strip()
        return None, f"report_context 生成失败: {detail}"
    try:
        return json.loads(result.stdout), None
    except json.JSONDecodeError:
        return None, f"report_context 输出无法解析: {(result.stdout or '').strip()}"


def write_signal(signal_path: Path, status: str, **fields):
    payload = {"status": status, "timestamp": time.time()}
    payload.update(fields)
    signal_path.parent.mkdir(parents=True, exist_ok=True)
    signal_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def cleanup(service: str, port: str) -> list[str]:
    notes = []
    pid = PID_FILE.read_text(encoding="utf-8").strip() if PID_FILE.exists() else ""
    if pid:
        cmd = ["taskkill", "/PID", pid, "/F"] if IS_WINDOWS else ["kill", pid]
        result = run_command(cmd)
        if result.returncode == 0:
            notes.append(f"已停止 mitmproxy (PID: {pid})")
        else:
            notes.append(f"停止 mitmproxy 失败或进程已退出 (PID: {pid})")
        try:
            PID_FILE.unlink()
        except FileNotFoundError:
            pass

    if IS_MACOS:
        for flag in ("-setwebproxystate", "-setsecurewebproxystate"):
            run_command(["/usr/sbin/networksetup", flag, service, "off"])
        notes.append(f"已关闭 {service} 的 HTTP/HTTPS 代理")
    elif IS_WINDOWS:
        result = run_command(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).resolve().parent / "proxy_control.ps1"), "-Action", "off"])
        if result.returncode == 0:
            notes.append("已关闭 Windows 系统 HTTP/HTTPS 代理")
        else:
            notes.append("关闭 Windows 系统代理失败")
    else:
        notes.append("当前平台未实现自动恢复代理，请手动检查代理设置")
    return notes


def find_excel_file(comment_file: Path) -> str | None:
    candidate = comment_file.with_suffix(".xlsx")
    if candidate.exists():
        return str(candidate)
    return None


def artifact_paths(payload: dict) -> dict:
    result = {
        "comment_file": payload.get("comment_file"),
        "excel_file": payload.get("excel_file"),
        "report_context": None,
        "report_html": None,
        "report_data": None,
    }
    report_context = payload.get("report_context")
    if isinstance(report_context, dict):
        result["report_context"] = report_context.get("report_context")
    report = payload.get("report")
    if isinstance(report, dict):
        result["report_html"] = report.get("report_html")
        result["report_data"] = report.get("report_data")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", required=True)
    args = parser.parse_args()

    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    directory = Path(state.get("out_dir") or DEFAULT_DIR)
    since = float(state.get("since") or 0)
    deadline = time.time() + int(state.get("timeout") or 900)
    build_report_enabled = bool(state.get("build_report", True))
    capture_only = bool(state.get("capture_only", False))
    require_final = bool(state.get("require_final", True))
    service = state.get("service") or "Wi-Fi"
    port = str(state.get("port") or "8090")
    signal_path = Path(state.get("signal_file") or DEFAULT_SIGNAL_FILE)

    log_path = state_path.with_suffix(".log")

    def log(msg: str):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(msg + "\n")

    log(f"[finalize_capture] 等待结果 since={since}")
    while time.time() < deadline:
        result = find_latest_json(directory, since, require_final=require_final)
        if result:
            try:
                summary = summarize(result)
                payload = {
                    "comment_file": str(result),
                    "summary": summary,
                    "excel_file": state.get("excel_file") or find_excel_file(result),
                }
                log(f"[finalize_capture] 找到文件: {result.name}")

                write_signal(
                    signal_path,
                    "capturing",
                    phase="merging_final_comments",
                    article="",
                    count=summary["total"],
                    message="final comments detected",
                    is_final=False,
                    comment_file=str(result),
                    excel_file=payload.get("excel_file"),
                )

                write_signal(
                    signal_path,
                    "analyzing",
                    phase="building_report_context",
                    article="",
                    count=summary["total"],
                    message="building report_context",
                    is_final=False,
                    comment_file=str(result),
                    excel_file=payload.get("excel_file"),
                )
                report_context, rc_err = build_report_context(result, directory)
                if rc_err:
                    log(f"[finalize_capture] {rc_err}")
                elif report_context:
                    payload["report_context"] = report_context
                    report_context_path = report_context.get("report_context")
                    if report_context_path:
                        log(f"[finalize_capture] report_context: {report_context_path}")

                if build_report_enabled and not capture_only:
                    write_signal(
                        signal_path,
                        "analyzing",
                        phase="building_html_report",
                        article="",
                        count=summary["total"],
                        message="building HTML report",
                        is_final=False,
                        comment_file=str(result),
                        excel_file=payload.get("excel_file"),
                        report_context=(payload.get("report_context") or {}).get("report_context") if isinstance(payload.get("report_context"), dict) else None,
                    )
                    report, err = build_report(result, directory)
                    if err:
                        log(f"[finalize_capture] {err}")
                    elif report:
                        payload["report"] = report
                        report_html = report.get("report_html")
                        if report_html:
                            log(f"[finalize_capture] HTML 报告: {report_html}")

                paths = artifact_paths(payload)
                write_signal(
                    signal_path,
                    "analyzing",
                    phase="final_artifacts_ready",
                    article="",
                    count=summary["total"],
                    message="final artifacts ready",
                    is_final=False,
                    **paths,
                )
                write_signal(
                    signal_path,
                    "done",
                    phase="final",
                    article="",
                    count=summary["total"],
                    message="final comments captured",
                    is_final=True,
                    **paths,
                )
                if not state.get("no_cleanup", False):
                    for note in cleanup(service, port):
                        log(f"[finalize_capture] {note}")
                state["done"] = True
                state["result"] = payload
                state["result_paths"] = paths
                state["excel_file"] = paths.get("excel_file")
                state.pop("error", None)
                state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
                return 0
            except Exception as e:
                state["done"] = False
                state["error"] = f"finalize_failed: {e}"
                state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
                write_signal(signal_path, "error", phase="finalizing", article="", count=0, message=f"finalize failed: {e}", is_final=False)
                log(f"[finalize_capture] 处理结果失败: {e}")
                if not state.get("no_cleanup", False):
                    for note in cleanup(service, port):
                        log(f"[finalize_capture] {note}")
                return 1
        time.sleep(5)

    state["done"] = False
    state["error"] = "timeout"
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    write_signal(signal_path, "timeout", phase="waiting_final", article="", count=0, message="timeout waiting for final comments", is_final=False)
    log("[finalize_capture] 超时未找到结果")
    if not state.get("no_cleanup", False):
        for note in cleanup(service, port):
            log(f"[finalize_capture] {note}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
