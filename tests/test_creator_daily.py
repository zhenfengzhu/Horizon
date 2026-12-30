"""Offline integration tests for the international sources and creator digest."""

import asyncio
import json
from datetime import datetime, timedelta, UTC
from io import StringIO
from pathlib import Path

import httpx
import pytest
from bs4 import BeautifulSoup
from rich.console import Console

from src import creator_daily, social_daily
from src.ai.creator_daily import compare_topics
from src.ai.social_daily import Rating, Review
from src.models import Config, ContentItem, SourceType, TwitterConfig, SourcesConfig
from src.scrapers.collector import SourceCollector, FetchReport, SourceFetchOutcome
from src.scrapers.socialdatax import SocialDataXTwitterScraper


def test_x_search_and_profile_isolation(monkeypatch):
    now = datetime.now(UTC)
    post = {
        "post_id": "12",
        "text": "Claude Code experiment",
        "author": {"username": "ai_lab"},
        "publish_time": int(now.timestamp()) - 5,
        "like_count": 23,
        "post_url": "https://invalid.example",
    }
    calls = []

    def handler(request):
        assert request.headers["authorization"] == "Bearer test"
        assert request.url.host == "mcp.socialdatax.com"
        params = json.loads(request.content)
        calls.append((request.url.path, params))
        if params.get("keyword") == "bad":
            return httpx.Response(200, json={"code": 1001})
        return httpx.Response(
            200,
            json={
                "items": [
                    post,
                    {**post, "post_id": "13", "reply_to_post_id": "123"},
                    {**post, "post_id": "14", "publish_time": int(now.timestamp()) - 86401},
                    {**post, "post_id": "15", "publish_time": int(now.timestamp()) + 300},
                ],
                "next_page_token": "do-not-use",
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            cfg = TwitterConfig(
                mode="socialdatax", users=["@ai_lab"], keywords=["Claude Code", "bad", "Claude Code"]
            )
            return await SocialDataXTwitterScraper(cfg, client).fetch(now - timedelta(days=1))

    monkeypatch.setenv("SOCIALDATAX_API_KEY", "test")
    result = asyncio.run(run())
    assert len(calls) == 3
    assert calls[0][0].endswith("/x/user/post/list") and calls[0][1]["username"] == "ai_lab"
    assert calls[1][0].endswith("/x/post/search") and calls[1][1]["keyword"] == "Claude Code"
    assert result.status == "partial_failure" and result.successful == 2
    (item,) = result.items
    assert str(item.url) == "https://x.com/ai_lab/status/12" and item.metadata["favorite_count"] == 23
    assert item.source_type == SourceType.TWITTER


def test_collect_no_paid_domestic_search(monkeypatch, tmp_path):
    now = datetime.now(UTC)
    item = ContentItem(
        id="rss:feed:one", url="https://example.org/a", source_type="rss", title="Claude", published_at=now
    )

    async def fetch(self, since):
        assert set(self.config.sources.enabled_target_counts()) == {"github", "twitter", "rss"}
        assert since == now - timedelta(hours=24)
        return FetchReport(
            [
                SourceFetchOutcome(
                    "RSS Feeds",
                    "success",
                    items=[
                        item,
                        item.model_copy(update={"id": "rss:feed:two"}),
                        item.model_copy(
                            update={
                                "id": "future",
                                "url": "https://example.org/b",
                                "published_at": now + timedelta(hours=1),
                            }
                        ),
                    ],
                )
            ]
        )

    monkeypatch.setattr(SourceCollector, "fetch", fetch)
    config = Config.model_validate_json(Path("data/config.socialdatax.json").read_bytes())
    saved = asyncio.run(creator_daily.collect_overseas(config, now, tmp_path, Console(file=StringIO())))
    assert saved.report.items == [item]
    assert set(config.sources.enabled_target_counts()) == {"douyin", "xiaohongshu"}
    assert (
        creator_daily.OverseasSnapshot.model_validate_json(
            next(tmp_path.glob("*.overseas.json")).read_bytes()
        )
        == saved
    )


def test_public_feeds_recover_only_missing_unpaid_targets(monkeypatch):
    now = datetime.now(UTC)
    sources = SourcesConfig.model_validate_json(creator_daily.OVERSEAS_SOURCES.read_bytes())
    github = SourceFetchOutcome("GitHub", "partial_failure", failures={"openai/codex": "403"})
    rss = SourceFetchOutcome("RSS Feeds", "partial_failure", failures={"Google AI": "timeout"})
    twitter = SourceFetchOutcome("Twitter", "failure", failures={"keyword:Codex": "timeout"})
    snapshot = creator_daily.OverseasSnapshot(at=now, hours=24, report=FetchReport([github, rss, twitter]))
    requested = []

    def send(request):
        requested.append(str(request.url))
        assert request.method == "GET" and "authorization" not in request.headers
        if request.url.host != "github.com":
            return httpx.Response(502)
        return httpx.Response(
            200,
            text=f"""<feed xmlns="http://www.w3.org/2005/Atom">
        <title>OpenAI</title><entry><title>v1.0</title><updated>{now.isoformat()}</updated>
        <link href="https://github.com/openai/codex/releases/tag/v1.0"/>
        <id>release</id><summary>Features</summary></entry></feed>""",
            headers={"content-type": "application/atom+xml"},
        )

    client_type = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client_type(transport=httpx.MockTransport(send), **kw)
    )
    asyncio.run(creator_daily.recover_feeds(snapshot, sources, Console(file=StringIO())))
    assert requested == [
        "https://github.com/openai/codex/releases.atom",
        "https://blog.google/technology/ai/rss/",
    ]
    assert github.status == "success" and not github.failures
    assert github.items[0].source_type == SourceType.GITHUB and github.items[0].metadata["tag"] == "v1.0"
    assert rss.failures and twitter.failures


def _example(n=1):
    return ContentItem(
        id=f"rss:news:{n}",
        source_type="rss",
        title="AI programming",
        content="Codex workflow",
        url=f"https://example.org/{n}",
        published_at=datetime.now(UTC),
        metadata={"feed_name": "AI Blog"},
    )


def _review(items):
    return Review(
        ratings={
            i.id: Rating(n=n, kind="useful", score=8, title="AI 案例", summary="测试对照")
            for n, i in enumerate(items, 1)
        }
    )


def _topic(**changes):
    return {
        "title": "Codex 清单",
        "analysis": "如何使用",
        "plan": "怎么测",
        "overseas": 1,
        "relation": "related",
        "domestic": [1],
        **changes,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"overseas": 0},
        {"overseas": 2},
        {"domestic": [-1]},
        {"domestic": [1, 1]},
        {"domestic": []},
        {"relation": "unseen"},
    ],
)
def test_reject_bad_cross_references(changes):
    class Invalid:
        async def complete(self, **kwargs):
            return json.dumps({"topics": [_topic(**changes)]})

    posts = [_example()]
    review = _review(posts)
    with pytest.raises(ValueError, match="素材编号"):
        asyncio.run(compare_topics(Invalid(), posts, review, posts, review))


