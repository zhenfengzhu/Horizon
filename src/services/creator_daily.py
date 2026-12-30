"""Reader-facing source comparison and international highlights."""

from collections import defaultdict
from datetime import datetime

from ..ai.creator_daily import Topic
from ..ai.social_daily import Review
from ..ai.summarizer import _safe_url
from ..models import ContentItem, SourceType
from ..scrapers.collector import FetchReport
from ..scrapers.socialdatax import PLATFORM_NAMES
from .social_daily import BEIJING, _link, _text

_CHANNELS = {
    SourceType.GITHUB: "GitHub",
    SourceType.TWITTER: "X / Twitter",
    SourceType.RSS: "RSS",
}
_RELATIONS = {
    "same": "国内已有同题",
    "related": "国内有相近需求",
    "unseen": "国内样本未见同题",
}


def _source(item: ContentItem) -> str:
    if item.source_type == SourceType.GITHUB:
        return "GitHub · " + item.metadata.get("repo", item.title)
    if item.source_type == SourceType.TWITTER:
        return ("X 追踪 · @" if item.metadata.get("tracked_user") else "X · @") + (
            item.author or ""
        ).lstrip("@")
    if item.source_type in PLATFORM_NAMES:
        return PLATFORM_NAMES[item.source_type]
    return item.metadata.get("feed_name", "RSS")


def _highlight(item: ContentItem, review: Review) -> str:
    rating = review.ratings[item.id]
    meta = item.metadata
    if meta.get("trending_period"):
        stars = meta.get("stars_period")
        when = f"趋势榜 · 新增 {stars:,} 星" if isinstance(stars, int) else "趋势榜"
    else:
        when = item.published_at.astimezone(BEIJING).strftime("%m/%d %H:%M")
    return f"- **{_text(_source(item))} · {when}** {_link(item, rating.title, False)}　{_text(rating.summary)}"


def _release_notes(report: FetchReport) -> list[str]:
    releases = defaultdict(list)
    for item in report.items:
        if item.source_type == SourceType.GITHUB and item.metadata.get("tag"):
            releases[item.metadata["repo"]].append(item)
    rows = []
    for repo, items in releases.items():
        latest = max(items, key=lambda i: i.published_at)
        version = _link(latest, latest.metadata["tag"], False)
        rows.append(f"{_text(repo)} 有 {len(items)} 条版本记录，最新一条为 {version}。")
    return ["*版本跟踪*　" + "".join(rows)] if rows else []


def insight_sections(info, items, ratings):
    by_id = {i.id: i for i in items}
    lines = []

    def ref(uid):
        item = by_id[uid]
        return _link(item, f"{_source(item)} · {ratings[uid].title}", False)

    def evidence(row):
        url = _safe_url(row.get("url"))
        return f"[{_text(row['title'])}]({url})" if url else _text(row["title"])

    repeats = info.get("cross_day", [])
    dropped = sum(row["hide"] for row in repeats)
    if info.get("cross_days"):
        lines.extend(
            [
                "## 跨天去重",
                f"对照此前 {info['cross_days']} 天的入选内容，折叠 {dropped} 条重复作品，保留 {len(repeats) - dropped} 条版本更新。原始记录可在后台查看。",
            ]
        )
        for row in repeats[:8]:
            lines.append(
                f"- {row['reason']} · {row['day']}　"
                + evidence(dict(title=row["prior"], url=row["url"]))
            )
    if info.get("research"):
        lines.append("## 评论需求与视频口播")
        for row in info["research"]:
            lines.append(f"**{ref(row['id'])}**")
            if row["video"]:
                lines.append("口播摘要　" + _text(row["video"]))
            for n in row["needs"]:
                lines.append(
                    f"- {_text(n['need'])}（{n['count']} 条评论样本）　{_text(n['idea'])}"
                )
    if info.get("growth"):
        lines.append("## 互动变化（最近两次采样）")
        for g in info["growth"]:
            lines.append(
                f"- {ref(g['id'])}　{g['hours']} 小时内互动 {g['total']:+d}，每小时 {g['per_hour']:+g} 次"
            )
    if info.get("options", {}).get("dedup") and not info.get("dedup_failed"):
        groups = info["groups"]
        merged = sum(len(g["ids"]) - 1 for g in groups)
        lines.extend(
            [
                "## 五平台 AI 主题去重",
                f"{len(items) - dropped} 条入选内容中有 {len(groups)} 组同题报道，合并后保留 {len(items) - dropped - merged} 个主题。平台统计按原始入选数计算。",
            ]
        )
        for group in groups:
            lines.extend(
                [
                    f"**{_text(group['title'])}**",
                    "　·　".join(ref(uid) for uid in group["ids"]),
                ]
            )
    if info.get("articles"):
        lines.append("## RSS 正文解读")
        for article in info["articles"]:
            label = "订阅正文" if article.get("source") == "rss_feed" else "网页正文"
            if article["sampled"]:
                label += "（分段取样）"
            summary = article["summary"] or "已缓存正文，可在管理后台阅读。"
            lines.append(
                f"- {ref(article['id'])} · {label} {article['chars']:,} 字　{_text(summary)}"
            )
    if info.get("history"):
        lines.append("## 关联历史日报")
        for match in info["history"]:
            lines.append(f"**{ref(match['id'])}**")
            entries = []
            for hit in match["links"]:
                kind, name = hit["report"].split("/", 1)
                directory = {
                    "creator": "creator-daily",
                    "domestic": "social-daily",
                    "general": "summaries",
                }[kind]
                entries.append(
                    f"- [{hit['day']} 日报](../{directory}/{name}.md)　{evidence(hit)}　{_text(hit['text'][:110])}"
                )
            lines.append("\n".join(entries))
    if info.get("web"):
        lines.extend(
            [
                "## 联网背景调查",
                f"检索日期　{info.get('web_date', '')}　以下内容依据搜索结果摘要整理，详情请核对所列来源。",
            ]
        )
        for row in info["web"]:
            lines.extend(
                [
                    f"**{ref(row['id'])}**",
                    _text(row["summary"]),
                    "参考资料　" + "　·　".join(evidence(s) for s in row["sources"]),
                ]
            )
    if info.get("issues"):
        lines.append("## 补充分析记录")
        lines.extend(f"- {_text(msg)}" for msg in info["issues"])
    return lines


