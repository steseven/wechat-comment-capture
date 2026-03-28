---
name: wechat-comment-capture
description: 当需要抓取微信公众号文章正文与评论数据（含楼中楼），并在抓取完成后生成 JSON、Excel/CSV、report_context 与 HTML 评论简报时，应使用此 skill。适用于 Claude/OpenClaw 工作流中的完整抓取闭环，也适用于手动排障时的 capture-only 模式。
---

# 微信公众号评论抓取 Skill

## Overview

使用基于 mitmproxy 的抓取链路拦截微信文章 WebView 流量，向页面注入 JS，自动抓取顶级评论与楼中楼，并在完整闭环中继续生成：

- `comments_*.json`
- `comments_*.xlsx` / `comments_*.csv`
- `report_context_*.json`
- `comment_report_*.html`
- `comment_report_data_*.json`

将此 skill 视为两条入口共用的一套能力：

- **完整 one-shot**：负责抓取、进度通知、收尾、HTML/report_context 生成
- **capture-only / 手动排障**：只负责抓取本体，不保证自动收尾

## When to use

在以下场景触发：

- 需要抓取某篇微信公众号文章的评论与楼中楼
- 需要在抓取完成后直接拿到 Excel、`report_context`、HTML 简报
- 需要排查 Windows/macOS 上的代理、mitmproxy、通知链路或收尾链路
- 需要基于 `report_context_*.json` 对评论做后续分析

## Preconditions

在执行前确认以下条件：

- 已安装 `mitmdump`
- 已安装 Python 3.10+
- 目标机器已信任 mitmproxy CA 证书
- 微信桌面版 / 容器中的文章流量实际会走系统 HTTP/HTTPS 代理
- 若需要真实 `.xlsx` 导出，已安装 `openpyxl`
- 若需要自动通知，已配置本地 `notify_config.json`

Windows 侧还需注意：

- `scripts/run_capture_once.ps1` 只是 PowerShell 包装入口，当前仍调用 `run_capture_once.sh`
- 因此 **Windows 完整 one-shot 仍需要 Git Bash**

## Choose the entrypoint

### Prefer full one-shot

优先使用以下入口完成完整闭环：

```bash
bash skills/wechat-comment-capture/scripts/run_capture_once.sh
```

或在 Windows 上使用包装入口：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/run_capture_once.ps1
```

该路径负责：

- 清理旧 watcher / notifier / finalizer 状态
- 启动 mitmproxy
- 切换系统代理
- 初始化 `capture_signal.json` 与 shared state
- 启动 watcher / notifier / finalizer
- 等待最终 merged 评论文件
- 生成 `report_context`、HTML、最终产物状态
- 自动 cleanup 代理与 mitmproxy（除非显式关闭 cleanup）

### Use capture-only only for debugging

仅在排障或手动拆步骤时使用：

```bash
bash skills/wechat-comment-capture/scripts/start_capture.sh
```

或：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/start_capture.ps1
```

此路径 **只负责 capture**，不会自动启动：

- watcher
- notifier
- finalizer
- HTML / `report_context` 收尾链路

不要把 `start_capture.sh` 视为完整流程入口。

## Configure notifications

自动通知是可选的，本地运行不强制依赖。

若需要自动通知：

1. 复制 `notify_config.example.json` 为 `notify_config.json`
2. 填入自己的消息通道配置
3. 再执行 one-shot 入口

`run_capture_once.sh` 会在 `notify_config.json` 存在时自动加载通知目标。

运行期还会在本地更新 `pipeline_config.json`，用于保存抓取所需的 token / cookie / user-agent。仓库只应分发 `pipeline_config.example.json`，不要提交真实 `pipeline_config.json`。

## Run the capture flow

### Step 1 — Start the full pipeline

优先启动 one-shot 入口，不要自行拼装 watcher/notifier/finalizer。

### Step 2 — Instruct the user to reopen the article

明确要求：