def test_creator_workflow_caches_partial_sources_and_keeps_real_links(tmp_path, monkeypatch):
    config, report, at = social_daily.sample_report()
    page = tmp_path / "sample.html"
    page.write_text("domestic")
    snapshot = social_daily.SearchSnapshot(
        at=at,
        hours=24,
        sources={
            p.value: getattr(config.sources, p.value) for p in (SourceType.DOUYIN, SourceType.XIAOHONGSHU)
        },
        report=report,
    )
    page.with_suffix(".search.json").write_text(snapshot.model_dump_json(), encoding="utf-8")
    review = _review(report.items)
    page.with_suffix(".review.json").write_text(review.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(creator_daily, "load_dotenv", lambda *args, **kwargs: None)
    searches = []
    prompts = []

    async def collect(config, at, output, console):
        searches.append(at)
        overseas = creator_daily.OverseasSnapshot(
            at=at,
            hours=24,
            report=FetchReport(
                [
                    SourceFetchOutcome("RSS Feeds", "success", items=[_example(1), _example(2)]),
                    SourceFetchOutcome("Twitter", "partial_failure", failures={"keyword:Agent": "failed"}),
                ]
            ),
        )
        (output / "sample.overseas.json").write_text(overseas.model_dump_json(), encoding="utf-8")
        return overseas

    class Editor:
        async def complete(self, *, user, **kw):
            assert "https://" not in user
            data = json.loads(user)
            prompts.append(data)
            if isinstance(data, list):
                return json.dumps(
                    {
                        "items": [
                            {
                                "n": row["n"],
                                "score": 7,
                                "kind": "useful",
                                "title": "AI 助手",
                                "summary": "实践",
                            }
                            for row in data
                        ]
                    }
                )
            assert len(data["domestic"]) == len(report.items)
            return json.dumps({"topics": [_topic(), _topic(overseas=2, relation="unseen", domestic=[])]})

    monkeypatch.setattr(creator_daily, "create_ai_client", lambda _: Editor())
    monkeypatch.setattr(creator_daily, "collect_overseas", collect)

    def run(refresh=False, reanalyze=False):
        return creator_daily.integrate(
            page, tmp_path / "creator", Console(file=StringIO()), refresh=refresh, reanalyze=reanalyze
        )

    assert run(reanalyze=True) == page and not searches
    combined = run()
    html = BeautifulSoup(combined.read_bytes(), "html.parser", from_encoding="utf-8")
    assert "国内有相近需求" in html.text and "国内样本未见同题" in html.text
    assert "采集不完整" in html.text and "keyword:Agent" in html.text
    assert "https://example.org/1" in {a["href"] for a in html.select("a[href]")}
    assert combined.with_suffix(".md").exists() and page.read_text() == "domestic"
    assert run() == combined and len(searches) == 1 and len(prompts) == 2
    assert run(reanalyze=True) == combined and len(searches) == 1 and len(prompts) == 4
    assert run(refresh=True) == combined and len(searches) == 2 and len(prompts) == 6
