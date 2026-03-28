from pathlib import Path
import os
import platform

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
WORKSPACE_DIR = SKILL_DIR.parent.parent
OUTPUT_DIR = Path(os.environ.get("WECHAT_COMMENT_OUTPUT_DIR", SKILL_DIR / "output" / "wechat_comments"))
LOG_DIR = Path(os.environ.get("WECHAT_COMMENT_LOG_DIR", SKILL_DIR / "output"))
STATE_DIR = Path(os.environ.get("WECHAT_COMMENT_STATE_DIR", SKILL_DIR / "runtime"))
IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"
ADDON_PATH = Path(os.environ.get("WECHAT_COMMENT_ADDON_PATH", SKILL_DIR / "_mitm_comment_capture.py"))
TEMPLATE_PATH = SKILL_DIR / "assets" / "comment_report_template.html"
REPORT_SCRIPT = SCRIPT_DIR / "build_comment_report.py"
REPORT_CONTEXT_SCRIPT = SCRIPT_DIR / "build_report_context.py"
PID_FILE = STATE_DIR / "wechat_comment_capture.pid"
UPSTREAM_STATE_FILE = STATE_DIR / "wechat_comment_capture.upstream"
FINALIZE_STATE_FILE = STATE_DIR / "wechat_comment_capture_state.json"
FINALIZE_PID_FILE = STATE_DIR / "wechat_comment_capture_finalize.pid"
FINALIZE_OUT_FILE = STATE_DIR / "wechat_comment_capture_finalize.out"
FINALIZE_ERR_FILE = STATE_DIR / "wechat_comment_capture_finalize.err"
WATCH_PID_FILE = STATE_DIR / "wechat_comment_capture_watch.pid"
WATCH_OUT_FILE = STATE_DIR / "capture_events.jsonl"
WATCH_ERR_FILE = STATE_DIR / "capture_events.err"
NOTIFY_PID_FILE = STATE_DIR / "wechat_comment_capture_notify.pid"
NOTIFY_OUT_FILE = STATE_DIR / "capture_notify.out"
NOTIFY_ERR_FILE = STATE_DIR / "capture_notify.err"
SIGNAL_FILE = STATE_DIR / "capture_signal.json"
LOG_FILE = LOG_DIR / "wechat_comment_capture.log"
CONFIG_PATH = SKILL_DIR / "pipeline_config.json"

for path in (OUTPUT_DIR, LOG_DIR, STATE_DIR):
    path.mkdir(parents=True, exist_ok=True)
