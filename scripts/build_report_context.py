#!/usr/bin/env python3
"""
Build a full-fidelity report context from captured article/comment JSON files.

Principles:
- Preserve complete captured article fields and complete comment JSON
- Add structured comment tree for model consumption
- Do not filter by likes, quality, or dimensions
- Remain compatible with the existing one-click HTML brief flow
"""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    from skill_paths import OUTPUT_DIR as DEFAULT_DIR
except ImportError:
    SCRIPT_DIR = Path(__file__).resolve().parent
    DEFAULT_DIR = SCRIPT_DIR.parent / "output" / "wechat_comments"

FILE_RE = re.compile(r"^(comments|article)_(.+?)_(\d{8}_\d{6})\.json$")
TAG_RE = re.compile(r"<[^>]+>")
ARTICLE_TEXT_KEYS = [
    "content_text",
    "plain_text",
    "article_text",
    "text",
    "content_html",
    "content",
    "html",
    "summary",
    "description",
]


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalize_string(value):
    if value in (None, "", [], {}):
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return str(value)


def strip_html(text):
    if not isinstance(text, str):
        return ""
    return " ".join(TAG_RE.sub(" ", text).split())


def parse_capture_name(path: Path) -> dict:
    match = FILE_RE.match(path.name)
    if not match:
        return {}
    kind, capture_id, stamp = match.groups()
    return {
        "kind": kind,
        "capture_id": capture_id,
        "stamp": stamp,
    }


def extract_comments(comment_data):
    if isinstance(comment_data, list):
        return comment_data
    if not isinstance(comment_data, dict):
        return []
    api = comment_data.get("api_response") if isinstance(comment_data.get("api_response"), dict) else comment_data
    comments = api.get("elected_comment") or api.get("comments") or []
    return comments if isinstance(comments, list) else []


def unwrap_article(article_data):
    if isinstance(article_data, dict) and isinstance(article_data.get("article"), dict):
        return article_data["article"]
    return article_data if isinstance(article_data, dict) else {}


def first_value(sources, keys):
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in keys:
            value = source.get(key)
            normalized = normalize_string(value)
            if normalized is not None:
                return normalized
    return None


