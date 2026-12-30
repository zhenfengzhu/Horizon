"""Build the read-only dashboard from Horizon's dated, local artifacts."""

import json
import re
from datetime import datetime, timezone, timedelta, date
from pathlib import Path

import markdown
from bs4 import BeautifulSoup

from ..common.url_security import validate_http_url
from ..mcp.run_store import RUN_ID_RE, STAGES

BEIJING = timezone(timedelta(hours=8))
REPORTS = {
    "weekly": ("weekly", r"(\d{4}-\d\d-\d\d)"),
    "creator": ("creator-daily", r"(\d{4}-\d\d-\d\d)"),
    "domestic": ("social-daily", r"(\d{4}-\d\d-\d\d)"),
    "general": (
        "summaries",
        r"horizon-(\d{4}-\d\d-\d\d)-([a-zA-Z]{2,8}(?:[-_][\w]{1,8})*)",
    ),
}
PLATFORMS = {
    "抖音": "douyin",
    "小红书": "xiaohongshu",
    "RSS Feeds": "rss",
    "GitHub": "github",
    "Twitter": "twitter",
}


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return {} if default is None else default


def safe_url(value):
    try:
        return validate_http_url(str(value))
    except ValueError:
        return ""


def modified(path):
    return datetime.fromtimestamp(path.stat().st_mtime, BEIJING).strftime(
        "%Y-%m-%d %H:%M"
    )


def catalog(root):
    """Only known report names are reachable, never a path supplied by a client."""
    for kind, (folder, pattern) in REPORTS.items():
        directory = root / "data" / folder
        for path in directory.glob("*.md"):
            match = re.fullmatch(pattern, path.stem)
            sample = path.stem == "sample" and kind == "domestic"
            if not (sample or match) or not path.resolve().is_relative_to(
                directory.resolve()
            ):
                continue
            stamp = modified(path)
            yield (
                path,
                dict(
                    id=f"{kind}/{path.stem}",
                    kind="demo" if sample else kind,
                    day=stamp[:10] if sample else match[1],
                    time=stamp,
                    language=match[2] if kind == "general" else "zh",
                ),
            )
    for run in runs(root):
        for path in (root / "data/mcp-runs" / run["id"]).glob("summary-*.md"):
            if (
                re.fullmatch(r"summary-[a-zA-Z0-9_-]+", path.stem)
                and not path.is_symlink()
            ):
                stamp = modified(path)
                yield (
                    path,
                    dict(
                        id=f"mcp/{run['id']}/{path.stem}",
                        kind="mcp",
                        day=stamp[:10],
                        time=stamp,
                        language=path.stem[8:],
                    ),
                )


def runs(root):
    rows = []
    for path in (root / "data/mcp-runs").glob("*/meta.json"):
        folder = path.parent
        if folder.is_symlink() or not RUN_ID_RE.fullmatch(folder.name):
            continue
        meta = read_json(path)
        if meta.get("run_id") != folder.name:
            continue
        rows.append(
            dict(
                id=folder.name,
                time=modified(path),
                status=meta.get("fetch_status"),
                stages={
                    k: meta.get(k + "_count")
                    for k, f in STAGES.items()
                    if (folder / f).is_file()
                },
            )
        )
    return sorted(rows, key=lambda r: r["time"], reverse=True)


def report_html(path):
    # Reports can contain external content. Only render a subset of Markdown markup.
    source = markdown.markdown(
        path.read_text(encoding="utf-8-sig"), extensions=["tables", "fenced_code"]
    )
    doc = BeautifulSoup(source, "html.parser")
    allowed = set(
        "p h1 h2 h3 h4 h5 h6 ul ol li table thead tbody tr th td em b strong pre code br hr blockquote a".split()
    )
    for tag in doc.find_all(True):
        if tag.name not in allowed:
            tag.unwrap()
            continue
        href = safe_url(tag.get("href", "")) if tag.name == "a" else ""
        if tag.name == "a" and not href:
            local = re.fullmatch(
                r"\.\./(creator-daily|social-daily|summaries)/([\w-]+)\.md",
                tag.get("href", ""),
            )
            if local:
                kind = {
                    "creator-daily": "creator",
                    "social-daily": "domestic",
                    "summaries": "general",
                }[local[1]]
                tag.attrs = {"data-report": f"{kind}/{local[2]}", "href": "#reports"}
                continue
        tag.attrs = (
            dict(href=href, target="_blank", rel="noopener noreferrer") if href else {}
        )
    return str(doc)


def compact(item):
    meta = item.get("metadata") or {}
    return dict(
        id=item.get("id"),
        platform=item.get("source_type"),
        title=item.get("title", ""),
        url=safe_url(item.get("url")),
        author=item.get("author") or meta.get("feed_name") or "",
        text=(item.get("content") or "")[:1200],
        published=item.get("published_at"),
        keywords=meta.get("keywords", []),
        format=meta.get("content_type"),
        tracked=meta.get("tracked_user"),
        authorId=meta.get("author_id"),
        metrics={
            k: v
            for k, v in meta.items()
            if k
            in (
                "like_count",
                "collect_count",
                "comment_count",
                "share_count",
                "favorite_count",
                "retweet_count",
                "reply_count",
                "stars_total",
                "stars_period",
            )
            and isinstance(v, (int, float))
        },
    )


