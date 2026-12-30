"""Network-free checks for five-source analysis, output, and dashboard controls."""

import asyncio
import json
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from io import StringIO

import httpx
import pytest
from aiohttp.test_utils import TestClient, TestServer
from rich.console import Console

from src import creator_daily, social_daily
from src.ai.social_daily import Review, Rating
from src.dashboard.jobs import command
from src.dashboard.library import snapshot, report_html, BEIJING
from src.dashboard.server import create_app
from src.dashboard.settings import read_settings, update_settings
from src.models import SourceType, ContentItem, TwitterConfig
from src.processing import creator_insights as ci
from src.processing.creator_history import Archive
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.scrapers.socialdatax import SocialDataXTwitterScraper


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "data"
    for folder in ("social-daily", "creator-daily", "summaries"):
        (root / folder).mkdir(parents=True)
    for name in (
        "config.socialdatax.json",
        "sources.overseas.json",
        "config.creator.json",
    ):
        (root / name).write_bytes(Path("data", name).read_bytes())
    return tmp_path


def test_management(workspace):
    def save(area, values):
        update_settings(
            workspace,
            {
                "area": area,
                "values": values,
                "revision": read_settings(workspace)["revision"],
            },
        )

    save("overseas", {"users": ["@Alice", "ALICE", " @bob "]})
    cfg = read_settings(workspace)["overseas"]
    assert cfg["users"] == ["Alice", "bob"] and cfg["keywords"]
    for invalid in (["https://x.com/Alice"], ["too long"], ["a" * 16], ["@"]):
        with pytest.raises(ValueError):
            save("overseas", {"users": invalid})
    save("analysis", {"history_days": 30, "web": False, "web_limit": 1})
    assert read_settings(workspace)["analysis"]["history_days"] == 30
    save("overseas", {"users": []})
    assert read_settings(workspace)["overseas"]["users"] == []
    with pytest.raises(ValueError):
        save("analysis", {"web_limit": 999})
    with pytest.raises(ValueError):
        command(workspace, {"kind": "creator", "mode": "enhance", "day": "../.env"})


def test_dashboard_insight_api(workspace):
    today = datetime.now(BEIJING).date().isoformat()
    page = workspace / "data/creator-daily" / today
    page.with_suffix(".md").write_text(
        "## 抖音精选\n\n### 01　Codex 编辑器\n\n*作者 · 12/28 20:00*\n\n自动补全内容\n",
        encoding="utf-8",
    )
    page.with_suffix(".articles.json").write_text(
        json.dumps({"rss:1": {"text": "original story"}}), encoding="utf-8"
    )

    async def check():
        async with TestClient(TestServer(create_app(workspace))) as client:
            headers = {"X-Horizon": "1"}
            result = await (
                await client.get("/api/history?q=Codex&days=1", headers=headers)
            ).json()
            assert result[0]["text"] == "自动补全内容"
            assert result[0]["report"] == f"creator/{today}"
            assert (
                await client.get("/api/history?q=Codex&days=366", headers=headers)
            ).status == 400
            assert (await client.get("/api/history?q=Codex")).status == 403
            endpoint = f"/api/article?id=rss:1&day={today}"
            assert (await (await client.get(endpoint, headers=headers)).json())[
                "text"
            ] == "original story"
            assert (
                await client.get("/api/article?day=../.env", headers=headers)
            ).status == 404
            assert (
                await client.post(
                    "/api/run",
                    headers={
                        **headers,
                        "Origin": str(client.make_url("/")).rstrip("/"),
                    },
                    json={"kind": "creator", "mode": "enhance", "day": today},
                )
            ).status == 400

    asyncio.run(check())


def test_cached_only_never_starts_a_collection(workspace, monkeypatch):
    monkeypatch.chdir(workspace)

    def unexpected(*args):
        pytest.fail("must not collect")

    monkeypatch.setattr(creator_daily, "collect_overseas", unexpected)
    with pytest.raises(ValueError, match="未发起采集"):
        creator_daily.enhance_cached("2026-12-28", Console(file=StringIO()))


def test_history_search_dates_and_duplicates(workspace):
    root = workspace / "data"
    for folder in ("social-daily", "creator-daily"):
        (root / folder / "2026-12-10.md").write_text(
            "# 日报\n\n## 抖音精选\n\n### 01　Codex 编辑器配置\n\n调整提示词模板\n",
            encoding="utf-8",
        )
    (root / "summaries/horizon-2026-12-08-zh.md").write_text(
        "### [Codex 团队发布](https://example.org/old)\n\n协作管理\n", encoding="utf-8"
    )
    (root / "social-daily/2026-12-11.md").write_text(
        "### 01 Codex today\n", encoding="utf-8"
    )
    archive = Archive(root, date(2026, 12, 11), 3)
    results = archive.search("Codex")
    assert len(results) == 2 and {r["day"] for r in results} == {
        "2026-12-08",
        "2026-12-10",
    }
    assert archive.search("提示词")[0]["report"] == "creator/2026-12-10"
    assert not archive.search("火星移民")


