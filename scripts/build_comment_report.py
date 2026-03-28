#!/usr/bin/env python3
"""Build a normalized comment dataset and an HTML brief from article/comment JSON files."""

import argparse
import html
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    from skill_paths import OUTPUT_DIR as DEFAULT_DIR, TEMPLATE_PATH
except ImportError:
    SCRIPT_DIR = Path(__file__).resolve().parent
    DEFAULT_DIR = SCRIPT_DIR.parent / "output" / "wechat_comments"
    TEMPLATE_PATH = SCRIPT_DIR.parent / "assets" / "comment_report_template.html"

try:
    from build_report_context import find_paired_article as find_paired_article_for_report
except ImportError:
    find_paired_article_for_report = None

DIMENSIONS = [
    {
        "key": "dim1",
        "num": "01",
        "title": "与作者不同观点",
        "desc": "不要求强烈反驳；只要判断、立场、侧重点和原文明显不一样，就值得看。",
        "insight_label": "不同点",
    },
    {
        "key": "dim2",
        "num": "02",
        "title": "值得吸收的精彩观点",
        "desc": "重点不是金句，而是对 AI 内容判断、产品判断、用户理解有输入价值的观点。",
        "insight_label": "可吸收点",
    },
    {
        "key": "dim3",
        "num": "03",
        "title": "特别玩法",
        "desc": "只要能看出用户怎么用、怎么组合、怎么落地，哪怕说得不完整，也有参考价值。",
        "insight_label": "玩法线索",
    },
    {
        "key": "dim4",
        "num": "04",
        "title": "值得关注的机会点",
        "desc": "从评论里找可继续深挖、可做内容、可做产品、可做服务的方向和切口。",
        "insight_label": "机会点",
    },
    {
        "key": "dim5",
        "num": "05",
        "title": "高赞前 5（前面没收录的）",
        "desc": "补评论区最强共识和最明显情绪，不和前四维重复。",
        "insight_label": "高赞原因",
    },
]