def stage_items(root, run_id, stage):
    if stage not in STAGES or run_id not in {
        r["id"] for r in runs(root) if stage in r["stages"]
    }:
        raise ValueError("找不到该阶段记录")
    rows = []
    for item in read_json(root / "data/mcp-runs" / run_id / STAGES[stage], []):
        processing = item.get("processing") or {}
        analysis = processing.get("analysis") or {}
        artifacts = processing.get("artifacts") or {}
        localized = artifacts.get("zh") or next(iter(artifacts.values()), {})
        rows.append(
            dict(
                **compact(item),
                score=analysis.get("score"),
                reason=analysis.get("reason"),
                enriched="\n".join(
                    b.get("content", "")
                    for b in localized.get("blocks", [])
                    if b.get("content")
                ),
            )
        )
    return rows


def records(data, day):
    domestic, abroad = data / "social-daily", data / "creator-daily"

    def current(path, *inputs):
        if not path.is_file() or any(
            p.is_file() and p.stat().st_mtime_ns > path.stat().st_mtime_ns
            for p in inputs
        ):
            return {}
        return read_json(path)

    search = domestic / f"{day}.search.json"
    overseas = abroad / f"{day}.overseas.json"
    local_review = domestic / f"{day}.review.json"
    overseas_review = abroad / f"{day}.overseas.review.json"
    cross = current(
        abroad / f"{day}.topics.json", search, overseas, local_review, overseas_review
    )
    local = current(local_review, search)
    cached = [
        (search, local, "domestic"),
        (overseas, current(overseas_review, overseas), "overseas"),
    ]
    config = read_json(data / "config.socialdatax.json")
    threshold = (
        config.get("processing", {})
        .get("profile_settings", {})
        .get("ai-creator", {})
        .get("threshold", 5)
    )
    if threshold is None:
        threshold = 5
    featured = set(local.get("references", []))
    items, topics, sources = [], [], []
    for path, review, group in cached:
        raw = read_json(path)
        ratings = review.get("ratings", {})
        ids = set(cross.get(group, []))
        for outcome in raw.get("report", {}).get("outcomes", []):
            sources.append(
                dict(
                    id=PLATFORMS.get(outcome["source_name"]),
                    status=outcome["status"],
                    at=raw.get("at"),
                    count=len(outcome["items"]),
                )
            )
            for item in outcome["items"]:
                row = compact(item)
                rating = ratings.get(row["id"], {})
                eligible = (
                    rating.get("kind") == "useful"
                    and rating.get("score", 0) >= threshold
                )
                row.update(
                    title=rating.get("title") or row["title"],
                    original=row["title"],
                    summary=rating.get("summary", ""),
                    score=rating.get("score"),
                    selected=(row["id"] in ids if group in cross else eligible),
                    featured=row["id"] in featured,
                    kind=rating.get("kind", "pending"),
                )
                items.append(row)

    def references(pool, refs):
        return [pool[n - 1] for n in refs if isinstance(n, int) and 1 <= n <= len(pool)]

    for topic in cross.get("topics", []):
        refs = references(cross.get("overseas", []), [topic.get("overseas")])
        refs += references(cross.get("domestic", []), topic.get("domestic", []))
        topics.append(
            dict(
                title=topic["title"],
                why=topic["analysis"],
                plan=topic["plan"],
                type=topic["relation"],
                refs=refs,
            )
        )
    for topic in local.get("ideas", []):
        topics.append(
            {
                **topic,
                "type": "local",
                "refs": references(local.get("references", []), topic["refs"]),
            }
        )
    insights = cross.get("insights", {})
    for section in insights.get("web", []):
        for link in section.get("sources", []):
            link["url"] = safe_url(link.get("url"))
    for section in insights.get("history", []):
        for link in section.get("links", []):
            link["url"] = safe_url(link.get("url"))
    return dict(
        items=items,
        topics=topics,
        sources=sources,
        insights=insights,
        canEnhance=can_enhance(data, day),
    )


def can_enhance(data, day):
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return False
    search = data / "social-daily" / f"{day}.search.json"
    review = data / "social-daily" / f"{day}.review.json"
    abroad = data / "creator-daily" / f"{day}.overseas.json"
    return (
        all(p.is_file() for p in (search, review, abroad))
        and review.stat().st_mtime_ns >= search.stat().st_mtime_ns
    )


def snapshot(root: Path, day: str):
    today = datetime.now(BEIJING).date().isoformat()
    data = root / "data"
    reports = sorted(
        (entry for _, entry in catalog(root)),
        key=lambda x: (x["day"], x["time"]),
        reverse=True,
    )
    days = {r["day"] for r in reports if r["kind"] in ("domestic", "creator")}
    for folder, suffix in (
        ("social-daily", ".search.json"),
        ("creator-daily", ".overseas.json"),
    ):
        days.update(
            p.name[:10]
            for p in (data / folder).glob("????-??-??" + suffix)
            if re.fullmatch(r"\d{4}-\d\d-\d\d", p.name[:10])
        )
    day = date.fromisoformat(day).isoformat() if day else max(days, default=today)
    return dict(
        day=day,
        today=today,
        days=sorted(days, reverse=True),
        reports=reports,
        runs=runs(root),
        **records(data, day),
    )
