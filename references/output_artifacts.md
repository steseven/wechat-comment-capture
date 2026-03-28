# Output artifacts

本仓库不附带真实抓取结果，但完整 one-shot 流程结束后，通常会生成以下产物。

## Files

- `comments_*.json` — 评论原始抓取结果，可能是阶段性保底结果，也可能是最终 merged 结果
- `article_*.json` — 文章元信息 / 正文抓取结果
- `comments_*.xlsx` 或 `comments_*.csv` — 评论明细导出
- `report_context_*.json` — full-context 分析输入
- `comment_report_data_*.json` — 面向展示的标准化摘要数据
- `comment_report_*.html` — 可直接打开的 HTML 简报

## Minimal structure examples

### `comments_*.json`

```json
{
  "comment_id": "article_xxx",
  "capture_time": "2026-03-28T12:34:56",
  "source_url": "https://mp.weixin.qq.com/s/...",
  "capture_source": "merged",
  "api_response": {
    "elected_comment": [
      {
        "content_id": "123",
        "nick_name": "评论者",
        "content": "顶级评论",
        "like_num": 12,
        "reply_new": {
          "reply_total_cnt": 2,
          "reply_list": [
            {
              "content_id": "456",
              "nick_name": "回复者",
              "content": "楼中楼内容",
              "like_num": 3,
              "reply_to_nick_name": "评论者"
            }
          ]
        }
      }
    ],
    "_merged": true
  }
}
```

### `report_context_*.json`

```json
{
  "article_file": "output/wechat_comments/article_xxx.json",
  "comment_file": "output/wechat_comments/comments_xxx.json",
  "article": {
    "title": "文章标题",
    "account_name": "公众号名",
    "publish_time": "2026-03-28 12:00:00",
    "url": "https://mp.weixin.qq.com/s/..."
  },
  "comment_tree": [
    {
      "id": "123",
      "author": "评论者",
      "content": "顶级评论",
      "children": [
        {
          "id": "456",
          "author": "回复者",
          "content": "楼中楼内容"
        }
      ]
    }
  ],
  "stats": {
    "top_level_comments": 1,
    "nested_replies": 1,
    "total": 2
  }
}
```

### `comment_report_data_*.json`

```json
{
  "normalized": {
    "article": {
      "title": "文章标题"
    },
    "comments": []
  },
  "selections": {
    "dim1": [],
    "dim2": [],
    "dim3": [],
    "dim4": [],
    "dim5": []
  },
  "summary": [
    "评论简报已生成。"
  ]
}
```

## Guidance

- 正式分析优先读取 `report_context_*.json`
- HTML / `comment_report_data_*.json` 更适合浏览和传播，不应替代 full-context 输入
- 若仅执行 capture-only 路径，可能只拿到 comments/article，而没有 `report_context` 与 HTML
