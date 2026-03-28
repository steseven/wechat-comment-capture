# wechat-comment-capture

公众号文章评论抓取 skill。通过 mitmproxy + JS 注入抓取微信公众号文章正文、顶级评论和楼中楼，并在完整 one-shot 流程中继续生成：

- `comments_*.json`
- `comments_*.xlsx` / `comments_*.csv`
- `report_context_*.json`
- `comment_report_data_*.json`
- `comment_report_*.html`

适合用于 Claude / OpenClaw 工作流中的文章评论采集、整理和后续分析。

## Quick links

- Release：`v0.1.0`
- Skill guide：[`SKILL.md`](./SKILL.md)
- 架构说明：[`references/system_architecture.md`](./references/system_architecture.md)
- 输出物说明：[`references/output_artifacts.md`](./references/output_artifacts.md)
- Windows 说明：[`scripts/README_WINDOWS.md`](./scripts/README_WINDOWS.md)

## Install this skill

### 方式 1：直接下载 Release 包

从 GitHub Releases 下载：

- `wechat-comment-capture-public.zip`

解压后，把整个目录放到你的 skills 目录中，例如：

```text
~/.claude/skills/wechat-comment-capture/
```

或 OpenClaw / 你的工作区 skill 目录。

### 方式 2：直接克隆仓库

```bash
git clone https://github.com/steseven/wechat-comment-capture.git
```

然后把仓库目录放到你的 skills 搜索路径中。

## What this repository contains

- `SKILL.md`：给 Claude / OpenClaw 使用的 skill 指南
- `scripts/`：启动、收尾、通知、报告生成脚本
- `runtime/`：Windows upstream / mitmproxy 辅助脚本
- `references/`：架构和运行方式说明
- `assets/`：HTML 模板

## Important behavior

这个项目有 **两条入口**，用途不同：

| 入口 | 用途 | 自动通知 | 自动生成 `report_context` / HTML | 备注 |
|---|---|---:|---:|---|
| `scripts/run_capture_once.sh` | 完整闭环 | 是 | 是 | 推荐入口 |
| `scripts/run_capture_once.ps1` | Windows 包装入口 | 是 | 是 | 当前仍依赖 Git Bash |
| `scripts/start_capture.sh` | 仅抓取 / 调试 | 否 | 否 | 只启动 capture，本身不负责收尾 |
| `scripts/start_capture.ps1` | Windows capture-only 包装 | 否 | 否 | 当前仍依赖 Git Bash |

如果只使用 `start_capture.sh` / `start_capture.ps1`，可能出现：

- 评论已经抓到
- 但没有自动生成 `report_context`
- 也没有自动生成 HTML

这是设计上的职责边界，不是正常 one-shot 路径下的预期行为。

## Requirements

### Common

- `mitmdump` 可执行
- Python 3.10+
- 目标机器已信任 mitmproxy CA 证书
- 微信桌面版 / 容器中的文章流量会走系统 HTTP/HTTPS 代理
- 若需要真实 `.xlsx` 导出，安装 `openpyxl`

可以通过安装依赖快速准备环境：

```bash
pip install -r requirements.txt
```

### Windows

- Windows 10 / 11
- 微信桌面版实际走系统代理
- 若使用完整 one-shot：需要 Git Bash（因为 `run_capture_once.ps1` 当前会调用 `run_capture_once.sh`）

## Quick start

### macOS / Git Bash

完整闭环：

```bash
bash skills/wechat-comment-capture/scripts/run_capture_once.sh
```

### Windows PowerShell

完整闭环包装入口：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/run_capture_once.ps1
```

仅启动 capture（调试用）：

```powershell
powershell -ExecutionPolicy Bypass -File skills/wechat-comment-capture/scripts/start_capture.ps1
```

## Notification config

仓库只提供示例配置：

- `notify_config.example.json`

如需自动通知：

1. 复制 `notify_config.example.json` 为 `notify_config.json`
2. 填入自己的目标配置
3. 再运行 one-shot 入口

## Local runtime config

运行期会在本地写入 `pipeline_config.json`，用于保存抓取过程中更新的 token / cookie / user-agent。

仓库只提供：

- `pipeline_config.example.json`

不要把真实 `pipeline_config.json` 提交到 GitHub。

## User action required

系统无法自动替用户打开文章。启动脚本后，需要让用户：

> 在微信中彻底关闭该文章窗口，然后从聊天记录重新点开。不要刷新旧页面，否则可能走缓存。

## Outputs

完整闭环结束后，通常会生成：

- `output/wechat_comments/comments_*.json`
- `output/wechat_comments/article_*.json`
- `output/wechat_comments/comments_*.xlsx` 或 `.csv`
- `output/wechat_comments/report_context_*.json`
- `output/wechat_comments/comment_report_data_*.json`
- `output/wechat_comments/comment_report_*.html`

## Runtime state files

- `runtime/capture_signal.json`：最新状态快照
- `runtime/wechat_comment_capture_state.json`：shared state / finalizer 结果
- `runtime/capture_events.jsonl`：watcher 事件流
- `output/wechat_comment_capture.log`：抓取日志

## Windows notes

补充说明见：

- [`scripts/README_WINDOWS.md`](./scripts/README_WINDOWS.md)
- [`references/system_architecture.md`](./references/system_architecture.md)

## Security / privacy notes

本仓库不包含真实通知目标、真实抓取结果或运行期状态文件。发布前应继续避免提交：

- `notify_config.json`
- `pipeline_config.json`
- `output/` 下的抓取产物
- `runtime/` 下的状态文件、日志、pid 文件

## License

MIT
