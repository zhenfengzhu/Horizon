"""Render sourced AI story pitches and curated posts to HTML and Markdown."""

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import markdown
from pydantic import BaseModel

from ..ai.summarizer import _escape_markdown, _safe_url
from ..ai.social_daily import Review
from ..models import Config, ContentItem, SocialDataXConfig, SourceType
from ..scrapers.collector import FetchReport
from ..scrapers.socialdatax import METRICS, PLATFORM_NAMES

BEIJING = timezone(timedelta(hours=8))
_AI = re.compile(
    r"(?<![a-z])(?:ai|llm|gpt|aigc|agent)(?![a-z])|人工智能|大模型|智能体|生成式|机器学习|"
    r"深度学习|文生图|图生视频|文生视频|提示词|多模态|神经网络|"
    r"OpenAI|ChatGPT|Claude|Gemini|DeepSeek|Copilot|Codex|通义千问|豆包|即梦|可灵|Qwen",
    re.IGNORECASE,
)
_LABELS = dict(zip(METRICS, ("赞", "收藏", "评论", "转发"), strict=True))


class SearchSnapshot(BaseModel):
    """Keep only the search settings and normalized posts for a local model rerun."""

    at: datetime
    hours: int
    sources: dict[str, SocialDataXConfig]
    report: FetchReport


def is_ai_post(item: ContentItem) -> bool:
    """Reject incidental search matches lacking an AI clue in the supplied text."""
    tags = " ".join(item.metadata.get("topic_tags", ()))
    text = unicodedata.normalize("NFKC", f"{item.title} {item.content or ''} {tags}")
    # Also allow a new model or product named explicitly by the user.
    return bool(_AI.search(text)) or any(
        len(word) > 2 and word.casefold() in text.casefold()
        for word in item.metadata["keywords"]
    )


def _text(value: str) -> str:
    return _escape_markdown(" ".join(value.split()))


def _link(item: ContentItem, title: str, demo: bool) -> str:
    label = _text(title)
    url = None if demo else _safe_url(item.url)
    return f"[{label}]({url})" if url else label


def _rank(item: ContentItem) -> tuple[int, datetime]:
    return sum(item.metadata.get(field, 0) for field in METRICS), item.published_at


def _headline(item: ContentItem) -> str:
    # Douyin supplies a caption, often with the entire story on its first line.
    if item.source_type != SourceType.DOUYIN:
        return item.title
    match = re.search(r"[。？！]", item.title)
    if match and match.end() >= 8:
        return item.title[: match.end()]
    return item.title


def _story(item: ContentItem, rank: int, demo: bool, review: Review | None) -> str:
    rating = review.ratings[item.id] if review else None
    title = (rating.title.strip() if rating else "") or _headline(item)
    excerpt = " ".join((item.content or "").removeprefix(title).split())
    if rating:
        excerpt = rating.summary.strip()
    if len(excerpt) > 150:
        excerpt = excerpt[:150] + "…"
    meta = item.metadata
    kind = {"image": "图文", "video": "视频"}.get(meta["content_type"], "作品")
    when = item.published_at.astimezone(BEIJING)
    author = _text(item.author or "作者未提供")
    topics = _text(" / ".join(meta["keywords"]))
    if meta.get("tracked_user"):
        topics = " / ".join(filter(None, ["追踪博主", topics]))
    metrics = "　".join(
        f"{label} {meta[field]:,}" if field in meta else f"{label} —"
        for field, label in _LABELS.items()
    )
    parts = [
        f"### {rank:02d}　{_link(item, title, demo)}",
        f"*{author} · {when:%m/%d %H:%M} · {kind} · {topics}*",
    ]
    if excerpt:
        parts.append(_text(excerpt))
    parts.append(f"**{metrics}**")
    return "\n\n".join(parts)


def _shortlist(items: list[ContentItem], limit: int) -> list[ContentItem]:
    """Prefer different searches, two illustrated posts and one well-saved example."""
    chosen = set()
    covered = set()

    def take(item):
        if len(chosen) < limit:
            chosen.add(item.id)
            covered.update(item.metadata["keywords"])

    images = [i for i in items if i.metadata["content_type"] == "image"]
    for item in images:
        if len(chosen) >= 2:
            break
        if covered.isdisjoint(item.metadata["keywords"]):
            take(item)
    for item in images:
        if len(chosen) >= 2:
            break
        take(item)
    most_saved = max(
        items, key=lambda i: i.metadata.get("collect_count", 0), default=None
    )
    if most_saved and most_saved.metadata.get("collect_count"):
        take(most_saved)
    for item in items:
        if covered.isdisjoint(item.metadata["keywords"]):
            take(item)
    for item in items:
        take(item)
    return [i for i in items if i.id in chosen]