def creator_intro(
    *,
    at: datetime,
    hours: int,
    report: FetchReport,
    overseas: list[ContentItem],
    overseas_review: Review,
    domestic: list[ContentItem],
    domestic_at: datetime,
    domestic_review: Review,
    topics: list[Topic],
    insights: dict | None = None,
) -> list[str]:
    at = at.astimezone(BEIJING)
    domestic_at = domestic_at.astimezone(BEIJING)
    sections = [
        f"# AI 创作者日报　{domestic_at:%Y.%m.%d}",
        f"北京时间　海外采集 {at:%H:%M} · 国内采集 {domestic_at:%H:%M}　"
        f"*海外入选 {len(overseas)} 条 · 国内入选 {len(domestic)} 条*",
    ]
    if topics:
        sections.extend(
            [
                "## 跨平台选题",
                "国内讨论仅指本次抖音、小红书样本。以下方案供选题参考，实际效果有待验证。",
            ]
        )
    else:
        sections.append("本次缺少可供对照的入选材料，暂不生成跨平台选题。")
    for n, topic in enumerate(topics, 1):
        item = overseas[topic.overseas - 1]
        links = [
            _link(
                item,
                f"{_source(item)} · {overseas_review.ratings[item.id].title}",
                False,
            )
        ]
        for ref in topic.domestic:
            post = domestic[ref - 1]
            label = f"{PLATFORM_NAMES[post.source_type]} · {domestic_review.ratings[post.id].title}"
            links.append(_link(post, label, False))
        sections.extend(
            [
                f"### {n:02d}　{_text(topic.title)}",
                f"*{_RELATIONS[topic.relation]}*　{_text(topic.analysis)}",
                f"*怎么做*　{_text(topic.plan)}",
                "*查看原文*　" + "　·　".join(links),
            ]
        )
    sections.extend(
        [
            "## 海外 AI 动态",
            f"近 {hours} 小时的更新与 GitHub 趋势榜共 {report.total_fetched} 条候选，每个渠道展示最多 3 条。"
            "上榜时间不代表发布时间。来源按平台划分，X 帖子仅代表作者观点。",
        ]
    )
    for outcome in report.outcomes:
        if outcome.status in {"failure", "partial_failure"}:
            missing = _text("、".join(outcome.failures) or "全部目标")
            sections.append(
                f"> **采集不完整**　{_text(outcome.source_name)} · {missing} 查询失败。"
            )
    cited = {overseas[t.overseas - 1].id for t in topics}
    info = insights or {}
    hidden = {uid for group in info.get("groups", []) for uid in group["ids"][1:]}
    hidden.update(r["id"] for r in info.get("cross_day", []) if r["hide"])
    for channel, name in _CHANNELS.items():
        items = [i for i in overseas if i.source_type == channel]
        candidates = sum(i.source_type == channel for i in report.items)
        sections.append(f"### {name}　{len(items)} / {candidates} 条入选")
        if items:
            # Pin citations before filling remaining slots in score order.
            highlights = sorted(
                (i for i in items if i.id not in hidden),
                key=lambda i: i.id not in cited,
            )[:3]
            sections.append(
                "\n".join(_highlight(i, overseas_review) for i in highlights)
                or "同题内容已合并。"
            )
        if channel == SourceType.GITHUB:
            sections.extend(_release_notes(report))
    sections.extend(
        insight_sections(
            info,
            overseas + domestic,
            {**overseas_review.ratings, **domestic_review.ratings},
        )
    )
    return sections
