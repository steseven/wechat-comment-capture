#!/bin/bash
# One-shot capture wrapper: start proxy -> switch proxy -> wait for shared state.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"
source "$SCRIPT_DIR/platform.sh"

SERVICE="Wi-Fi"
TIMEOUT=900
PORT="${MITM_PORT:-8090}"
UPSTREAM="${MITM_UPSTREAM:-}"
NO_CLEANUP=0
CAPTURE_ONLY=0
NOTIFY_CHANNEL=""
NOTIFY_ACCOUNT=""
NOTIFY_TARGET=""
START_SCRIPT="$SCRIPT_DIR/start_capture.sh"
POLL_SCRIPT="$SCRIPT_DIR/poll_results.py"
FINALIZE_SCRIPT="$SCRIPT_DIR/finalize_capture.py"
WATCH_SCRIPT="$SCRIPT_DIR/watch_capture_signal.py"
NOTIFY_SCRIPT="$SCRIPT_DIR/notify_capture_events.py"
STATE_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture_state.json"
SIGNAL_FILE="$WECHAT_COMMENT_STATE_DIR/capture_signal.json"
WATCH_OUT_FILE="$WECHAT_COMMENT_STATE_DIR/capture_events.jsonl"
WATCH_ERR_FILE="$WECHAT_COMMENT_STATE_DIR/capture_events.err"
WATCH_PID_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture_watch.pid"
NOTIFY_OUT_FILE="$WECHAT_COMMENT_STATE_DIR/capture_notify.out"
NOTIFY_ERR_FILE="$WECHAT_COMMENT_STATE_DIR/capture_notify.err"
NOTIFY_PID_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture_notify.pid"
FINALIZE_OUT_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture_finalize.out"
FINALIZE_ERR_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture_finalize.err"
FINALIZE_PID_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture_finalize.pid"
SINCE_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_since.txt"

if [[ -z "${PYTHON_BIN:-}" ]]; then
  for candidate in \
    "/c/Users/$USERNAME/AppData/Local/Programs/Python/Python312/python.exe" \
    "/c/Users/$USERNAME/AppData/Local/Programs/Python/Python311/python.exe" \
    "/c/Users/$USERNAME/AppData/Local/Programs/Python/Python310/python.exe" \
    "$(which python3 2>/dev/null)" \
    "$(which python 2>/dev/null)"; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then
      PYTHON_BIN="$candidate"
      break
    fi
  done
fi
PYTHON_BIN="${PYTHON_BIN:-python}"

usage() {
  cat <<EOF
Usage: bash run_capture_once.sh [--service Wi-Fi] [--timeout 900] [--port 8090] [--upstream http://127.0.0.1:4780] [--no-cleanup] [--capture-only] [--notify-channel feishu] [--notify-account main] [--notify-target user:xxx]
EOF
}

to_win_path() {
  cygpath -w "$1"
}

kill_pid_file() {
  local pid_file="$1"
  if [[ -f "$pid_file" ]]; then
    local pid
    pid="$(tr -d '[:space:]' < "$pid_file" 2>/dev/null || true)"
    if [[ -n "$pid" ]]; then
      kill_pids "$pid"
    fi
    rm -f "$pid_file"
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --service) SERVICE="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --upstream) UPSTREAM="$2"; shift 2 ;;
    --notify-channel) NOTIFY_CHANNEL="$2"; shift 2 ;;
    --notify-account) NOTIFY_ACCOUNT="$2"; shift 2 ;;
    --notify-target) NOTIFY_TARGET="$2"; shift 2 ;;
    --no-cleanup) NO_CLEANUP=1; shift ;;
    --capture-only) CAPTURE_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage >&2; exit 1 ;;
  esac
done

