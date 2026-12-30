"""Generate a local AI creator digest with DeepSeek editorial review."""

import argparse
import asyncio
import json
import os
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from filelock import FileLock, Timeout
from rich.console import Console

from .ai.client import create_ai_client
from .ai.social_daily import Review, pitch_stories, screen_posts
from .ai.tokens import get_usage_snapshot, reset_usage
from .cli.icons import get_icons
from .common.files import atomic_write_text
from .creator_daily import enhance_cached, integrate
from .monitor.archive import preserve_baseline
from .monitor.config import (
    Budget,
    MonitorConfig,
    configure,
    current_budget,
    estimate,
    DOMESTIC,
)
from .models import Config, SocialDataXConfig, configured_models
from .processing.collection_window import collection_hours
from .scrapers.collector import FetchReport, SourceCollector, SourceFetchOutcome
from .scrapers.socialdatax import PLATFORM_NAMES, parse_post
from .services.social_daily import (
    BEIJING,
    SearchSnapshot,
    curated_groups,
    render_digest,
    render_html,
)

DATA = Path("data")


async def collect_snapshot(
    config: Config, at: datetime, output: Path, console: Console
) -> SearchSnapshot:
    if not os.getenv("SOCIALDATAX_API_KEY", "").strip():
        raise ValueError(
            "请在项目根目录的 .env 中填写 SOCIALDATAX_API_KEY。可用 --demo 查看免费样例。"
        )
    options = MonitorConfig.load(output.parent)
    for p in DOMESTIC:
        source = getattr(config.sources, p, None)
        if source:
            configure(source, options, p)
    counts = config.sources.enabled_target_counts()
    if not counts or set(counts) - set(PLATFORM_NAMES):
        raise ValueError("请仅启用抖音或小红书数据源，并填写搜索关键词或博主名单。")
    hours = collection_hours(config.collection.time_window_hours)
    pages = sum(counts.values())
    console.print(
        f"本次最多查询 {pages} 页，按每页 10 积分估算约 {pages * 10} 积分，模型费用另计。"
    )
    collector = SourceCollector(config, console, get_icons("ascii"))
    report = await collector.fetch(at - timedelta(hours=hours))
    if report.all_failed:
        raise RuntimeError("全部查询失败，请检查上方错误。未写入日报。")
    snapshot = SearchSnapshot(
        at=at,
        hours=hours,
        report=report,
        sources={name: getattr(config.sources, name) for name in counts},
    )
    preserve_baseline(output.parent, at.date().isoformat())
    atomic_write_text(output / f"{at.date()}.search.json", snapshot.model_dump_json())
    return snapshot


def sample_report() -> tuple[Config, FetchReport, datetime]:
    """Use synthetic search results only on explicit --demo runs."""
    sample = json.loads((DATA / "socialdatax.sample.json").read_text(encoding="utf-8"))
    at = datetime.fromisoformat(sample["at"])
    config = Config.model_validate_json((DATA / "config.socialdatax.json").read_bytes())
    config.collection.time_window_hours = 24
    report = FetchReport()
    for platform, name in PLATFORM_NAMES.items():
        rows = sample[platform.value]
        source = SocialDataXConfig(enabled=True, keywords=[r["keyword"] for r in rows])
        setattr(config.sources, platform.value, source)
        outcome = SourceFetchOutcome(name, "success")
        for row in rows:
            item = parse_post(
                platform, source, row, row["keyword"], at - timedelta(days=1), at
            )
            if item:
                outcome.items.append(item)
        report.outcomes.append(outcome)
    return config, report, at


async def prepare_review(
    config: Config, at: datetime, output: Path, console: Console, reanalyze: bool
) -> tuple[SearchSnapshot, Review]:
    if not reanalyze and not os.getenv("SOCIALDATAX_API_KEY", "").strip():
        raise ValueError("请先在 .env 中配置 SOCIALDATAX_API_KEY。")
    for model in configured_models(config.ai):
        if not os.getenv(model.api_key_env, "").strip():
            raise ValueError(f"请在 .env 中配置 {model.api_key_env} 后再运行。")
    reset_usage()
    client = create_ai_client(config.ai)
    if reanalyze:
        path = output / f"{at.date()}.search.json"
        snapshot = SearchSnapshot.model_validate_json(path.read_bytes())
        config.collection.time_window_hours = snapshot.hours
        for platform in PLATFORM_NAMES:
            setattr(
                config.sources, platform.value, snapshot.sources.get(platform.value)
            )
        console.print("复用本地采集结果，不重新查询社交平台。")
    else:
        snapshot = await collect_snapshot(config, at, output, console)
    console.print(f"DeepSeek 正在筛选 {snapshot.report.total_fetched} 条候选作品…")
    try:
        review = await screen_posts(
            client, snapshot.report.items, config.ai.analysis_concurrency
        )
        _, selected = curated_groups(config, snapshot.report, review)
        posts = [i for items in selected.values() for i in items]
        console.print(f"精选 {len(posts)} 条，正在生成选题解读…")
        await pitch_stories(client, review, posts)
    except Exception as exc:
        # SDK errors may echo a provider response. Do not print credentials or raw prompts.
        status = getattr(exc, "status_code", None)
        detail = f"HTTP {status}" if status else type(exc).__name__
        raise RuntimeError(
            f"DeepSeek 分析失败（{detail}）。采集结果已保存，使用 --reanalyze 重试，不必重新采集。"
        ) from None
    atomic_write_text(output / f"{at.date()}.review.json", review.model_dump_json())
    usage = get_usage_snapshot()
    console.print(
        f"模型输入 {usage.total_input_tokens:,}，输出 {usage.total_output_tokens:,} tokens。"
    )
    return snapshot, review


