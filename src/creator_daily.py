"""Collect international sources independently of the paid domestic search cache."""

import asyncio
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from dotenv import load_dotenv
from filelock import FileLock
from pydantic import BaseModel
from rich.console import Console

from .ai.client import create_ai_client
from .ai.creator_daily import compare_topics, screen_overseas, short_list
from .ai.social_daily import Review
from .ai.tokens import get_usage_snapshot, reset_usage
from .cli.icons import get_icons
from .common.files import atomic_write_text
from .models import Config, RSSSourceConfig, SourcesConfig, SourceType
from .processing.collection_window import collection_hours
from .processing.creator_insights import analyze
from .processing.deduplication import deduplication_url_key
from .scrapers.base import URL_IS_FALLBACK_KEY
from .scrapers.collector import FetchReport, SourceCollector
from .scrapers.rss import RSSScraper
from .scrapers.socialdatax import PLATFORM_NAMES
from .services.creator_daily import creator_intro
from .services.social_daily import (
    BEIJING,
    SearchSnapshot,
    curated_groups,
    render_digest,
    render_html,
)

OVERSEAS_SOURCES = Path("data/sources.overseas.json")


class OverseasSnapshot(BaseModel):
    at: datetime
    hours: int
    report: FetchReport


async def recover_feeds(
    snapshot: OverseasSnapshot, sources: SourcesConfig, console: Console
) -> None:
    """Retry public feeds once and use release Atom feeds when the GitHub API is unavailable."""
    since = snapshot.at - timedelta(hours=snapshot.hours)
    for outcome in snapshot.report.outcomes:
        if not outcome.failures:
            continue
        github = outcome.source_name == "GitHub"
        if github:
            repos = [
                f"{s.owner}/{s.repo}"
                for s in sources.github
                if s.type == "repo_releases"
            ]
            feeds = [
                RSSSourceConfig(
                    name=repo, url=f"https://github.com/{repo}/releases.atom"
                )
                for repo in repos
                if repo in outcome.failures
            ]
        elif outcome.source_name == "RSS Feeds":
            feeds = [s for s in sources.rss if s.name in outcome.failures]
        else:
            continue
        if not feeds:
            continue
        async with httpx.AsyncClient(timeout=20) as client:
            result = await RSSScraper(feeds, client).fetch(since)
        for item in result.items:
            if github:
                repo = item.metadata["feed_name"]
                item.source_type = SourceType.GITHUB
                item.metadata.update(repo=repo, tag=item.title)
                item.title = f"{repo} released {item.title}"
            outcome.items.append(item)
        for feed in feeds:
            if feed.name not in result.failures:
                del outcome.failures[feed.name]
                console.print(f"已通过公开订阅补齐 {feed.name}。")
        if not outcome.failures:
            outcome.status = "success" if outcome.items else "empty"
            outcome.error = None
        elif result.successful:
            outcome.status = "partial_failure"


def filter_snapshot(snapshot: OverseasSnapshot) -> None:
    since = snapshot.at - timedelta(hours=snapshot.hours)
    seen = set()
    ids = set()
    for outcome in snapshot.report.outcomes:
        unique = []
        for item in outcome.items:
            if item.metadata.get(URL_IS_FALLBACK_KEY):
                continue
            # Trending is a snapshot at collection time, not a newly published release.
            if (
                not item.metadata.get("trending_period")
                and not since <= item.published_at <= snapshot.at
            ):
                continue
            key = deduplication_url_key(str(item.url))
            if key in seen or item.id in ids:
                continue
            seen.add(key)
            ids.add(item.id)
            unique.append(item)
        outcome.items = unique
        if not unique and outcome.status == "success":
            outcome.status = "empty"


async def collect_overseas(
    config: Config, at: datetime, output: Path, console: Console
) -> OverseasSnapshot:
    sources = SourcesConfig.model_validate_json(OVERSEAS_SOURCES.read_bytes())
    targets = sources.enabled_target_counts()
    if not targets or set(targets) - {"github", "twitter", "rss"}:
        raise ValueError(
            "海外配置只支持 GitHub、Twitter 和 RSS，且至少需要一个有效来源。"
        )
    if "twitter" in targets and sources.twitter.mode == "socialdatax":
        console.print(
            f"X 预计查询 {targets['twitter']} 页，最多 {targets['twitter'] * 10} 积分。"
        )
    hours = collection_hours(config.collection.time_window_hours)
    since = at - timedelta(hours=hours)
    collector = SourceCollector(
        config.model_copy(update={"sources": sources}), console, get_icons("ascii")
    )
    report = await collector.fetch(since)
    result = OverseasSnapshot(at=at, hours=hours, report=report)
    await recover_feeds(result, sources, console)
    filter_snapshot(result)
    if not report.all_failed:
        atomic_write_text(
            output / f"{at.date()}.overseas.json", result.model_dump_json()
        )
    return result