NOTIFY_CONFIG="$SKILL_DIR/notify_config.json"
if [[ -z "$NOTIFY_CHANNEL" && -f "$NOTIFY_CONFIG" ]]; then
  _nc_win="$(to_win_path "$NOTIFY_CONFIG")"
  NOTIFY_CHANNEL="$("$PYTHON_BIN" -c "import json,sys; print(json.load(open(sys.argv[1],encoding='utf-8')).get('channel',''))" "$_nc_win" 2>/dev/null || true)"
  NOTIFY_ACCOUNT="$("$PYTHON_BIN" -c "import json,sys; print(json.load(open(sys.argv[1],encoding='utf-8')).get('account',''))" "$_nc_win" 2>/dev/null || true)"
  NOTIFY_TARGET="$("$PYTHON_BIN" -c "import json,sys; print(json.load(open(sys.argv[1],encoding='utf-8')).get('target',''))" "$_nc_win" 2>/dev/null || true)"
  if [[ -n "$NOTIFY_CHANNEL" ]]; then
    echo "[wechat-comment-capture] 已从 notify_config.json 加载通知配置: channel=$NOTIFY_CHANNEL target=$NOTIFY_TARGET"
  fi
fi

stale_pids="$(port_pids "$PORT")"
if [[ -n "$stale_pids" ]]; then
  kill_pids $stale_pids
  sleep 1
fi

kill_pid_file "$WATCH_PID_FILE"
kill_pid_file "$NOTIFY_PID_FILE"
kill_pid_file "$FINALIZE_PID_FILE"
rm -f "$SIGNAL_FILE" "$STATE_FILE" "$WATCH_OUT_FILE" "$WATCH_ERR_FILE" "$NOTIFY_OUT_FILE" "$NOTIFY_ERR_FILE" "$FINALIZE_OUT_FILE" "$FINALIZE_ERR_FILE" "$SINCE_FILE"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "[wechat-comment-capture] Python 不存在或不可执行: $PYTHON_BIN" >&2
  exit 1
fi

PYTHON_WIN="$(to_win_path "$PYTHON_BIN")"
POLL_SCRIPT_WIN="$(to_win_path "$POLL_SCRIPT")"
FINALIZE_SCRIPT_WIN="$(to_win_path "$FINALIZE_SCRIPT")"
WATCH_SCRIPT_WIN="$(to_win_path "$WATCH_SCRIPT")"
NOTIFY_SCRIPT_WIN="$(to_win_path "$NOTIFY_SCRIPT")"
STATE_FILE_WIN="$(to_win_path "$STATE_FILE")"
SIGNAL_FILE_WIN="$(to_win_path "$SIGNAL_FILE")"
WATCH_OUT_FILE_WIN="$(to_win_path "$WATCH_OUT_FILE")"
WATCH_ERR_FILE_WIN="$(to_win_path "$WATCH_ERR_FILE")"
WATCH_PID_FILE_WIN="$(to_win_path "$WATCH_PID_FILE")"
NOTIFY_OUT_FILE_WIN="$(to_win_path "$NOTIFY_OUT_FILE")"
NOTIFY_ERR_FILE_WIN="$(to_win_path "$NOTIFY_ERR_FILE")"
NOTIFY_PID_FILE_WIN="$(to_win_path "$NOTIFY_PID_FILE")"
FINALIZE_OUT_FILE_WIN="$(to_win_path "$FINALIZE_OUT_FILE")"
FINALIZE_ERR_FILE_WIN="$(to_win_path "$FINALIZE_ERR_FILE")"
FINALIZE_PID_FILE_WIN="$(to_win_path "$FINALIZE_PID_FILE")"
OUT_DIR_WIN="$(to_win_path "$WECHAT_COMMENT_OUTPUT_DIR")"

start_args=(--service "$SERVICE" --port "$PORT")
if [[ -n "$UPSTREAM" ]]; then
  start_args+=(--upstream "$UPSTREAM")
fi

bash "$START_SCRIPT" "${start_args[@]}"

sleep 3
mitm_check="$(port_pids "$PORT")"
if [[ -z "$mitm_check" ]]; then
  echo "[wechat-comment-capture] mitmproxy 启动失败（端口 $PORT 未被监听），请检查日志。" >&2
  exit 1
fi

proxy_on "$SERVICE" 127.0.0.1 "$PORT"

SINCE=$(date +%s)
echo "$SINCE" > "$SINCE_FILE"

echo "[wechat-comment-capture] 代理已切到 127.0.0.1:$PORT ($SERVICE)"
echo "[wechat-comment-capture] SINCE=$SINCE"
echo "[wechat-comment-capture] 输出目录: $WECHAT_COMMENT_OUTPUT_DIR"
echo "[wechat-comment-capture] 现在请让用户彻底关闭文章窗口，并从聊天记录重新打开。"