> 在微信中彻底关闭这篇文章窗口，然后从聊天记录重新点开。不要刷新旧页面，否则微信可能走缓存，不会发出新的请求。

### Step 3 — Let the pipeline finish

在 one-shot 模式下，让以下组件各司其职：

- `_mitm_comment_capture_legacy.py` / `_mitm_comment_capture.py`：抓取与落盘
- `watch_capture_signal.py`：把最新状态渲染为用户可读事件
- `notify_capture_events.py`：发送通知
- `finalize_capture.py`：等待最终 merged 评论、生成 `report_context`/HTML、cleanup
- `poll_results.py`：作为前台 observer 等待 shared state，不再与 finalizer 竞争收尾职责

## Progress and source of truth

优先使用这些文件判断进度：

- `runtime/capture_signal.json` — 最新状态快照
- `runtime/wechat_comment_capture_state.json` — 收尾状态
- `output/wechat_comment_capture.log` — 抓取日志
- `runtime/capture_events.jsonl` — watcher 事件流

当前主要阶段包括：

- `started / ready`
- `started / article_detected`
- `capturing / capturing_top`
- `capturing / capturing_replies`
- `capturing / generating_excel`
- `capturing / finalizing`
- `capturing / merging_final_comments`
- `analyzing / building_report_context`
- `analyzing / building_html_report`
- `analyzing / final_artifacts_ready`
- `done / final`
- `timeout / waiting_final`
- `timeout / watcher_timeout`
- `error / finalizing`

在 `capturing_replies` 阶段，优先读取：

- `reply_targets_done`
- `reply_targets_total`
- `current_reply_cid`
- `current_reply_fetched`
- `current_reply_target`
- `current_retry`

## Read the outputs

完整闭环正常结束后，优先读取：

1. `report_context_*.json`
2. `comment_report_*.html`
3. `comment_report_data_*.json`
4. `comments_*.json`
5. `article_*.json`
6. `comments_*.xlsx` / `comments_*.csv`

对正式分析任务，优先把 `report_context_*.json` 作为 full-context 输入，而不是仅依赖 HTML 报告里的筛选结果。

## Troubleshooting

### Capture succeeded but no HTML was produced

先确认调用的是否是 `start_capture.sh` / `start_capture.ps1`。这两条路径只做 capture，不负责启动 finalizer。

### Notifications did not arrive or duplicated

优先检查：

- 是否同时存在多套 watcher/notifier 进程
- `runtime/capture_events.jsonl` 是否正常追加事件
- `notify_config.json` 是否存在且配置正确
- 当前是否误用了 capture-only 路径

### Windows can start mitmproxy but full pipeline still fails

优先确认：

- 本机安装了 Git Bash
- `run_capture_once.ps1` 实际可找到 `bash`
- 微信桌面版确实走系统 HTTP/HTTPS 代理

### Watcher timeout vs capture timeout

区分两类超时：

- `watcher_timeout`：监控超时退出，抓取可能仍在继续
- `waiting_final` / state timeout：在给定窗口内未拿到最终 merged 评论

## Resources

按需读取以下文件：

- `references/system_architecture.md` — 架构与组件关系
- `scripts/README_WINDOWS.md` — Windows 注意事项
- `scripts/run_capture_once.sh` / `scripts/run_capture_once.ps1` — 完整入口
- `scripts/start_capture.sh` / `scripts/start_capture.ps1` — capture-only 入口
- `scripts/finalize_capture.py` — 收尾 owner
- `scripts/watch_capture_signal.py` — 进度渲染与 heartbeat
- `scripts/notify_capture_events.py` — 通知发送
- `scripts/build_report_context.py` — full-context 打包
- `scripts/build_comment_report.py` — HTML 与标准化报告生成
- `scripts/proxy_control.ps1` — Windows 代理切换
- `runtime/detect_upstream.ps1` / `runtime/restart_mitm.ps1` / `runtime/launch_mitm.ps1` — Windows upstream / mitmproxy 辅助脚本
