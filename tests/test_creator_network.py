"""Regression tests for slow completions and RSS access behind a local DNS proxy."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock
import httpx
import pytest

from src.ai import social_daily as ai
from src.ai.client import create_ai_client
from src.ai.tokens import reset_usage, get_usage_snapshot
from src.common.url_security import UnsafeURLError
from src.extractors import trafilatura as extractor
from src.models import Config, ContentItem, SourceType, TrafilaturaExtractorConfig
from src.processing import creator_insights as ci


def test_report_search_uses_bounded_async_http(monkeypatch):
    async def send(self, request, **kwargs):
        assert (
            request.url.params["q"] == "MinerU"
            and request.url.params["format"] == "rss"
        )
        return httpx.Response(
            200,
            request=request,
            content=b"""<rss version="2.0"><channel>
        <item><title>MinerU</title><link>https://example.org/docs</link><description>Documentation</description></item>
        <item><title>Skip</title><link>javascript:noop()</link><description>No</description></item>
        </channel></rss>""",
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    result = asyncio.run(ci.WebSearchTool(report=True).execute({"query": "MinerU"}))
    assert result == [
        {"url": "https://example.org/docs", "title": "MinerU", "text": "Documentation"}
    ]


def test_public_dns_second_address_after_connect_timeout(monkeypatch):
    from src.extractors import public_feed as feed

    monkeypatch.setattr(
        feed, "_resolve_hostname", AsyncMock(return_value={"198.18.0.2"})
    )

    def handler(request):
        if request.url.host == "dns.google":
            return httpx.Response(
                200,
                json={
                    "Status": 0,
                    "Answer": [
                        {"type": 1, "data": "1.1.1.1"},
                        {"type": 1, "data": "1.0.0.1"},
                    ],
                },
            )
        if request.url.host == "1.1.1.1":
            raise httpx.ConnectTimeout("timeout")
        assert request.url.host == "1.0.0.1"
        return httpx.Response(200, text="article")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as direct:
            result = await feed.fetch_pinned("https://news.example/a", direct, {}, 1024)
            assert result.text == "article"

    asyncio.run(run())


def test_report_retries_only_transient_failures(monkeypatch):
    client = AsyncMock()
    client.complete.side_effect = [TimeoutError(), '{"done":true}']
    monkeypatch.setattr(ai.asyncio, "sleep", AsyncMock())
    assert asyncio.run(ai._request(client, "test", {}, lambda r: r["done"]))
    assert client.complete.await_count == 2
    client.complete.side_effect = ValueError("configuration")
    with pytest.raises(ValueError, match="configuration"):
        asyncio.run(ai._request(client, "test", {}, lambda r: r))
    assert client.complete.await_count == 3


def test_deepseek_stream_and_usage(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")

    def reply(request):
        payload = json.loads(request.content)
        assert payload["stream"] and payload["stream_options"]["include_usage"]
        assert payload["thinking"]["type"] == "disabled"
        chunks = [
            {
                "choices": [
                    {"index": 0, "delta": {"content": part}, "finish_reason": stop}
                ]
            }
            for part, stop in [('{"done":', None), ("true}", "stop")]
        ]
        chunks.append(
            {
                "choices": [],
                "usage": {
                    "prompt_tokens": 33,
                    "completion_tokens": 5,
                    "total_tokens": 38,
                },
            }
        )
        return httpx.Response(
            200,
            text="".join("data: " + json.dumps(c) + "\n\n" for c in chunks)
            + "data: [DONE]\n\n",
            headers={"content-type": "text/event-stream"},
        )

    async def run():
        config = Config.model_validate_json(
            Path("data/config.socialdatax.json").read_bytes()
        )
        client = create_ai_client(config.ai)
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            client.client = client.client.with_options(http_client=c)
            reset_usage()
            assert await ai._request(client, "test", {}, lambda r: r["done"])
            assert get_usage_snapshot().total_input_tokens == 33
            assert get_usage_snapshot().total_output_tokens == 5

    asyncio.run(run())


def test_dns_timeout_is_retried_before_giving_up_on_webpage(monkeypatch):
    from src.extractors import public_feed as feed

    monkeypatch.setattr(
        feed, "_resolve_hostname", AsyncMock(return_value={"198.18.0.2"})
    )
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("slow DNS")
        if req.url.host == "dns.google":
            return httpx.Response(
                200, json={"Status": 0, "Answer": [{"type": 1, "data": "1.1.1.1"}]}
            )
        return httpx.Response(200, text="ok")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as direct:
            response = await feed.fetch_pinned(
                "https://news.example/a", direct, {}, 1024
            )
            assert response.text == "ok"

    asyncio.run(run())
    assert calls == ["dns.google", "dns.google", "1.1.1.1"]


def test_retry_feed_fallback_but_keep_successful_web_cache(tmp_path, monkeypatch):
    class Editor:
        async def complete(self, **kw):
            return '{"summary":"提取成功"}'

    path = tmp_path / "today.articles.json"
    stories = [
        ContentItem(
            id=k,
            title=k,
            url=f"https://news.example/{k}",
            source_type=SourceType.RSS,
            content="已有订阅正文" * 200,
            published_at=datetime.now(timezone.utc),
        )
        for k in "ab"
    ]
    ratings = {
        x.id: ai.Rating(n=n, kind="useful", score=8, title="test", summary="摘要")
        for n, x in enumerate(stories, 1)
    }
    path.write_text(
        json.dumps(
            {
                i.id: dict(url=str(i.url), source=s, text="旧缓存")
                for i, s in zip(stories, ["web", "rss_feed"])
            }
        ),
        encoding="utf-8",
    )
    fetch = AsyncMock(return_value="取到了网页文章")
    monkeypatch.setattr(extractor.TrafilaturaExtractor, "extract", fetch)
    out = asyncio.run(ci.read_articles(Editor(), stories, ratings, 2, path, []))
    assert [r["source"] for r in out] == ["web", "web"]
    fetch.assert_awaited_once()
    assert json.loads(path.read_bytes())["a"]["text"] == "旧缓存"


def test_proxy_dns_pins_public_address_and_original_tls_host(monkeypatch):
    from src.extractors import public_feed as feed

    monkeypatch.setattr(
        feed, "_resolve_hostname", AsyncMock(return_value={"198.18.0.2"})
    )
    called = []

    def handler(request):
        called.append(request.url.host)
        if request.url.host == "dns.google":
            assert request.url.params["name"] == "news.example"
            return httpx.Response(
                200, json={"Status": 0, "Answer": [{"type": 1, "data": "1.1.1.1"}]}
            )
        assert (
            request.url.host == "1.1.1.1" and request.headers["Host"] == "news.example"
        )
        assert request.extensions["sni_hostname"] == "news.example"
        return httpx.Response(200, text="<article>body</article>")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as direct:
            result = await feed.fetch_pinned("https://news.example/a", direct, {}, 1024)
            assert "body" in result.text

    asyncio.run(run())
    assert called == ["dns.google", "1.1.1.1"]


def test_proxy_dns_still_blocks_internal_destinations(monkeypatch):
    from src.extractors import public_feed as feed

    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [
                    {"type": 1, "data": "1.1.1.1"},
                    {"type": 1, "data": "127.0.0.1"},
                ],
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as direct:
            for results in ({"127.0.0.1"}, {"10.0.0.1", "198.18.0.2"}, {"198.18.0.3"}):
                monkeypatch.setattr(
                    feed, "_resolve_hostname", AsyncMock(return_value=results)
                )
                with pytest.raises(UnsafeURLError):
                    await feed.fetch_pinned("https://news.example/a", direct, {}, 1024)
            assert seen == ["dns.google"]
            for bad in (
                "https://198.18.0.2/a",
                "http://news.example/a",
                "https://news.example:8080/a",
            ):
                with pytest.raises(UnsafeURLError):
                    await feed.fetch_pinned(bad, direct, {}, 1024)
            assert seen == ["dns.google"]

    asyncio.run(run())


def test_publisher_body_available_when_site_refuses_web_access(monkeypatch, tmp_path):
    class Editor:
        async def complete(self, **kw):
            assert "完整的文章内容" in json.loads(kw["user"])["article"]
            return '{"summary":"订阅正文要点"}'

    monkeypatch.setattr(
        extractor.TrafilaturaExtractor, "extract", AsyncMock(return_value=None)
    )

    def item(id, body):
        return ContentItem(
            id=id,
            title="Example",
            url=f"https://news.example/{id}",
            source_type=SourceType.RSS,
            content=body,
            published_at=datetime.now(timezone.utc),
        )

    stories = [
        item("a", "完整的文章内容" * 300),
        item("b", "摘要"),
        item("c", "暂时只有节选" * 250 + "…"),
    ]
    ratings = {
        x.id: ai.Rating(n=n, kind="useful", score=8, title="test", summary="原摘要")
        for n, x in enumerate(stories, 1)
    }
    path = tmp_path / "file.articles.json"
    issues = []
    out = asyncio.run(ci.read_articles(Editor(), stories, ratings, 3, path, issues))
    assert len(out) == 1 and out[0]["source"] == "rss_feed"
    assert json.loads(path.read_bytes())["a"]["text"] == stories[0].content
    assert len(issues) == 2 and ratings["b"].summary == "原摘要"


def test_unconfigured_webpage_cannot_use_proxy_fallback(monkeypatch):
    monkeypatch.setattr(
        extractor, "safe_request", AsyncMock(side_effect=UnsafeURLError("blocked"))
    )

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected network"))
        ) as client:
            obj = extractor.TrafilaturaExtractor(
                TrafilaturaExtractorConfig(), feed_hosts={"news.example"}
            )
            assert not await obj.extract("https://news.example.invalid/story", client)

    asyncio.run(run())