def curated_groups(config: Config, report: FetchReport, review: Review | None):
    """Rank only posts that survived the model's relevance and quality checks."""
    outcomes = {o.source_name: o for o in report.outcomes}
    groups = {}
    selected = {}
    settings = config.processing.profile_settings.get("ai-creator")
    threshold = settings.threshold if settings and settings.threshold is not None else 5
    for platform, name in PLATFORM_NAMES.items():
        source = getattr(config.sources, platform.value)
        if source and source.enabled and (source.keywords or source.authors):
            candidates = outcomes[name].items
            if review:
                items = [
                    i
                    for i in candidates
                    if (r := review.ratings[i.id]).kind == "useful"
                    and r.score >= threshold
                ]
                items.sort(
                    key=lambda i: (review.ratings[i.id].score, _rank(i)), reverse=True
                )
            else:
                items = sorted(
                    (i for i in candidates if is_ai_post(i)), key=_rank, reverse=True
                )
            groups[platform] = items
            group = config.digest.category_groups.get(platform.value)
            limit = group.limit if group else 5
            selected[platform] = _shortlist(items, limit) if review else items[:limit]
    return groups, selected


def _pitches(
    review: Review,
    selected: dict[SourceType, list[ContentItem]],
    *,
    combined: bool,
    all_items: list[ContentItem] | None = None,
    excluded: set[str] | None = None,
) -> list[str]:
    sources = {
        item.id: _link(
            item,
            f"{PLATFORM_NAMES[platform]} {n:02d} · {review.ratings[item.id].title}",
            False,
        )
        for platform, items in selected.items()
        for n, item in enumerate(items, 1)
    }
    for item in all_items or []:
        if item.id in review.references and item.id not in sources:
            sources[item.id] = _link(
                item,
                f"{PLATFORM_NAMES[item.source_type]} · {review.ratings[item.id].title}",
                False,
            )
    sections = ["## 国内选题解读" if combined else "## 今日选题解读"]
    for n, idea in enumerate(review.ideas, 1):
        if excluded and any(
            review.references[ref - 1] in excluded for ref in idea.refs
        ):
            continue
        links = [
            sources[review.references[ref - 1]] for ref in dict.fromkeys(idea.refs)
        ]
        sections.extend(
            [
                f"### {n:02d}　{_text(idea.title)}",
                _text(idea.why),
                f"*怎么做*　{_text(idea.plan)}",
                "参考作品　" + "　·　".join(links),
            ]
        )
    return sections if len(sections) > 1 else []