def format_time(value):
    if value in (None, "", [], {}):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")
        except (OverflowError, OSError, ValueError):
            return str(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if stripped.isdigit() and len(stripped) >= 10:
            try:
                return datetime.fromtimestamp(int(stripped[:10])).strftime("%Y-%m-%d %H:%M:%S")
            except (OverflowError, OSError, ValueError):
                return stripped
        return stripped
    return str(value)


def extract_article_metadata(article_data, comment_data):
    article = unwrap_article(article_data)
    sources = [article]
    if isinstance(article_data, dict) and article_data is not article:
        sources.append(article_data)
    if isinstance(comment_data, dict):
        sources.append(comment_data)

    raw_body = first_value(sources, ARTICLE_TEXT_KEYS)
    cleaned_body = strip_html(raw_body) if raw_body else ""

    return {
        "title": first_value(sources, ["title", "msg_title", "article_title"]),
        "author": first_value(sources, ["author", "account_name", "biz_name", "nickname", "nick_name"]),
        "account_name": first_value(sources, ["account_name", "author", "biz_name", "nickname"]),
        "publish_time": format_time(first_value(sources, ["publish_time", "publish_ts", "publish_date"])),
        "url": first_value(sources, ["article_url", "url", "link", "msg_link", "source_url"]),
        "body_char_count": len(cleaned_body),
        "body_available": len(cleaned_body) >= 80,
    }


def collect_article_text_fields(article_data, comment_data):
    article = unwrap_article(article_data)
    sources = [article]
    if isinstance(article_data, dict) and article_data is not article:
        sources.append(article_data)
    if isinstance(comment_data, dict):
        sources.append(comment_data)

    fields = {}
    for key in ARTICLE_TEXT_KEYS:
        for source in sources:
            if not isinstance(source, dict):
                continue
            value = source.get(key)
            normalized = normalize_string(value)
            if normalized is not None:
                fields[key] = value
                break
    return fields


def pick_best_article_text(text_fields):
    for key in ARTICLE_TEXT_KEYS:
        value = text_fields.get(key)
        if isinstance(value, str) and value.strip():
            return key, strip_html(value)
    return None, ""


def find_paired_article(comment_path: Path, directory: Path, comment_data):
    article_candidates = list(directory.glob("article_*.json"))
    if not article_candidates:
        return None, None, None

    comment_meta = parse_capture_name(comment_path)
    comment_url = None
    if isinstance(comment_data, dict):
        comment_url = normalize_string(comment_data.get("source_url") or comment_data.get("article_url"))

    best = None
    comment_mtime = comment_path.stat().st_mtime

    for article_path in article_candidates:
        try:
            article_data = load_json(article_path)
            article_mtime = article_path.stat().st_mtime
        except Exception:
            continue

        article_meta = parse_capture_name(article_path)
        article_info = extract_article_metadata(article_data, comment_data)
        article_url = article_info.get("url")
        time_diff = abs(article_mtime - comment_mtime)
        score = 0
        reasons = []

        comment_capture_id = comment_meta.get("capture_id")
        article_capture_id = article_meta.get("capture_id")
        if comment_capture_id and article_capture_id and comment_capture_id == article_capture_id:
            score += 120
            reasons.append("同一 capture_id")

        if comment_meta.get("stamp") and article_meta.get("stamp") and comment_meta.get("stamp") == article_meta.get("stamp"):
            score += 50
            reasons.append("同一时间戳")

        if comment_url and article_url and comment_url == article_url:
            score += 100
            reasons.append("URL 一致")

        if time_diff <= 10:
            score += 40
            reasons.append("mtime ≤ 10s")
        elif time_diff <= 60:
            score += 30
            reasons.append("mtime ≤ 60s")
        elif time_diff <= 300:
            score += 20
            reasons.append("mtime ≤ 300s")
        elif time_diff <= 1800:
            score += 10
            reasons.append("mtime ≤ 1800s")

        if best is None or score > best[0] or (score == best[0] and time_diff < best[1]):
            best = (score, time_diff, article_path, article_data, article_info, reasons)

    if not best:
        return None, None, None

    score, time_diff, article_path, article_data, article_info, reasons = best
    if score < 60:
        return None, None, None

    return article_path, article_data, ", ".join(reasons)


def build_comment_tree(comments):
    tree = []
    flat = []
    nested_reply_count = 0

    for index, comment in enumerate(comments, start=1):
        if not isinstance(comment, dict):
            continue

        top_entry = {
            "comment_index": index,
            "content_id": comment.get("content_id"),
            "id": comment.get("id"),
            "nick_name": comment.get("nick_name"),
            "content": comment.get("content"),
            "create_time": comment.get("create_time"),
            "like_num": comment.get("like_num"),
            "reply_total_cnt": ((comment.get("reply_new") or {}).get("reply_total_cnt")),
            "raw": comment,
            "replies": [],
        }
        flat.append({
            "type": "top",
            "comment_index": index,
            "content_id": comment.get("content_id"),
            "id": comment.get("id"),
            "nick_name": comment.get("nick_name"),
            "content": comment.get("content"),
            "create_time": comment.get("create_time"),
            "like_num": comment.get("like_num"),
            "raw": comment,
        })

        reply_list = ((comment.get("reply_new") or {}).get("reply_list") or [])
        for reply_index, reply in enumerate(reply_list, start=1):
            if not isinstance(reply, dict):
                continue
            reply_entry = {
                "reply_index": reply_index,
                "content_id": reply.get("content_id"),
                "reply_id": reply.get("reply_id"),
                "nick_name": reply.get("nick_name"),
                "content": reply.get("content"),
                "create_time": reply.get("create_time"),
                "like_num": reply.get("reply_like_num") or reply.get("like_num"),
                "reply_to_nick_name": reply.get("reply_to_nick_name") or reply.get("to_nick_name"),
                "raw": reply,
            }
            top_entry["replies"].append(reply_entry)
            flat.append({
                "type": "reply",
                "comment_index": index,
                "reply_index": reply_index,
                "content_id": reply.get("content_id"),
                "reply_id": reply.get("reply_id"),
                "nick_name": reply.get("nick_name"),
                "content": reply.get("content"),
                "create_time": reply.get("create_time"),
                "like_num": reply.get("reply_like_num") or reply.get("like_num"),
                "reply_to_nick_name": reply.get("reply_to_nick_name") or reply.get("to_nick_name"),
                "raw": reply,
            })
            nested_reply_count += 1

        tree.append(top_entry)

    return tree, flat, nested_reply_count


def derive_output_path(comment_path: Path, output_file: Optional[str] = None):
    if output_file:
        return Path(output_file)
    suffix = comment_path.name[len("comments_"):] if comment_path.name.startswith("comments_") else comment_path.name
    return comment_path.with_name(f"report_context_{suffix}")


def build_report_context(comment_path: Path, directory: Path, article_override: Optional[Path] = None) -> dict:
    comment_data = load_json(comment_path)
    comments = extract_comments(comment_data)
    comment_tree, flat_items, nested_reply_count = build_comment_tree(comments)

    article_path = None
    article_data = None
    pairing_note = None
    if article_override and article_override.exists():
        article_path = article_override
        article_data = load_json(article_override)
        pairing_note = "显式指定 article 文件"
    else:
        article_path, article_data, pairing_note = find_paired_article(comment_path, directory, comment_data)

    article_meta = extract_article_metadata(article_data or {}, comment_data)
    article_text_fields = collect_article_text_fields(article_data or {}, comment_data)
    best_text_field, best_text = pick_best_article_text(article_text_fields)

    api = comment_data.get("api_response") if isinstance(comment_data, dict) and isinstance(comment_data.get("api_response"), dict) else comment_data if isinstance(comment_data, dict) else {}
    reply_batches = api.get("_reply_batches", []) if isinstance(api, dict) else []

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "note": "No content filtering was applied in this report_context package. It preserves full captured article fields, full raw comment JSON, and the full structured comment tree.",
        "source": {
            "directory": str(directory),
            "comment_file": str(comment_path),
            "article_file": str(article_path) if article_path else None,
        },
        "pairing": {
            "paired": article_path is not None,
            "note": pairing_note,
        },
        "capture": {
            "comment_id": comment_data.get("comment_id") if isinstance(comment_data, dict) else None,
            "capture_time": comment_data.get("capture_time") if isinstance(comment_data, dict) else None,
            "capture_source": comment_data.get("capture_source") if isinstance(comment_data, dict) else None,
            "source_url": comment_data.get("source_url") if isinstance(comment_data, dict) else None,
        },
        "capture_summary": {
            "top_level_comments": len(comment_tree),
            "nested_replies": nested_reply_count,
            "total_items": len(comment_tree) + nested_reply_count,
            "reply_batches": len(reply_batches) if isinstance(reply_batches, list) else 0,
        },
        "article": {
            "present": article_path is not None,
            "metadata": article_meta,
            "text_fields": article_text_fields,
            "best_text_field": best_text_field,
            "best_text": best_text,
            "raw": article_data,
        },
        "comments": {
            "raw": comment_data,
            "tree": comment_tree,
            "flat": flat_items,
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--comment", required=True, help="comments_*.json path")
    parser.add_argument("--article", help="article_*.json path; omit to auto-match")
    parser.add_argument("--out-dir", default=str(DEFAULT_DIR))
    parser.add_argument("--output-file", help="optional output path for report_context JSON")
    args = parser.parse_args()

    comment_path = Path(args.comment)
    out_dir = Path(args.out_dir)
    article_path = Path(args.article) if args.article else None

    report = build_report_context(comment_path, out_dir, article_override=article_path)
    output_path = derive_output_path(comment_path, args.output_file)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = {
        "report_context": str(output_path),
        "article_file": report["source"]["article_file"],
        "comment_file": report["source"]["comment_file"],
        "pairing": report["pairing"],
        "summary": [
            f"report_context 已生成：{output_path.name}",
            f"顶级评论 {report['capture_summary']['top_level_comments']}，楼中楼 {report['capture_summary']['nested_replies']}，总计 {report['capture_summary']['total_items']}。",
            "未做内容过滤，完整文章字段与完整评论树已保留。",
        ],
    }
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