LOW_SIGNAL_MARKERS = (
    "怎么安装", "求教程", "求链接", "谢谢", "蹲", "来了", "打卡", "路过", "马克", "求带", "求群"
)
PRAISE_MARKERS = ("厉害", "牛", "感谢", "赞", "收藏", "学习了", "支持", "真棒", "优秀")
PLAY_MARKERS = (
    "工作流", "自动化", "联动", "组合", "搭配", "递归", "脚本", "插件", "接入", "并行", "套娃", "批量",
    "翻译", "写提示词", "写代码", "客服", "做视频", "写文章", "做表格", "总结", "整理", "知识库", "复盘",
    "开会", "汇报", "日报", "周报", "剪辑", "改稿", "生成", "写方案", "研究", "选题", "训练"
)
OPPORTUNITY_MARKERS = (
    "想要", "需要", "如果能", "希望", "最好", "适合", "可以做", "拿来做", "愿意", "付费", "买", "订阅",
    "客户", "公司", "团队", "老板", "场景", "需求", "机会", "方向", "切口", "生意", "课程", "咨询"
)
AUTHOR_REPLY_HINTS = ("其实", "补充", "更新", "说明", "我们", "后面", "目前", "暂时", "已经", "可以", "不支持")


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def find_related_article(comment_path: Path, directory: Path, comment_data=None):
    if find_paired_article_for_report and comment_data is not None:
        article_path, _, _ = find_paired_article_for_report(comment_path, directory, comment_data)
        if article_path:
            return article_path

    article_files = sorted(directory.glob("article_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not article_files:
        return None

    comment_tag = comment_path.stem.replace("comments_", "", 1).split("_")[:1]
    if comment_tag:
        prefix = f"article_{comment_tag[0]}_"
        matches = [p for p in article_files if p.name.startswith(prefix)]
        if matches:
            return max(matches, key=lambda p: p.stat().st_mtime)

    comment_mtime = comment_path.stat().st_mtime
    return min(article_files, key=lambda p: abs(p.stat().st_mtime - comment_mtime))


def ts_to_text(ts):
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(ts)


def text_preview(text, size=30):
    text = (text or "").strip().replace("\n", " ")
    if len(text) <= size:
        return text
    return text[:size] + "…"


def norm_text(text):
    return re.sub(r"\s+", " ", (text or "").strip())


def slugify_title(title: str) -> str:
    raw = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", title or "report")
    short = raw[:10] or "report"
    return short


def split_sentences(text):
    text = norm_text(text)
    if not text:
        return []
    parts = re.split(r"(?<=[。！？!?；;])", text)
    return [p.strip() for p in parts if p.strip()]


def extract_keywords(text, limit=8):
    words = re.findall(r"[A-Za-z0-9\u4e00-\u9fff]{2,}", text)
    stop = {"我们", "你们", "他们", "这个", "那个", "就是", "如果", "因为", "所以", "可以", "一个", "已经", "还是", "觉得", "没有", "不是", "什么", "自己", "很多", "这种", "现在", "用户", "文章", "评论", "作者", "内容", "东西", "然后", "当然", "而且", "但是", "其实", "一下", "直接", "真的", "大家", "这里", "这块", "那个", "还有", "时候", "朋友", "感觉", "目前", "一定", "Browser", "browser", "from", "openclaw", "autoclaw", "autoglm", "zhipu", "zhipuai", "feishu", "https", "http", "www", "com", "cn"}
    cnt = Counter(
        w for w in words
        if w not in stop
        and len(w) >= 2
        and not w.startswith("http")
        and not re.fullmatch(r"[A-Za-z]{2,4}", w)
        and not re.fullmatch(r"[0-9A-Za-z]{1,4}", w)
    )
    return [w for w, _ in cnt.most_common(limit)]


def keyword_in_text(text, keywords):
    return [kw for kw in keywords if kw and kw in (text or "")]


def contains_any(text, markers):
    return any(marker in (text or "") for marker in markers)


def join_cn(items, limit=None):
    values = [norm_text(item) for item in (items or []) if norm_text(item)]
    if limit:
        values = values[:limit]
    if not values:
        return ""
    if len(values) == 1:
        return values[0]
    if len(values) == 2:
        return f"{values[0]}和{values[1]}"
    return "、".join(values[:-1]) + f"和{values[-1]}"


def unique_keep_order(items):
    seen = set()
    result = []
    for item in items:
        value = norm_text(item)
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def sentence_score(sentence, text):
    score = 0
    length = len(sentence)
    if 18 <= length <= 90:
        score += 3
    elif 10 <= length <= 120:
        score += 1
    if contains_any(sentence, ("可以", "适合", "建议", "关键", "本质", "问题", "所以", "不是", "而是", "说明", "意味着", "其实", "需要", "值得", "核心", "更像", "重点", "隐藏命令", "快捷键")):
        score += 3
    if contains_any(sentence, ("比如", "例如", "昨天", "最后", "以上", "希望", "欢迎", "谢谢", "哈喽", "我们开始", "写在最后", "话不多说")):
        score -= 3
    if sentence.startswith(("最近", "昨天", "今天", "哈喽", "写在最后", "以上")):
        score -= 2
    if re.search(r"[一二三四五六七八九十]\.|/\w+", sentence):
        score += 2
    score += min(4, len(keyword_in_text(sentence, extract_keywords(text, limit=12))))
    return score


def pick_summary_sentences(text, limit=3):
    sentences = split_sentences(text)
    if not sentences:
        return []
    ranked = sorted(
        ((sentence_score(sentence, text), idx, sentence) for idx, sentence in enumerate(sentences)),
        key=lambda item: (item[0], -item[1]),
        reverse=True,
    )
    picked = []
    used = []
    for score, _, sentence in ranked:
        if score < 2:
            continue
        kws = set(extract_keywords(sentence, limit=5))
        if kws and any(len(kws & prev) >= max(1, min(len(kws), len(prev)) - 1) for prev in used):
            continue
        picked.append(sentence)
        if kws:
            used.append(kws)
        if len(picked) >= limit:
            break
    if not picked:
        picked = sentences[:limit]
    return picked[:limit]


def infer_article_position(text):
    if contains_any(text, ("优惠", "折扣", "立减", "购买", "下单", "课程", "报名", "邀请码", "专属", "首月", "订阅", "推广", "合作")):
        return "整体偏推荐，带明显安利意味。"
    if contains_any(text, ("教程", "命令", "步骤", "用法", "快捷键", "怎么", "演示", "分享")):
        return "整体偏经验分享/教学，核心是在教读者怎么用。"
    if contains_any(text, ("测评", "对比", "体验", "复盘", "测试")):
        return "整体偏测评/复盘，重点是结合体验做判断。"
    if contains_any(text, ("风险", "问题", "吐槽", "批评", "焦虑")):
        return "整体带提醒和批判意味，不是单纯吹捧。"
    return "整体更像作者基于实战经验的主观总结。"


def infer_target_reader(text):
    if contains_any(text, ("不会", "小白", "入门", "刚开始", "第一次")):
        return "更适合刚开始接触相关工具、想快速补齐基本用法的人。"
    if contains_any(text, ("开发", "代码", "命令行", "架构", "Agent", "workflow", "工作流")):
        return "主要写给已经在用 Claude Code 或准备把它接进日常开发流程的人。"
    return "主要写给对这个话题感兴趣、想先快速理解重点再决定是否深入的人。"


def build_product_judgments(text, title):
    candidates = unique_keep_order([
        *(re.findall(r"/[A-Za-z][A-Za-z0-9_-]+", text or "")),
        *(re.findall(r"\b[A-Z][A-Za-z0-9.+-]{2,}\b", text or "")),
        *(re.findall(r"[\u4e00-\u9fffA-Za-z0-9.+-]{2,}(?:Code|模型|命令|快捷键|工作流|技能|功能)", text or "")),
    ])
    if "Claude Code" in (title or "") and "Claude Code" not in candidates:
        candidates.insert(0, "Claude Code")
    selected = []
    for name in candidates:
        if name in {"最近发现", "写在最后", "Twitter", "HTML报告"}:
            continue
        judgment = "被当作重点推荐的核心对象"
        if name.startswith("/"):
            judgment = "被当作值得掌握的命令"
        elif contains_any(text, (f"{name}这个命令", f"{name}这个功能", f"推荐{name}", f"建议{name}")):
            judgment = "作者明确觉得值得用"
        elif contains_any(text, (f"{name}低估", f"{name}好用", f"{name}福音", f"{name}实用")):
            judgment = "作者评价偏正面"
        selected.append(f"{name}（{judgment}）")
        if len(selected) >= 5:
            break
    return selected


def extract_key_points(text):
    points = []
    summary_sentences = pick_summary_sentences(text, limit=5)
    for sentence in summary_sentences:
        cleaned = sentence.strip("。；;，, ")
        if len(cleaned) < 10:
            continue
        if contains_any(cleaned, ("哈喽", "谢谢", "欢迎", "写在最后", "以上")):
            continue
        points.append(cleaned)
        if len(points) >= 3:
            break
    if not points:
        keywords = extract_keywords(text, limit=4)
        if keywords:
            points.append(f"文章重点围绕{join_cn(keywords, limit=4)}展开。")
    return points[:3]


def article_overview(article):
    text = article.get("content_text") or ""
    title = norm_text(article.get("title") or "这篇文章").rstrip("。！？!?；;") or "这篇文章"
    title_and_text = f"{title} {text}"
    keywords = extract_keywords(text, limit=10)
    commands = unique_keep_order(re.findall(r"/[A-Za-z][A-Za-z0-9_-]+", text or ""))
    target_reader = infer_target_reader(text)
    subject = "Claude Code" if "Claude Code" in title else title
    tutorial_article = contains_any(title, ("教程", "指南", "实操", "步骤", "怎么", "入门", "安装", "部署", "上手"))
    command_article = (
        contains_any(title, ("Claude Code", "命令", "快捷键", "技能包", "工作流"))
        and (len(commands) >= 3 or contains_any(title_and_text, ("隐藏命令", "快捷键盘点", "命令大全", "命令清单")))
    )

    if tutorial_article:
        digest = (
            f"这篇文章是一篇围绕 {subject} 的实操总结。"
            f"核心不是泛泛介绍概念，而是在讲普通用户怎么更低门槛地完成安装、部署和配置，哪些步骤最关键，以及实际上手时最容易卡在哪。"
            f"作者整体立场偏经验分享，重点是帮读者更快上手，而不是做抽象讨论。"
        )
    elif command_article:
        focus = join_cn(commands[:5]) or join_cn(keywords[:5]) or "高频技巧"
        digest = (
            f"这篇文章本质上是在做一份 {subject} 的高频技巧盘点。"
            f"作者的核心判断是：很多人虽然已经在用它，但真正拉开效率差距的，是是否掌握 {focus} 这类容易被忽略的命令、回退方式和工作习惯。"
            f"整篇内容不是从零开始的大而全教程，而是基于作者自己的实战体验，集中说明这些能力分别解决什么问题、适合什么场景，以及为什么能让日常使用更顺。"
        )
    elif contains_any(title_and_text, ("教程", "指南", "实操", "步骤", "怎么", "入门", "安装", "部署")):
        focus = join_cn(keywords[:4]) or subject
        digest = (
            f"这篇文章是一篇围绕 {subject} 的实操总结。"
            f"核心不是泛泛介绍概念，而是围绕 {focus} 说明具体怎么用、哪些地方最容易卡住，以及读者实际落地时该优先抓住什么。"
            f"作者整体立场偏经验分享，重点是帮读者更快上手，而不是做抽象讨论。"
        )
    elif contains_any(f"{title} {text}", ("测评", "体验", "复盘", "对比", "评测")):
        focus = join_cn(keywords[:4]) or subject
        digest = (
            f"这篇文章围绕 {subject} 做体验判断。"
            f"重点是在回答它到底值不值得用、适合谁，以及在 {focus} 这些方面的真实表现如何。"
            f"作者更强调自己的取舍和结论，而不是单纯罗列信息。"
        )
    else:
        focus = join_cn(keywords[:4]) or subject
        digest = (
            f"这篇文章围绕 {subject} 展开，核心是在帮助读者快速理解 {focus} 这些重点。"
            f"作者并不是单纯转述信息，而是结合自己的使用和观察，提炼出最值得带走的判断与关注点。"
        )

    digest = f"{digest}{target_reader}"
    short_summary = digest
    if len(short_summary) > 120:
        short_summary = short_summary[:120].rstrip("，,；;。 ") + "。"

    return {
        "summary": digest,
        "short_summary": short_summary,
        "keywords": keywords[:6],
    }


def normalize(article_obj, comment_obj):
    article = article_obj.get("article") if isinstance(article_obj, dict) else {}
    api = comment_obj.get("api_response") if isinstance(comment_obj, dict) and isinstance(comment_obj.get("api_response"), dict) else comment_obj
    top_comments = api.get("elected_comment") or api.get("comments") or []

    article_author = article.get("author") or article.get("account_name") or "未知作者"
    article_title = article.get("title") or "未命名文章"
    article_text = article.get("content_text") or re.sub(r"<[^>]+>", "", article.get("content_html") or "")
    author_hint = {v for v in (article_author, article.get("account_name") or "") if v}

    normalized = {
        "article": {
            "title": article_title,
            "author": article_author,
            "account_name": article.get("account_name") or article_author,
            "publish_time": article.get("publish_time") or "",
            "url": article.get("article_url") or comment_obj.get("source_url") or "",
            "summary": article.get("description") or "",
            "content_text": article_text,
        },
        "comments": [],
        "threads": [],
    }

    floor = 1
    for top in top_comments:
        if not isinstance(top, dict):
            continue
        author = top.get("nick_name") or "匿名"
        replies = (top.get("reply_new") or {}).get("reply_list") or []
        top_entry = {
            "id": str(top.get("content_id") or top.get("id") or floor),
            "type": "top",
            "parent_id": None,
            "floor_label": f"#{floor}",
            "author": author,
            "content": top.get("content") or "",
            "likes": int(top.get("like_num") or 0),
            "time": ts_to_text(top.get("create_time")),
            "is_author_reply": author in author_hint,
            "children": [],
        }
        normalized["comments"].append(top_entry)

        thread_items = [top_entry]
        for idx, reply in enumerate(replies, start=1):
            r_author = reply.get("nick_name") or "匿名"
            reply_entry = {
                "id": str(reply.get("reply_id") or reply.get("content_id") or f"{top_entry['id']}-{idx}"),
                "type": "reply",
                "parent_id": top_entry["id"],
                "floor_label": f"#{floor} + #{idx}",
                "author": r_author,
                "content": reply.get("content") or "",
                "likes": int(reply.get("reply_like_num") or reply.get("like_num") or 0),
                "time": ts_to_text(reply.get("create_time")),
                "reply_to": reply.get("reply_to_nick_name") or "",
                "is_author_reply": r_author in author_hint,
            }
            top_entry["children"].append(reply_entry)
            normalized["comments"].append(reply_entry)
            thread_items.append(reply_entry)

        normalized["threads"].append({
            "id": top_entry["id"],
            "floor_label": top_entry["floor_label"],
            "top": top_entry,
            "items": thread_items,
            "combined_text": " ".join(norm_text(item.get("content", "")) for item in thread_items if item.get("content")),
            "total_likes": sum(item.get("likes", 0) for item in thread_items),
            "has_author_reply": any(item.get("is_author_reply") for item in thread_items),
        })
        floor += 1
    return normalized


def low_signal(text):
    content = norm_text(text)
    if len(content) <= 3:
        return True
    if any(marker in content for marker in LOW_SIGNAL_MARKERS):
        return True
    if any(marker in content for marker in PRAISE_MARKERS) and len(content) < 14:
        return True
    return False


def article_similarity(article_text, content):
    article_words = set(extract_keywords(article_text, limit=18))
    content_words = set(extract_keywords(content, limit=10))
    if not article_words or not content_words:
        return 0
    return len(article_words & content_words)


def dimension_scores(entry, thread, normalized, avg_likes):
    content = norm_text(entry.get("content", ""))
    if not content or low_signal(content):
        return None

    article = normalized["article"]
    article_text = article.get("content_text", "")
    similarity = article_similarity(article_text, content)
    likes = entry.get("likes", 0)
    text_len = len(content)
    scores = {dim["key"]: 0 for dim in DIMENSIONS}

    disagreement_markers = ("但", "不过", "其实", "反而", "未必", "不一定", "我不同意", "我倒觉得", "问题是", "恰恰")
    if any(m in content for m in disagreement_markers):
        scores["dim1"] += 3
    if similarity >= 1 and any(m in content for m in disagreement_markers):
        scores["dim1"] += 2
    if similarity >= 2 and text_len >= 18:
        scores["dim1"] += 1

    if text_len >= 28:
        scores["dim2"] += 1
    if any(m in content for m in ("本质", "关键", "问题不在于", "真正", "说到底", "反过来")):
        scores["dim2"] += 2
    if entry.get("is_author_reply") and any(m in content for m in AUTHOR_REPLY_HINTS):
        scores["dim2"] += 3
    if likes >= max(3, avg_likes * 1.5):
        scores["dim2"] += 1

    if any(m in content for m in PLAY_MARKERS):
        scores["dim3"] += 3
    if any(m in content for m in ("我会", "我拿来", "我用来", "我们用", "拿它", "配合", "结合", "场景")):
        scores["dim3"] += 2
    if text_len >= 12 and similarity <= 2:
        scores["dim3"] += 1
    if thread and len(thread.get("items", [])) > 1:
        scores["dim3"] += 1

    if any(m in content for m in OPPORTUNITY_MARKERS):
        scores["dim4"] += 3
    if any(m in content for m in ("客户", "团队", "老板", "公司", "商单", "咨询", "课程", "模板", "交付", "需求")):
        scores["dim4"] += 2
    if entry.get("is_author_reply"):
        scores["dim4"] += 1
    if similarity <= 2 and text_len >= 16:
        scores["dim4"] += 1

    if likes > 0:
        scores["dim5"] = likes
    return scores


def insight_for_dimension(dim_key, entry, article):
    likes = entry.get("likes", 0)
    content = norm_text(entry.get("content", ""))
    if dim_key == "dim1":
        return "这条和原文判断不在一条线上，能帮你看到读者并不完全买账的另一种看法。"
    if dim_key == "dim2":
        return "这不是为了摘金句，而是这条观点本身有吸收价值，适合进你的内容和产品判断素材库。"
    if dim_key == "dim3":
        return "这条透露了用户怎么把工具拿去用；哪怕说得不完整，也能看出真实用法和想象空间。"
    if dim_key == "dim4":
        return "这条背后像是一个可继续深挖的切口，可能通向选题、产品功能、服务项或用户研究方向。"
    if likes >= 20:
        return f"它的高赞更像评论区的公开投票：这类看法至少代表了一批人的共识（点赞 {likes}）。"
    return "它未必最深，但代表了评论区相对明显的一类情绪或共识。"


def diversify(entries, dim_key):
    chosen = []
    seen_signatures = set()
    for score, entry, thread in entries:
        content = norm_text(entry.get("content", ""))
        signature = tuple(extract_keywords(content, limit=4))
        if signature and signature in seen_signatures:
            continue
        chosen.append((score, entry, thread))
        if signature:
            seen_signatures.add(signature)
    return chosen


def choose_dimensions(normalized):
    comments = normalized["comments"]
    threads = {thread["id"]: thread for thread in normalized.get("threads", [])}
    like_values = [c.get("likes", 0) for c in comments if c.get("content")]
    avg_likes = (sum(like_values) / len(like_values)) if like_values else 0

    candidates = {dim["key"]: [] for dim in DIMENSIONS}
    for entry in comments:
        thread = threads.get(entry["parent_id"] or entry["id"])
        scores = dimension_scores(entry, thread, normalized, avg_likes)
        if not scores:
            continue
        for dim_key, value in scores.items():
            if value > 0:
                candidates[dim_key].append((value, entry, thread))

    results = {}
    used_ids = set()
    min_scores = {"dim1": 3, "dim2": 3, "dim3": 3, "dim4": 3}

    for dim in DIMENSIONS[:-1]:
        dim_key = dim["key"]
        ranked = sorted(
            candidates[dim_key],
            key=lambda item: (item[0], item[1].get("likes", 0), len(item[1].get("content", ""))),
            reverse=True,
        )
        items = []
        for score, entry, thread in diversify(ranked, dim_key):
            if entry["id"] in used_ids or score < min_scores[dim_key]:
                continue
            items.append({**entry, "insight": insight_for_dimension(dim_key, entry, normalized["article"])})
            used_ids.add(entry["id"])
        results[dim_key] = items

    dim5_items = []
    for _, entry, _ in sorted(candidates["dim5"], key=lambda item: (item[0], len(item[1].get("content", ""))), reverse=True):
        if entry["id"] in used_ids:
            continue
        dim5_items.append({**entry, "insight": insight_for_dimension("dim5", entry, normalized["article"])})
        if len(dim5_items) >= 5:
            break
    results["dim5"] = dim5_items

    stats = {
        "top_count": sum(1 for c in comments if c["type"] == "top"),
        "reply_count": sum(1 for c in comments if c["type"] == "reply"),
        "total_count": len(comments),
        "avg_likes": round(avg_likes, 2),
        "max_like": max([c.get("likes", 0) for c in comments] or [0]),
    }
    return results, stats


def build_themes(selections):
    theme_defs = [
        ("分歧视角", ["dim1"], "适合做观点对打、反向拆解、评论区复盘", "high"),
        ("认知增量", ["dim2"], "适合做深一点的选题输入、判断框架、产品思路笔记", "high"),
        ("用户玩法", ["dim3"], "适合做教程、案例、工作流整理、玩法盘点", "mid"),
        ("机会切口", ["dim4", "dim5"], "适合继续挖需求、做服务、看产品方向和人群机会", "high"),
    ]
    themes = []
    idx = 1
    for name, dim_keys, direction, rarity in theme_defs:
        related = []
        for dim_key in dim_keys:
            related.extend(selections.get(dim_key, []))
        if not related:
            continue
        themes.append({
            "num": f"{idx:02d}",
            "name": name,
            "comment_refs": " / ".join(item["floor_label"] for item in related[:3]),
            "direction": direction,
            "rarity": rarity,
        })
        idx += 1
    return themes[:4]


def format_recommendation(themes):
    if not themes:
        return "<strong>暂无足够母题。</strong><br>先补更多有效评论，再做内容判断。"
    chosen = themes[:2]
    names = " + ".join(theme["name"] for theme in chosen)
    reasons = [
        "这两块最容易同时连到内容方向和产品判断，不只是看热闹。",
        "继续往下做时，一个给你视角，一个给你落点，转化成选题或动作都比较顺。",
    ]
    return f"<strong>{html.escape(names)}。</strong><br>{html.escape(reasons[0])}<br>{html.escape(reasons[1])}"


def card_html(entry, insight_label):
    likes_class = "likes-badge high" if entry.get("likes", 0) >= 50 else "likes-badge"
    preview = html.escape(text_preview(entry.get("content", ""), 30))
    if entry["type"] == "reply":
        body = (
            '<div class="sub-block">'
            f'<div class="sub-item"><div class="sub-author">{html.escape(entry.get("reply_to") or "父评论")}</div>'
            f'<div class="sub-text">{html.escape(entry.get("content", ""))}</div></div>'
            '</div>'
        )
    else:
        children = entry.get("children") or []
        if children:
            sub_items = []
            for child in children[:4]:
                author_line = child.get("author") or "匿名"
                if child.get("reply_to"):
                    author_line += f" → {child['reply_to']}"
                sub_items.append(
                    f'<div class="sub-item"><div class="sub-author">{html.escape(author_line)}（楼中楼）</div>'
                    f'<div class="sub-text">{html.escape(child.get("content", ""))}</div></div>'
                )
            body = '<blockquote>{}</blockquote><div class="sub-block">{}</div>'.format(
                html.escape(entry.get("content", "")),
                "".join(sub_items),
            )
        else:
            body = f'<blockquote>{html.escape(entry.get("content", ""))}</blockquote>'
    return (
        '<div class="comment-card" onclick="toggleCard(this)">'
        '<div class="card-trigger">'
        f'<span class="floor-badge">{html.escape(entry.get("floor_label", "#?"))}</span>'
        f'<span class="author-name">{html.escape(entry.get("author", "匿名"))}</span>'
        f'<span class="preview-text">{preview}</span>'
        f'<span class="{likes_class}">❤ {entry.get("likes", 0)}</span>'
        '<span class="toggle-icon">▼</span>'
        '</div>'
        f'<div class="card-body">{body}'
        f'<div class="insight-box"><strong>{html.escape(insight_label)}：</strong>{html.escape(entry.get("insight", ""))}</div>'
        '</div></div>'
    )


def build_sections_html(selections):
    sections = []
    for dim in DIMENSIONS:
        dim_key = dim["key"]
        cards = "".join(card_html(entry, dim["insight_label"]) for entry in selections.get(dim_key, []))
        if not cards:
            cards = '<div class="comment-card"><div class="card-trigger"><span class="preview-text">这一维暂时没有足够值得收的评论，先空着，不硬凑。</span></div></div>'
        sections.append(
            f'<div class="section {dim_key}">'
            '<div class="section-header">'
            '<div class="section-bar"></div>'
            '<div class="section-text">'
            f'<div class="section-num">维度 {dim["num"]}</div>'
            f'<div class="section-title">{html.escape(dim["title"])}</div>'
            f'<div class="section-desc">{html.escape(dim["desc"])}</div>'
            '</div>'
            f'<span class="section-count">{len(selections.get(dim_key, []))} 条</span>'
            '</div>'
            f'{cards}</div>'
        )
    return "".join(sections)


def build_themes_html(themes):
    rarity_label = {"high": ("高", "rarity-high"), "mid": ("中", "rarity-mid"), "low": ("低", "rarity-low")}
    cards = []
    for theme in themes:
        label, css = rarity_label[theme["rarity"]]
        cards.append(
            f'<div class="theme-card" data-num="{theme["num"]}">'
            f'<div class="theme-name">{html.escape(theme["name"])}</div>'
            '<div class="theme-rows">'
            f'<div class="theme-row"><span class="trow-label">评论</span><span>{html.escape(theme["comment_refs"])}</span></div>'
            f'<div class="theme-row"><span class="trow-label">方向</span><span>{html.escape(theme["direction"])}</span></div>'
            f'<div class="theme-row"><span class="trow-label">稀缺</span><span class="rarity {css}">{label}</span></div>'
            '</div></div>'
        )
    return "".join(cards)


def build_article_overview_html(overview):
    return (
        '<div class="conclusion">'
        '<div class="conclusion-title">文章概要</div>'
        f'<div style="font-size:16px;color:var(--muted);line-height:2;">{html.escape(overview.get("summary") or "")}</div>'
        '</div>'
    )


def render_html(template_text, normalized, selections, stats, themes):
    article = normalized["article"]
    overview = article_overview(article)
    subtitle = (
        f"{stats['total_count']}条评论，按 5 个维度筛选。先用文章概要建立上下文，"
        f"再看分歧观点、可吸收观点、用户玩法、机会点和高赞共识。"
    )
    sections_html = build_article_overview_html(overview) + build_sections_html(selections)
    replacements = {
        "__ARTICLE_AUTHOR__": html.escape(article.get("author") or "未知作者"),
        "__ARTICLE_TITLE__": html.escape(article.get("title") or "未命名文章"),
        "__SUBTITLE__": html.escape(subtitle),
        "__TOTAL_COUNT__": str(stats["total_count"]),
        "__TOP_COUNT__": str(stats["top_count"]),
        "__THEME_COUNT__": str(len(themes)),
        "__SECTIONS_HTML__": sections_html,
        "__THEMES_HTML__": build_themes_html(themes),
        "__RECOMMENDATION_HTML__": format_recommendation(themes),
    }
    output = template_text
    for key, value in replacements.items():
        output = output.replace(key, value)
    return output, overview


def summary_lines(normalized, stats, themes, overview):
    article = normalized["article"]
    top = themes[:2]
    theme_text = "、".join(theme["name"] for theme in top) if top else "暂无稳定母题"
    brief = overview.get("short_summary") or overview.get("summary") or article.get("summary") or ""
    return [
        f"《{article['title']}》评论简报已生成。",
        f"文章总结：{brief}",
        f"共 {stats['total_count']} 条评论（一楼 {stats['top_count']} / 楼中楼 {stats['reply_count']}），平均点赞 {stats['avg_likes']}。",
        f"当前最值得先看的方向：{theme_text}。",
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--comment", required=True, help="comments_*.json path")
    parser.add_argument("--article", help="article_*.json path; omit to auto-match")
    parser.add_argument("--out-dir", default=str(DEFAULT_DIR))
    parser.add_argument("--template", default=str(TEMPLATE_PATH))
    args = parser.parse_args()

    comment_path = Path(args.comment)
    out_dir = Path(args.out_dir)
    comment_data = load_json(comment_path)
    article_path = Path(args.article) if args.article else find_related_article(comment_path, out_dir, comment_data)
    if not article_path or not article_path.exists():
        raise SystemExit("No matching article JSON found for report generation.")

    normalized = normalize(load_json(article_path), comment_data)
    selections, stats = choose_dimensions(normalized)
    themes = build_themes(selections)

    title_slug = slugify_title(normalized["article"]["title"])
    report_path = out_dir / f"comment_report_{title_slug}.html"
    normalized_path = out_dir / f"comment_report_data_{title_slug}.json"

    template_text = Path(args.template).read_text(encoding="utf-8")
    report_html, overview = render_html(template_text, normalized, selections, stats, themes)

    payload = {
        "article_file": str(article_path),
        "comment_file": str(comment_path),
        "normalized": normalized,
        "article_overview": overview,
        "selections": selections,
        "stats": stats,
        "themes": themes,
        "summary": summary_lines(normalized, stats, themes, overview),
    }

    normalized_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(report_html, encoding="utf-8")

    print(json.dumps({
        "report_html": str(report_path),
        "report_data": str(normalized_path),
        "article_file": str(article_path),
        "comment_file": str(comment_path),
        "summary": payload["summary"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