def render_digest(
    config: Config,
    report: FetchReport,
    at: datetime,
    *,
    demo: bool = False,
    review: Review | None = None,
    intro: list[str] | None = None,
    hidden: set[str] | None = None,
    excluded: set[str] | None = None,
) -> str:
    """Only count unique, relevant posts. Keep failed searches distinct from zero hits."""
    at = at.astimezone(BEIJING)
    start = at - timedelta(hours=config.collection.time_window_hours)
    outcomes = {o.source_name: o for o in report.outcomes}
    groups, selected = curated_groups(config, report, review)
    if hidden:
        for platform, picks in selected.items():
            candidates = [item for item in groups[platform] if item.id not in hidden]
            selected[platform] = _shortlist(candidates, len(picks))
    keywords = {p: getattr(config.sources, p.value).keywords for p in groups}

    counts = "　·　".join(
        f"{name} 查询失败"
        if outcome.status == "failure"
        else f"{name} {len(groups[platform])} 条"
        for platform, name in PLATFORM_NAMES.items()
        if (outcome := outcomes.get(name)) is not None
    )
    sections = [
        *(intro or [f"# AI 社媒日报　{at:%Y.%m.%d}"]),
        *(["## 国内作品概览"] if intro else []),
        f"北京时间 {start:%m/%d %H:%M} — {at:%m/%d %H:%M}　*{counts}*",
    ]
    if demo:
        sections.append(
            "> **模拟样例**　作者、作品和互动数字均为虚构，原文链接已关闭。"
        )
    if review:
        entertainment = sum(r.kind == "entertainment" for r in review.ratings.values())
        kept = sum(map(len, groups.values()))
        featured = [i for posts in selected.values() for i in posts]
        images = sum(i.metadata["content_type"] == "image" for i in featured)
        sections.append(
            f"DeepSeek 审阅 {len(review.ratings)} 条，排除纯娱乐 {entertainment} 条、"
            f"营销及其他低相关内容 {len(review.ratings) - kept - entertainment} 条。"
            f"精选 {len(featured)} 条，其中图文 {images} 条。"
        )
    for outcome in report.outcomes:
        if outcome.status in {"partial_failure", "failure"}:
            targets = _text("、".join(outcome.failures)) or "全部关键词"
            sections.append(
                f"> **部分数据缺失**　{outcome.source_name}「{targets}」查询失败。"
            )

    highlights = []
    for platform, metric in [
        (SourceType.DOUYIN, "share_count"),
        (SourceType.XIAOHONGSHU, "collect_count"),
    ]:
        items = [
            i for i in groups.get(platform, []) if not hidden or i.id not in hidden
        ]
        best = max(items, key=lambda i: i.metadata.get(metric, -1), default=None)
        if best and best.metadata.get(metric, 0) > 0:
            label = "转发" if metric == "share_count" else "收藏"
            headline = review.ratings[best.id].title if review else _headline(best)
            title = _link(best, headline or _headline(best), demo)
            highlights.append(
                f"- **{PLATFORM_NAMES[platform]} · {label}最多 · {best.metadata[metric]:,} 次** {title}"
            )
    if highlights:
        sections.extend(
            ["## 国内看点" if intro else "## 今日看点", "\n".join(highlights)]
        )
    if review and review.ideas:
        sections.extend(
            _pitches(
                review,
                selected,
                combined=bool(intro),
                all_items=report.items if hidden else None,
                excluded=excluded,
            )
        )

    table = [
        "| 关键词 | " + " | ".join(PLATFORM_NAMES[p] for p in groups) + " |",
        "| --- |" + " --- |" * len(groups),
    ]
    for word in dict.fromkeys(k for words in keywords.values() for k in words):
        cells = [_text(word)]
        for platform, items in groups.items():
            outcome = outcomes[PLATFORM_NAMES[platform]]
            if word not in keywords[platform]:
                cells.append("未查询")
            elif outcome.status == "failure" or word in outcome.failures:
                cells.append("查询失败")
            else:
                matches = [i for i in items if word in i.metadata["keywords"]]
                likes = [
                    i.metadata["like_count"]
                    for i in matches
                    if "like_count" in i.metadata
                ]
                peak = f" · 最高 {max(likes):,} 赞" if likes else ""
                cells.append(f"{len(matches)} 条{peak}")
        table.append("| " + " | ".join(cells) + " |")
    sections.extend(
        [
            "## 关键词对照",
            "\n".join(table),
            "表中只统计筛选后保留的作品。同一作品可命中多个关键词，平台总数按作品去重。",
        ]
    )

    for platform, top in selected.items():
        name = PLATFORM_NAMES[platform]
        sections.append(f"## {name}精选")
        if not top:
            sections.append(
                "查询失败，暂无数据。"
                if outcomes[name].status == "failure"
                else (
                    "同题内容已合并。"
                    if groups[platform] and hidden
                    else "本次未找到符合条件的作品。"
                )
            )
        sections.extend(_story(item, i, demo, review) for i, item in enumerate(top, 1))

    sections.extend(
        [
            "---",
            "国内取样说明　抖音与小红书按配置的关键词、博主和页数取样，排除已标记的广告和商业合作。"
            + (
                "DeepSeek 根据标题、摘要与话题筛选和改写，未观看完整视频或读取全文。"
                "优先考虑实用性，兼顾不同关键词和高收藏作品。每个平台有合适内容时至少选两篇图文。选题方案需自行验证。"
                if review
                else "按 AI 相关词筛选，精选按已返回的赞、收藏、评论和转发数之和排序。"
            )
            + "互动数为采集时的累计值，缺失项显示为 —。所有比较仅限本次样本。",
        ]
    )
    return "\n\n".join(sections) + "\n"


def render_html(digest: str, *, combined: bool = False) -> str:
    body = markdown.markdown(digest, extensions=["tables"])
    channels = "GitHub · X · RSS · 抖音 · 小红书" if combined else "抖音　/　小红书"
    style = Path(__file__).with_suffix(".css").read_text(encoding="utf-8")
    title = digest.splitlines()[0].removeprefix("# ")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>{title}</title><style>{style}</style></head>
<body><main><header><b>Horizon</b><span>{channels}</span></header>
{body}
<footer>HORIZON　 /　 SocialDataX</footer></main></body></html>
"""