def generate(
    *,
    demo: bool,
    refresh: bool,
    output: Path,
    console: Console,
    reanalyze: bool = False,
) -> Path:
    at = datetime.now(BEIJING)
    stem = "sample" if demo else at.date().isoformat()
    output.mkdir(parents=True, exist_ok=True)
    page = output / f"{stem}.html"
    with FileLock(str(page) + ".lock", timeout=0):
        if not demo and page.is_file() and not refresh and not reanalyze:
            console.print("复用今日抖音、小红书日报，不重复查询国内平台。")
            return page
        if demo:
            config, report, at = sample_report()
            review = None
        else:
            load_dotenv(".env", encoding="utf-8-sig")
            config = Config.model_validate_json(
                (DATA / "config.socialdatax.json").read_bytes()
            )
            # If collection succeeded but the model or renderer failed, a second click
            # should not repeat the paid searches.
            if not refresh and page.with_suffix(".search.json").is_file():
                reanalyze = True
            snapshot, review = asyncio.run(
                prepare_review(config, at, output, console, reanalyze)
            )
            report, at = snapshot.report, snapshot.at
        digest = render_digest(config, report, at, demo=demo, review=review)
        html = render_html(digest)
        atomic_write_text(page.with_suffix(".md"), digest)
        atomic_write_text(page, html)
        return page


def main() -> int:
    parser = argparse.ArgumentParser(
        description="GitHub、X、RSS、抖音和小红书 AI 创作者日报"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--enhance",
        metavar="YYYY-MM-DD",
        help="用指定日期的国内和海外缓存更新五平台分析，不查询 SocialDataX",
    )
    mode.add_argument(
        "--reanalyze",
        action="store_true",
        help="从今天的本地采集结果重新评分并生成分析",
    )
    mode.add_argument("--demo", action="store_true", help="用模拟数据离线生成样例")
    mode.add_argument(
        "--refresh", action="store_true", help="重新付费查询并更新今日日报"
    )
    mode.add_argument(
        "--refresh-overseas",
        action="store_true",
        help="复用国内日报，只更新海外渠道，X 再次计费",
    )
    parser.add_argument(
        "--domestic-only", action="store_true", help="只生成抖音、小红书日报"
    )
    parser.add_argument("--open", action="store_true", help="在默认浏览器中打开日报")
    args = parser.parse_args()
    console = Console(stderr=True, markup=False)
    if args.refresh_overseas and args.domestic_only:
        parser.error("--refresh-overseas 不能和 --domestic-only 同时使用")
    if args.enhance and args.domestic_only:
        parser.error("--enhance 用于五平台日报")
    guard = None
    try:
        if not (args.enhance or args.reanalyze or args.demo):
            opt = MonitorConfig.load(DATA)
            today = datetime.now(BEIJING).date().isoformat()
            local = DATA / "social-daily" / today
            domestic = args.refresh or not (
                local.with_suffix(".html").is_file()
                or local.with_suffix(".search.json").is_file()
            )
            abroad = not args.domestic_only and (
                args.refresh
                or args.refresh_overseas
                or not (DATA / "creator-daily" / (today + ".overseas.json")).is_file()
            )
            budget = Budget(opt.budget)
            budget.check(estimate(DATA, opt, domestic, abroad))
            guard = current_budget.set(budget)
        if args.enhance:
            page = enhance_cached(args.enhance, console)
            console.print(f"五平台日报已更新至 {page.resolve()}")
            if args.open:
                webbrowser.open(page.resolve().as_uri())
            return 0
        if (
            args.refresh_overseas
            and not (
                DATA / "social-daily" / f"{datetime.now(BEIJING).date()}.html"
            ).exists()
        ):
            raise ValueError("今天还没有国内日报，请先运行默认命令。")
        page = generate(
            demo=args.demo,
            refresh=args.refresh,
            reanalyze=args.reanalyze,
            output=DATA / "social-daily",
            console=console,
        )
        if not args.demo and not args.domestic_only:
            console.print(f"国内日报已保存到 {page.resolve()}")
            page = integrate(
                page,
                DATA / "creator-daily",
                console,
                refresh=args.refresh or args.refresh_overseas,
                reanalyze=args.reanalyze,
            )
    except Timeout:
        console.print("日报正在生成中，请勿重复运行。")
        return 1
    except (OSError, RuntimeError, ValueError) as exc:
        console.print(f"生成失败，{exc}")
        return 1
    finally:
        if guard is not None:
            current_budget.reset(guard)
    console.print(f"日报已保存到 {page.resolve()}")
    if args.open and not webbrowser.open(page.resolve().as_uri()):
        console.print("未能打开默认浏览器，请从上方路径打开日报。")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
