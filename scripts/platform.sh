#!/bin/bash
# Cross-platform helpers for process and proxy management.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"

PLATFORM="unknown"
case "$(uname -s 2>/dev/null || echo unknown)" in
  Darwin*) PLATFORM="macos" ;;
  Linux*) PLATFORM="linux" ;;
  MINGW*|MSYS*|CYGWIN*) PLATFORM="windows" ;;
  *)
    if [[ -n "${OS:-}" && "$OS" == "Windows_NT" ]]; then
      PLATFORM="windows"
    fi
    ;;
esac

proxy_status() {
  if [[ "$PLATFORM" == "macos" ]]; then
    local service="${1:-Wi-Fi}"
    /usr/sbin/networksetup -getwebproxy "$service"
    /usr/sbin/networksetup -getsecurewebproxy "$service"
  elif [[ "$PLATFORM" == "windows" ]]; then
    powershell -NoProfile -ExecutionPolicy Bypass -File "$SCRIPT_DIR/proxy_control.ps1" -Action status
  else
    echo "Unsupported platform for proxy status: $PLATFORM" >&2
    return 1
  fi
}

proxy_on() {
  local service="${1:-Wi-Fi}"
  local host="${2:-127.0.0.1}"
  local port="${3:-8090}"
  if [[ "$PLATFORM" == "macos" ]]; then
    /usr/sbin/networksetup -setwebproxy "$service" "$host" "$port"
    /usr/sbin/networksetup -setsecurewebproxy "$service" "$host" "$port"
    /usr/sbin/networksetup -setwebproxystate "$service" on
    /usr/sbin/networksetup -setsecurewebproxystate "$service" on
  elif [[ "$PLATFORM" == "windows" ]]; then
    powershell -NoProfile -ExecutionPolicy Bypass -File "$SCRIPT_DIR/proxy_control.ps1" -Action on -ProxyHost "$host" -Port "$port"
  else
    echo "Unsupported platform for proxy enable: $PLATFORM" >&2
    return 1
  fi
}

proxy_off() {
  local service="${1:-Wi-Fi}"
  if [[ "$PLATFORM" == "macos" ]]; then
    /usr/sbin/networksetup -setwebproxystate "$service" off
    /usr/sbin/networksetup -setsecurewebproxystate "$service" off
  elif [[ "$PLATFORM" == "windows" ]]; then
    powershell -NoProfile -ExecutionPolicy Bypass -File "$SCRIPT_DIR/proxy_control.ps1" -Action off
  else
    echo "Unsupported platform for proxy disable: $PLATFORM" >&2
    return 1
  fi
}

port_pids() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    /usr/sbin/lsof -ti:"$port" 2>/dev/null || true
  elif command -v powershell >/dev/null 2>&1; then
    powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess" 2>/dev/null || true
  else
    true
  fi
}

kill_pids() {
  if [[ $# -eq 0 ]]; then
    return 0
  fi
  if [[ "$PLATFORM" == "windows" ]]; then
    for pid in "$@"; do
      taskkill //PID "$pid" //F >/dev/null 2>&1 || true
    done
  else
    kill "$@" 2>/dev/null || true
  fi
}