async def build_digest(
    config: Config,
    domestic: SearchSnapshot,
    review: Review,
    abroad: OverseasSnapshot,
    page: Path,
    console: Console,
    *,
    reanalyze: bool,
) -> str:
    groups, _ = curated_groups(config, domestic.report, review)
    posts = [post for items in groups.values() for post in items]
    settings = config.processing.profile_settings.get("ai-creator")
    threshold = settings.threshold if settings and settings.threshold is not None else 5
    cache = page.with_suffix(".overseas.review.json")
    snapshot = page.with_suffix(".overseas.json")
    ratings = None
    if (
        not reanalyze
        and cache.exists()
        and cache.stat().st_mtime_ns >= snapshot.stat().st_mtime_ns
    ):
        ratings = Review.model_validate_json(cache.read_bytes())
        if set(ratings.ratings) != {item.id for item in abroad.report.items}:
            ratings = None
    reset_usage()
    client = create_ai_client(config.ai)
    try:
        if ratings is None:
            console.print(
                f"DeepSeek 正在筛选 {abroad.report.total_fetched} 条海外候选…"
            )
            ratings = await screen_overseas(
                client, abroad.report.items, config.ai.analysis_concurrency
            )
            atomic_write_text(cache, ratings.model_dump_json())
        stories = short_list(abroad.report.items, ratings, threshold)
        insights = await analyze(
            client, stories, posts, ratings, review, page, domestic.at.date(), console
        )
        console.print(f"正在比对 {len(stories)} 条海外资讯和 {len(posts)} 条国内作品…")
        excluded = {r["id"] for r in insights.get("cross_day", []) if r["hide"]}
        comparison = await compare_topics(
            client,
            stories,
            ratings,
            posts,
            review,
            groups=insights["groups"],
            excluded=excluded,
        )
        comparison.insights = insights
    except Exception as exc:
        raise RuntimeError(
            f"海外分析失败（{type(exc).__name__}）。已保存采集结果，可直接重试，不必加 --refresh。"
        ) from None
    usage = get_usage_snapshot()
    console.print(
        f"模型输入 {usage.total_input_tokens:,}，输出 {usage.total_output_tokens:,} tokens。"
    )
    intro = creator_intro(
        at=abroad.at,
        hours=abroad.hours,
        report=abroad.report,
        overseas=stories,
        overseas_review=ratings,
        domestic=posts,
        domestic_at=domestic.at,
        domestic_review=review,
        topics=comparison.topics,
        insights=insights,
    )
    hidden = {uid for group in insights["groups"] for uid in group["ids"][1:]}
    digest = render_digest(
        config,
        domestic.report,
        domestic.at,
        review=review,
        intro=intro,
        hidden=hidden | excluded,
        excluded=excluded,
    )
    atomic_write_text(page.with_suffix(".topics.json"), comparison.model_dump_json())
    return digest


def enhance_cached(day: str, console: Console) -> Path:
    """A replay must fail closed if a snapshot is absent, never fall through to paid search."""
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("日期格式为 YYYY-MM-DD")
    return integrate(
        Path("data/social-daily") / f"{day}.html",
        Path("data/creator-daily"),
        console,
        refresh=False,
        reanalyze=False,
        cached_only=True,
    )


def integrate(
    domestic_page: Path,
    output: Path,
    console: Console,
    *,
    refresh: bool,
    reanalyze: bool,
    cached_only: bool = False,
) -> Path:
    """Keep the international cache independent from the existing domestic report."""
    output.mkdir(parents=True, exist_ok=True)
    page = output / domestic_page.name
    snapshot = page.with_suffix(".overseas.json")
    search = domestic_page.with_suffix(".search.json")
    review_file = domestic_page.with_suffix(".review.json")
    with (
        FileLock(str(page) + ".lock", timeout=0),
        FileLock(str(domestic_page) + ".lock", timeout=0),
    ):
        if cached_only and (
            refresh or not all(p.is_file() for p in (snapshot, search, review_file))
        ):
            raise ValueError("缺少该日的采集或国内评分缓存，未发起采集。")
        if (
            not cached_only
            and not refresh
            and not reanalyze
            and page.exists()
            and all(
                not path.exists() or path.stat().st_mtime_ns <= page.stat().st_mtime_ns
                for path in (
                    domestic_page,
                    search,
                    review_file,
                    snapshot,
                    page.with_suffix(".overseas.review.json"),
                )
            )
        ):
            console.print("复用今日跨平台日报，不调用接口或模型。")
            return page
        if reanalyze and not snapshot.exists():
            console.print("今日尚无海外缓存，本次只重新分析国内作品。")
            return domestic_page
        load_dotenv(".env", encoding="utf-8-sig")
        config = Config.model_validate_json(
            Path("data/config.socialdatax.json").read_bytes()
        )
        domestic = SearchSnapshot.model_validate_json(search.read_bytes())
        review = Review.model_validate_json(review_file.read_bytes())
        if (
            set(review.ratings) != {i.id for i in domestic.report.items}
            or search.stat().st_mtime_ns > review_file.stat().st_mtime_ns
        ):
            raise ValueError("国内采集与分析记录不一致，请使用 --reanalyze 更新。")
        config.collection.time_window_hours = domestic.hours
        for platform in PLATFORM_NAMES:
            setattr(
                config.sources, platform.value, domestic.sources.get(platform.value)
            )
        if cached_only or (snapshot.is_file() and not refresh):
            abroad = OverseasSnapshot.model_validate_json(snapshot.read_bytes())
            console.print("复用海外采集结果，不重复查询 X。")
        else:
            abroad = asyncio.run(
                collect_overseas(config, datetime.now(BEIJING), output, console)
            )
            if abroad.report.all_failed:
                raise RuntimeError(
                    "海外来源暂时全部不可用，已保留国内日报及原有合并版。"
                )
        digest = asyncio.run(
            build_digest(
                config, domestic, review, abroad, page, console, reanalyze=reanalyze
            )
        )
        html = render_html(digest, combined=True)
        atomic_write_text(page.with_suffix(".md"), digest)
        atomic_write_text(page, html)
        return page