def test_followed_author_kept_on_keyword_collision(monkeypatch):
    monkeypatch.setenv("SOCIALDATAX_API_KEY", "test")
    now = datetime.now(timezone.utc)

    def handler(request):
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "post_id": "500",
                        "author": {"username": "alice"},
                        "text": "Codex setup",
                        "publish_time": int(now.timestamp()) - 1,
                    }
                ]
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            scraper = SocialDataXTwitterScraper(
                TwitterConfig(mode="socialdatax", users=["@Alice"], keywords=["Codex"]),
                client,
            )
            return await scraper.fetch(datetime(2023, 1, 1, tzinfo=timezone.utc))

    rows = asyncio.run(run()).items
    assert len(rows) == 1 and rows[0].metadata["tracked_user"] == "alice"


def test_dedup_reference_validation():
    for invalid in ([[1, 3]], [[1, 2], [1, 2]], [[2, 2]], [[True, 2]], [[1]]):
        with pytest.raises(ValueError):
            ci.validate_groups({"groups": invalid}, 2)
    assert ci.validate_groups({"groups": [[1, 2]]}, 2) == [[1, 2]]


class Editor:
    def __init__(self):
        self.seen = []

    async def complete(self, *, user, system, **kwargs):
        data = json.loads(user)
        self.seen.append(data)
        if "article" in data:
            assert "重要结论" in data["article"]
            return json.dumps({"summary": "正文中的重要结论"})
        if "candidates" in data:
            return json.dumps({"groups": [[1, 2]]})
        if "evidence" in data:
            return json.dumps({"summary": "官方背景信息", "sources": [1]})
        assert "正文中的重要结论" in user
        return json.dumps(
            {
                "topics": [
                    {
                        "title": "编辑器的变化",
                        "relation": "same",
                        "overseas": 1,
                        "domestic": [1],
                        "analysis": "两个来源有同题记录",
                        "plan": "用相同的文档测试",
                    }
                ]
            }
        )


def test_cached_enhance(workspace, monkeypatch):
    root = workspace / "data"
    cfg, report, at = social_daily.sample_report()
    day = at.date().isoformat()
    domestic = root / "social-daily" / day
    overseas = root / "creator-daily" / day

    def save(path, value):
        path.write_text(value.model_dump_json(), encoding="utf-8")

    save(
        domestic.with_suffix(".search.json"),
        social_daily.SearchSnapshot(
            at=at,
            hours=24,
            report=report,
            sources={k: getattr(cfg.sources, k) for k in ("douyin", "xiaohongshu")},
        ),
    )

    def review(items):
        return Review(
            ratings={
                x.id: Rating(
                    n=n,
                    kind="useful",
                    score=8,
                    title="Codex 工具对比",
                    summary="试用 Codex",
                )
                for n, x in enumerate(items, 1)
            }
        )

    save(domestic.with_suffix(".review.json"), review(report.items))
    story = ContentItem(
        id="rss:1",
        source_type=SourceType.RSS,
        url="https://example.org/rssitem",
        title="Codex",
        metadata={"feed_name": "Test"},
        published_at=at,
        content="Only a teaser",
    )
    save(
        overseas.with_suffix(".overseas.json"),
        creator_daily.OverseasSnapshot(
            at=at,
            hours=24,
            report=FetchReport(
                [SourceFetchOutcome("RSS Feeds", "success", items=[story])]
            ),
        ),
    )
    save(overseas.with_suffix(".overseas.review.json"), review([story]))
    editor = Editor()

    async def extract(self, url, client):
        return "x" * 700 + "重要结论"

    async def search(self, args):
        return [
            {
                "title": "Docs",
                "text": "Docs snippet",
                "url": "https://example.org/source",
            },
            {"title": "Unsafe", "url": "javascript:oops", "text": "bad"},
        ]

    monkeypatch.setattr(ci.TrafilaturaExtractor, "extract", extract)
    monkeypatch.setattr(ci.WebSearchTool, "execute", search)
    monkeypatch.setattr(creator_daily, "create_ai_client", lambda _: editor)
    monkeypatch.setattr(creator_daily, "load_dotenv", lambda *a, **kw: None)
    monkeypatch.chdir(workspace)
    (root / "summaries/horizon-2026-01-01-zh.md").write_text(
        "### [Codex 早期发布](https://example.org/before)\n\n工具对比", encoding="utf-8"
    )
    archive_id = f"horizon-{at.date() - timedelta(days=1)}-zh"
    (root / "summaries/horizon-2026-01-01-zh.md").rename(
        root / f"summaries/{archive_id}.md"
    )
    assert command(workspace, {"kind": "creator", "mode": "enhance", "day": day})[
        -2:
    ] == ["--enhance", day]
    page = creator_daily.enhance_cached(day, Console(file=StringIO()))
    html = page.read_text(encoding="utf-8")
    for value in (
        "主题去重",
        "正文中的重要结论",
        "官方背景信息",
        "https://example.org/source",
        "Codex 早期发布",
    ):
        assert value in html
    assert "javascript:" not in html
    assert f'data-report="general/{archive_id}"' in report_html(page.with_suffix(".md"))
    state = snapshot(workspace, day)
    assert state["insights"]["groups"][0]["ids"][0] == "rss:1"
    assert state["insights"]["articles"][0]["chars"] > 400
    assert state["insights"]["history"] and state["insights"]["web"]
    assert state["canEnhance"]
    assert len(state["items"]) == len(report.items) + 1

    async def no_second_fetch(*args):
        pytest.fail("replay must reuse the cached article")

    monkeypatch.setattr(ci.TrafilaturaExtractor, "extract", no_second_fetch)
    creator_daily.enhance_cached(day, Console(file=StringIO()))
    assert snapshot(workspace, day)["insights"]["articles"]


