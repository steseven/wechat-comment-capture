#!/bin/bash
# Start the mitmproxy-based WeChat comment capture chain.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"
source "$SCRIPT_DIR/platform.sh"

ADDON_PATH="$WECHAT_COMMENT_ADDON_PATH"
PORT="${MITM_PORT:-8090}"
UPSTREAM="${MITM_UPSTREAM:-}"
SERVICE="${MITM_NETWORK_SERVICE:-Wi-Fi}"
STATE_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture.upstream"
PID_FILE="$WECHAT_COMMENT_STATE_DIR/wechat_comment_capture.pid"
MITMDUMP_BIN="${MITMDUMP_BIN:-/c/Program Files/mitmproxy/bin/mitmdump.exe}"

usage() {
  cat <<EOF
Usage: bash start_capture.sh [--port 8090] [--upstream http://127.0.0.1:4780] [--service Wi-Fi]
EOF
}

get_proxy_value() {
  local flag="$1"
  /usr/sbin/networksetup "$flag" "$SERVICE" 2>/dev/null || true
}

extract_field() {
  local name="$1"
  awk -F': ' -v key="$name" '$1 == key {print $2}'
}

detect_upstream() {
  local web_out secure_out enabled server port secure_enabled secure_server secure_port candidate

  web_out="$(get_proxy_value -getwebproxy)"
  secure_out="$(get_proxy_value -getsecurewebproxy)"

  enabled="$(printf '%s\n' "$web_out" | extract_field Enabled)"
  server="$(printf '%s\n' "$web_out" | extract_field Server)"
  port="$(printf '%s\n' "$web_out" | extract_field Port)"
  secure_enabled="$(printf '%s\n' "$secure_out" | extract_field Enabled)"
  secure_server="$(printf '%s\n' "$secure_out" | extract_field Server)"
  secure_port="$(printf '%s\n' "$secure_out" | extract_field Port)"

  if [[ "$enabled" == "Yes" && -n "$server" && -n "$port" && "$port" != "$PORT" ]]; then
    echo "http://$server:$port"
    return 0
  fi

  if [[ "$secure_enabled" == "Yes" && -n "$secure_server" && -n "$secure_port" && "$secure_port" != "$PORT" ]]; then
    echo "http://$secure_server:$secure_port"
    return 0
  fi

  if [[ -f "$STATE_FILE" ]]; then
    candidate="$(cat "$STATE_FILE" 2>/dev/null || true)"
    if [[ -n "$candidate" ]]; then
      echo "$candidate"
      return 0
    fi
  fi

  return 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --upstream) UPSTREAM="$2"; shift 2 ;;
    --service) SERVICE="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; usage >&2; exit 1 ;;
  esac
done

if [[ ! -f "$ADDON_PATH" ]]; then
  echo "[wechat-comment-capture] addon 不存在: $ADDON_PATH" >&2
  exit 1
fi

if [[ -z "$UPSTREAM" ]]; then
  if detected="$(detect_upstream)"; then
    UPSTREAM="$detected"
    echo "[wechat-comment-capture] 自动探测到上游代理: $UPSTREAM (service: $SERVICE)"
  else
    echo "[wechat-comment-capture] 未探测到可用上游代理，将直接连接外网。"
  fi
else
  echo "[wechat-comment-capture] 使用手动指定上游代理: $UPSTREAM"
fi

if [[ -n "$UPSTREAM" ]]; then
  printf '%s\n' "$UPSTREAM" > "$STATE_FILE"
fi

echo "[wechat-comment-capture] 检查端口 $PORT 是否已被占用..."
existing="$(port_pids "$PORT")"
if [[ -n "$existing" ]]; then
  echo "[wechat-comment-capture] 端口 $PORT 已被占用 (PID: $existing)，先停止..."
  kill_pids $existing
  sleep 1
fi

if [[ ! -x "$MITMDUMP_BIN" ]]; then
  echo "[wechat-comment-capture] mitmdump 不存在或不可执行: $MITMDUMP_BIN" >&2
  exit 1
fi

echo "[wechat-comment-capture] 启动 mitmproxy..."
echo "  addon: $ADDON_PATH"
echo "  port:  $PORT"
echo "  mitmdump: $MITMDUMP_BIN"
if [[ -n "$UPSTREAM" ]]; then
  echo "  upstream: $UPSTREAM"
  "$MITMDUMP_BIN" -p "$PORT" --mode "upstream:$UPSTREAM" --ssl-insecure --set http2=false -s "$ADDON_PATH" &
else
  echo "  upstream: <direct>"
  "$MITMDUMP_BIN" -p "$PORT" --ssl-insecure --set http2=false -s "$ADDON_PATH" &
fi

MITM_PID=$!
echo "[wechat-comment-capture] mitmproxy 已启动 (PID: $MITM_PID)"
echo "$MITM_PID" > "$PID_FILE"

echo ""
echo "现在请确认系统 HTTP/HTTPS 代理指向 127.0.0.1:$PORT，再从微信聊天记录重新打开目标公众号文章。"
echo "该入口只负责 capture，不会自动启动 watcher/notifier/finalizer，也不保证自动生成 HTML/report_context。"
echo "等待评论采集完成后，查看："
echo "  $WECHAT_COMMENT_OUTPUT_DIR"
echo ""
echo "停止代理: kill \$(cat \"$PID_FILE\")"