"$PYTHON_WIN" - <<PY
import json
from pathlib import Path
state = {
  "since": $SINCE,
  "timeout": $TIMEOUT,
  "service": "$SERVICE",
  "port": "$PORT",
  "out_dir": r"$OUT_DIR_WIN",
  "signal_file": r"$SIGNAL_FILE_WIN",
  "require_final": True,
  "build_report": ${CAPTURE_ONLY} == 0,
  "capture_only": ${CAPTURE_ONLY} == 1,
  "no_cleanup": ${NO_CLEANUP} == 1,
  "done": False,
}
signal = {
  "status": "started",
  "phase": "ready",
  "article": "",
  "count": 0,
  "message": "capture started; waiting for article open",
  "is_final": False,
  "timestamp": __import__('time').time(),
}
Path(r"$STATE_FILE_WIN").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
Path(r"$SIGNAL_FILE_WIN").write_text(json.dumps(signal, ensure_ascii=False, indent=2), encoding="utf-8")
PY

if [[ "$CAPTURE_ONLY" == "1" ]]; then
  echo "[wechat-comment-capture] capture-only 模式：不启动 watcher/notifier/finalizer，也不自动生成 HTML/report_context。"
  echo "[wechat-comment-capture] 该模式仅保留抓取本体，请在完成后手动检查输出目录。"
  echo "[wechat-comment-capture] 状态文件: $STATE_FILE"
  exit 0
fi

nohup "$PYTHON_WIN" "$FINALIZE_SCRIPT_WIN" --state "$STATE_FILE_WIN" >"$FINALIZE_OUT_FILE_WIN" 2>"$FINALIZE_ERR_FILE_WIN" &
disown $!
FINALIZE_PID=$!
echo "$FINALIZE_PID" > "$FINALIZE_PID_FILE"
echo "[wechat-comment-capture] finalizer 已启动 (PID: $FINALIZE_PID)"

nohup "$PYTHON_WIN" "$WATCH_SCRIPT_WIN" --signal "$SIGNAL_FILE_WIN" --state "$STATE_FILE_WIN" --timeout "$TIMEOUT" --heartbeat 60 >"$WATCH_OUT_FILE_WIN" 2>"$WATCH_ERR_FILE_WIN" &
disown $!
WATCH_PID=$!
echo "$WATCH_PID" > "$WATCH_PID_FILE"

echo "[wechat-comment-capture] watcher 已启动 (PID: $WATCH_PID)"

if [[ -n "$NOTIFY_CHANNEL" && -n "$NOTIFY_TARGET" ]]; then
  NOTIFY_ARGS=("$PYTHON_WIN" "$NOTIFY_SCRIPT_WIN" --events "$WATCH_OUT_FILE_WIN" --channel "$NOTIFY_CHANNEL" --target "$NOTIFY_TARGET" --timeout "$TIMEOUT")
  if [[ -n "$NOTIFY_ACCOUNT" ]]; then
    NOTIFY_ARGS+=(--account "$NOTIFY_ACCOUNT")
  fi
  nohup "${NOTIFY_ARGS[@]}" >"$NOTIFY_OUT_FILE_WIN" 2>"$NOTIFY_ERR_FILE_WIN" &
  disown $!
  NOTIFY_PID=$!
  echo "$NOTIFY_PID" > "$NOTIFY_PID_FILE"
  echo "[wechat-comment-capture] notifier 已启动 (PID: $NOTIFY_PID) -> $NOTIFY_CHANNEL $NOTIFY_TARGET"
fi

echo "[wechat-comment-capture] 状态文件: $STATE_FILE"
echo "[wechat-comment-capture] 事件流: $WATCH_OUT_FILE"

poll_args=(--state "$STATE_FILE" --timeout "$TIMEOUT" --since "$SINCE")

set +e
"$PYTHON_WIN" "$POLL_SCRIPT_WIN" "${poll_args[@]}"
rc=$?
set -e

if [[ $rc -ne 0 ]]; then
  echo "[wechat-comment-capture] 前台等待退出码: $rc；后台流程可能仍在继续。" >&2
  exit $rc
fi