def test_failed_enrichment_does_not_hide_originals(workspace, monkeypatch):
    class Unavailable:
        async def complete(self, **kwargs):
            raise TimeoutError

    async def extract(self, url, client):
        return "正文内容" if url.endswith("/a") else None

    async def no_links(self, args):
        return []

    monkeypatch.setattr(ci.TrafilaturaExtractor, "extract", extract)
    monkeypatch.setattr(ci.WebSearchTool, "execute", no_links)
    now = datetime.now(BEIJING)
    stories = [
        ContentItem(
            id=k,
            source_type=SourceType.RSS,
            url="https://example.org/" + k,
            title=k,
            published_at=now,
        )
        for k in "ab"
    ]
    ratings = Review(
        ratings={
            k: Rating(n=n, kind="useful", title=k, score=9, summary="原摘要")
            for n, k in enumerate("ab", 1)
        }
    )
    page = workspace / "data/creator-daily" / f"{now.date()}.html"
    result = asyncio.run(
        ci.analyze(
            Unavailable(),
            stories,
            [],
            ratings,
            Review(ratings={}),
            page,
            now.date(),
            Console(file=StringIO()),
        )
    )
    assert result["dedup_failed"] and not result["groups"] and not result["web"]
    assert result["queries"] == 2 and len(result["issues"]) == 5
    assert (
        result["articles"][0]["chars"] == 4 and result["articles"][0]["summary"] is None
    )
    assert all(r.summary == "原摘要" for r in ratings.ratings.values())


def test_long_articles_include_middle_and_end():
    text = "开头" + "a" * 15000 + "中段" + "b" * 15000 + "结尾"
    excerpt = ci._article_input(text)
    assert all(word in excerpt for word in ("开头", "中段", "结尾"))
    assert len(excerpt) < 18100


def test_web_rejects_unverified_citations():
    class Search:
        async def execute(self, args):
            return [
                {"url": "https://example.org/story", "text": "current article"},
                {"url": "https://example.org/extra", "text": "source"},
            ]

    class WrongCitation:
        async def complete(self, **kwargs):
            assert len(json.loads(kwargs["user"])["evidence"]) == 1
            return '{"summary":"claim","sources":[2]}'

    item = ContentItem(
        id="rss:2",
        source_type=SourceType.RSS,
        url="https://example.org/story",
        title="Article",
        published_at=datetime.now(timezone.utc),
    )
    with pytest.raises(ValueError):
        asyncio.run(ci.investigate(WrongCitation(), item, "Article", Search()))


def test_comparison_uses_top_member_and_restores_source_numbers():
    class Compare:
        async def complete(self, **kwargs):
            payload = json.loads(kwargs["user"])
            assert [r["title"] for r in payload["overseas"]] == ["b", "c"]
            assert [r["title"] for r in payload["domestic"]] == ["e"]
            return json.dumps(
                {
                    "topics": [
                        {
                            "title": "comparison",
                            "relation": "same",
                            "overseas": 2,
                            "domestic": [1],
                            "analysis": "matched",
                            "plan": "try",
                        }
                    ]
                }
            )

    rows = [
        ContentItem(
            id=k,
            source_type=SourceType.RSS,
            url=f"https://example.org/{k}",
            title=k,
            published_at=datetime.now(timezone.utc),
        )
        for k in "abcde"
    ]
    review = Review(
        ratings={
            k: Rating(n=n, kind="useful", score=8, title=k, summary=k)
            for n, k in enumerate("abcde", 1)
        }
    )
    result = asyncio.run(
        creator_daily.compare_topics(
            Compare(),
            rows[:3],
            review,
            rows[3:],
            review,
            groups=[{"ids": ["e", "b", "a", "d"]}],
        )
    )
    assert result.topics[0].overseas == 3 and result.topics[0].domestic == [2]
    result.check_references()
