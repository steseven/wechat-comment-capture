# 微信公众号评论抓取系统架构

## Overview

系统由 5 个核心层组成：

1. **mitmproxy addon**：拦截文章 HTML 与评论接口流量，向页面注入 JS，并把抓到的数据写回本地
2. **capture runtime**：保存 JSON、Excel/CSV，并持续写入 `capture_signal.json`
3. **watcher**：把最新状态快照转成用户可读事件
4. **notifier**：把 watcher 事件发送到 OpenClaw / 飞书等消息通道
5. **finalizer**：等待最终 merged 评论、生成 `report_context` / HTML、写最终 shared state、cleanup

## Directory layout

相对 skill 根目录的主要文件：

| 文件 | 路径 | 作用 |
|---|---|---|
| 主入口 addon | `_mitm_comment_capture.py` | 以 importlib 方式加载 legacy addon，并统一 skill 路径 |
| 抓取逻辑 | `_mitm_comment_capture_legacy.py` | HTML 注入、评论抓取、楼中楼补抓、Excel 落盘 |
| 输出目录 | `output/wechat_comments/` | JSON / Excel / `report_context` / HTML |
| 日志文件 | `output/wechat_comment_capture.log` | 抓取日志 |
| 运行时状态 | `runtime/` | signal、state、事件流、pid 文件 |
| 本地抓取配置 | `pipeline_config.json` | 运行期保存 token / cookie / user-agent（不要公开提交） |

## Runtime data flow

```text
微信桌面版 / WebView
  │  HTTP/HTTPS（系统代理）
  ▼
mitmproxy :8090
  │  注入 JS / 拦截评论接口
  ▼
_mitm_comment_capture_legacy.py
  │  保存 comments/article/excel
  │  持续写 capture_signal.json
  ▼
watch_capture_signal.py
  │  渲染进度消息 / 去重 / heartbeat
  ▼
notify_capture_events.py
  │  发送到 OpenClaw / Feishu
  ▼
用户
```

收尾链路：

```text
最终 merged comments 文件出现
  ▼
finalize_capture.py
  │  生成 report_context
  │  生成 HTML / report_data
  │  写 shared state 与 terminal signal
  │  cleanup 代理与 mitmproxy
  ▼
poll_results.py
  │  仅以前台 observer 身份等待 shared state
  ▼
调用方 / CLI
```

## Entrypoint responsibilities

### `scripts/run_capture_once.sh`

完整 one-shot orchestrator，负责：

- 清理旧 watcher / notifier / finalizer pid 和 stale state
- 启动 `start_capture.sh`
- 切换系统代理
- 初始化 `wechat_comment_capture_state.json` 与 `capture_signal.json`
- 启动 finalizer / watcher / notifier
- 等待 `poll_results.py` 观察 shared state 完成

### `scripts/run_capture_once.ps1`

Windows 顶层包装入口，负责：

- 清理 Windows 上的 stale state 与 pid 文件
- 调用 `run_capture_once.sh`
- 当前仍依赖 Git Bash，不是完全纯 PowerShell 闭环

### `scripts/start_capture.sh`

capture-only 入口，只负责：

- 启动 mitmproxy
- 记录 mitmproxy pid
- 提示用户手动重新打开文章

该入口 **不会** 自动启动 watcher / notifier / finalizer，也不保证自动生成 HTML / `report_context`。

## Capture phases

`capture_signal.json` 是最新状态快照，主要阶段如下：

| status | phase | 含义 |
|---|---|---|
| `started` | `ready` | 运行时已初始化，等待打开文章 |
| `started` | `article_detected` | 已识别到文章正文 |
| `capturing` | `capturing_top` | 正在抓取顶级评论 |
| `capturing` | `capturing_replies` | 正在补抓楼中楼 |
| `capturing` | `generating_excel` | 正在导出 Excel / CSV |
| `capturing` | `finalizing` | capture 接近完成，等待最终 merged 文件 |
| `capturing` | `merging_final_comments` | 已拿到最终评论文件，准备进入收尾 |
| `analyzing` | `building_report_context` | 正在生成 `report_context_*.json` |
| `analyzing` | `building_html_report` | 正在生成 HTML / report_data |
| `analyzing` | `final_artifacts_ready` | 最终产物已齐备，准备写 done |
| `done` | `final` | 完整闭环结束 |
| `timeout` | `waiting_final` | 最终 merged 评论等待超时 |
| `timeout` | `watcher_timeout` | watcher 自身超时退出 |
| `error` | `finalizing` | finalizer 失败 |

## Key runtime files

| 文件 | 作用 |
|---|---|
| `runtime/capture_signal.json` | 最新状态快照 |
| `runtime/wechat_comment_capture_state.json` | shared state / finalizer 结果 |
| `runtime/capture_events.jsonl` | watcher 输出的 JSONL 事件流 |
| `runtime/wechat_comment_capture_state.log` | finalizer 历史日志 |
| `output/wechat_comment_capture.log` | mitm / capture 日志 |

## Output artifacts

完整闭环正常结束后，可能得到：

- `comments_*.json`
- `article_*.json`
- `comments_*.xlsx` 或 `comments_*.csv`
- `report_context_*.json`
- `comment_report_data_*.json`
- `comment_report_*.html`

其中：

- `comments_*.json` 既可能是阶段性保底结果，也可能是最终 merged/final 结果
- `report_context_*.json` 是 full-context 分析输入
- `comment_report_data_*.json` / `comment_report_*.html` 是面向浏览的筛选展示产物

## Windows-specific helpers

`runtime/` 中保留了 Windows upstream / mitmproxy 辅助脚本：

- `detect_upstream.ps1` — 探测本地 VPN / HTTP 代理候选端口并做 CONNECT 验证
- `restart_mitm.ps1` — 重启 mitmdump，并根据 upstream 检测结果决定是否接入上游代理
- `launch_mitm.ps1` — 启动 mitmdump，但不杀旧进程

这些脚本是 Windows 运行时辅助工具，不等价于完整 one-shot pipeline。

## Known constraints

- 微信服务端可能限制 `elected_comment` 分页深度，最终可抓评论数不一定等于界面理论总数
- 楼中楼补抓依赖页面 JS / Vue 行为，微信更新后可能需要重新适配
- 仅走 `start_capture.sh` 时，可能出现“评论已抓到，但后续没人负责生成 HTML/report_context”
- Windows 完整闭环当前仍依赖 Git Bash
