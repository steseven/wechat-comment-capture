# Windows Notes

## Current support status

Windows 支持两类入口：

- **完整闭环**：`scripts/run_capture_once.ps1`
- **仅抓取 / 调试**：`scripts/start_capture.ps1`

注意：这两个 PowerShell 入口当前都只是包装器，底层仍调用对应的 `.sh` 脚本，因此 **完整闭环目前仍依赖 Git Bash**。

## Requirements

- Windows 10 / 11
- 微信桌面版实际走系统 HTTP/HTTPS 代理
- mitmproxy 已安装，或设置 `MITMDUMP_BIN`
- Python 3.10+
- 已信任 mitmproxy CA 证书
- 若需要真实 `.xlsx` 导出，安装 `openpyxl`

## Recommended entrypoints

### Full pipeline

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/run_capture_once.ps1
```

该入口会：

- 清理旧 watcher / notifier / finalizer 状态
- 调用 `run_capture_once.sh`
- 启动完整抓取、通知与收尾链路
- 自动生成 `report_context` / HTML（非 capture-only）

### Capture-only / debugging

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/start_capture.ps1
```

该入口只负责启动 capture，不会自动生成 HTML / `report_context`。

## Helper scripts

- `scripts/proxy_control.ps1` — 开关系统 HTTP/HTTPS 代理
- `runtime/detect_upstream.ps1` — 检测本地 VPN / HTTP 代理候选端口
- `runtime/restart_mitm.ps1` — 重启 mitmdump 并自动接入可验证的 upstream
- `runtime/launch_mitm.ps1` — 启动 mitmdump，但不杀旧进程

## Proxy behavior

如果微信桌面版没有实际走系统 HTTP/HTTPS 代理，则：

- capture 无法生效
- 但已有结果的 `report_context` / HTML 生成脚本仍可独立工作

## Quick commands

开启代理：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/proxy_control.ps1 on
```

关闭代理：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/proxy_control.ps1 off
```

查询代理状态：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/proxy_control.ps1 status
```
