"""The paid API is never contacted. Match its two public search schemas."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from io import StringIO

import httpx
import pytest
from bs4 import BeautifulSoup
from rich.console import Console

from src import social_daily
from src.models import SocialDataXConfig, SourcesConfig, SourceType
from src.scrapers.socialdatax import SocialDataXScraper
from src.ai.social_daily import Rating, Review, pitch_stories, screen_posts
from src.services.social_daily import BEIJING, curated_groups, is_ai_post, render_digest

NOW = datetime.now(UTC)
PUBLISHED = int(NOW.timestamp()) - 300
DOUYIN = {
    "aweme_id": "120",
    "publish_time": PUBLISHED,
    "author": {"name": "小张"},
    "description": "AI 视频如何运镜？\n比较两个提示词",
    "share_url": "https://www.iesdouyin.com/share/video/120/",
    "like_count": 76,
    "share_count": 0,
    "comment_count": None,
    "content_type": "video",
}
XHS = {
    "note_id": "abc",
    "title": "AI 编程清单",
    "summary": "如何用大模型生成测试用例",
    "note_url": "https://www.xiaohongshu.com/explore/abc?xsec_token=abc%2B123&xsec_source=pc_search",
    "note_type": "image",
    "collect_count": 42,
    "author": {"name": "小陈"},
    "publish_time": PUBLISHED,
}


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(social_daily, "load_dotenv", lambda *a, **kw: None)
    monkeypatch.setenv("SOCIALDATAX_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-model-key")
    monkeypatch.setattr(social_daily, "create_ai_client", lambda _: FakeEditor())
    requests = []
    client_type = httpx.AsyncClient

    def install(handler):
        def transport(request):
            requests.append(request)
            return handler(request)

        mock = httpx.MockTransport(transport)
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_type(transport=mock, **kw))
        return requests

    return install


class FakeEditor:
    async def complete(self, *, user, **kwargs):
        assert "xsec_token" not in user and "test-key" not in user
        rows = json.loads(user)
        if "platform" in rows[0]:
            return json.dumps(
                {
                    "ideas": [
                        {
                            "title": "怎么做对照实验？",
                            "why": "素材涉及提示词。",
                            "plan": "比较两次输出。",
                            "refs": [1],
                        }
                    ]
                }
            )
        return json.dumps(
            {
                "items": [
                    {
                        "n": r["n"],
                        "kind": "entertainment" if "今天吃什么" in r["text"] else "useful",
                        "score": 8,
                        "title": r["text"][:20],
                        "summary": "实操案例",
                    }
                    for r in reversed(rows)
                ]
            }
        )


def fetch(platform, keywords, hours=24):
    async def run():
        async with httpx.AsyncClient() as client:
            source = SocialDataXConfig(enabled=True, keywords=keywords, profile="ai-creator")
            scraper = SocialDataXScraper(platform, source, client)
            return await scraper.fetch(NOW - timedelta(hours=hours))

    return asyncio.run(run())


def run_local(tmp_path, *, demo=False, refresh=False):
    return social_daily.generate(
        demo=demo, refresh=refresh, output=tmp_path, console=Console(file=StringIO())
    )


def test_keywords_are_opt_in_and_deduplicated():
    sources = SourcesConfig(
        hackernews={"enabled": False},
        douyin={"keywords": ["AI"]},
        xiaohongshu={"enabled": True, "keywords": ["  ", " AI ", "ai", "大模型"]},
    )
    assert sources.enabled_target_counts() == {"xiaohongshu": 2}
    assert sources.xiaohongshu.keywords == ["AI", "大模型"]


def test_snapshot_collects_image_pages_and_retries_only_1005(offline, tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    from src.models import Config

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    calls = []

    def respond(request):
        data = json.loads(request.content)
        dy = "/douyin/" in request.url.path
        field = "content_type" if dy else "note_type"
        keyword = data["keyword"]
        calls.append((dy, keyword, data.get(field)))
        if dy and keyword == "AI 工具" and calls.count((True, keyword, "image")) == 1:
            return httpx.Response(200, json={"code": 1005})
        return httpx.Response(200, json={"items": [DOUYIN if dy else XHS]})

    requests = offline(respond)
    config = Config.model_validate_json((social_daily.DATA / "config.socialdatax.json").read_bytes())
    snapshot = asyncio.run(social_daily.collect_snapshot(config, NOW, tmp_path, Console(file=StringIO())))
    assert len(requests) == 17 and len(set(calls)) == 16
    assert {k for _, k, fmt in calls if fmt == "image"} == {"AI 工具", "AI 工作流"}
    assert all((dy, k, None) in calls for dy in (True, False) for k in ("Claude Code", "Codex", "Agent"))
    assert snapshot.report.status == "success"
    video, note = snapshot.report.items
    assert "AI 工具" not in video.metadata["keywords"]
    assert "AI 工作流" in note.metadata["keywords"]
    saved = next(tmp_path.glob("*.search.json")).read_text(encoding="utf-8")
    assert "test-key" not in saved
    assert social_daily.SearchSnapshot.model_validate_json(saved) == snapshot


def test_douyin_one_page_per_keyword_filters_window_and_merges_ids(offline):
    rows = [
        DOUYIN,
        None,
        {},
        {**DOUYIN, "aweme_id": "old", "publish_time": PUBLISHED - 86400},
        {**DOUYIN, "aweme_id": "future", "publish_time": PUBLISHED + 86400},
        {**DOUYIN, "aweme_id": "missing", "publish_time": None},
        {**DOUYIN, "aweme_id": "oversized", "publish_time": 10**100},
    ]
    requests = offline(lambda r: httpx.Response(200, json={"items": rows, "next_page_token": "unused"}))
    result = fetch(SourceType.DOUYIN, ["AI", "AI 视频", "ai "])
    assert result.status == "success" and result.successful == 2
    assert len(requests) == 2
    first = requests[0]
    assert str(first.url) == "https://mcp.socialdatax.com/socialdatax/api/v1/douyin/video/search"
    assert first.method == "POST" and first.headers["Authorization"] == "Bearer test-key"
    assert first.extensions["timeout"]["read"] >= 60
    assert json.loads(first.content) == {
        "keyword": "AI",
        "sort_type": "like_count_descending",
        "page_token": "",
        "publish_time_range": "day",
    }
    (item,) = result.items
    assert item.id == "douyin:post:120" and item.profile == "ai-creator"
    assert item.title == "AI 视频如何运镜？"
    assert item.content == DOUYIN["description"]
    assert str(item.url) == DOUYIN["share_url"] and item.author == "小张"
    assert item.metadata["keywords"] == ["AI", "AI 视频"]
    assert item.metadata["share_count"] == 0 and "comment_count" not in item.metadata
    assert item.published_at == datetime.fromtimestamp(PUBLISHED, UTC)


def test_xhs_share_params_ads_and_fallback(offline):
    rows = [
        XHS,
        {**XHS, "is_ad": True, "note_id": "ad"},
        {**XHS, "is_cooperation_note": True, "note_id": "paid"},
        {
            **XHS,
            "title": None,
            "note_url": "https://xiaohongshu.com.example.com/fake",
            "note_id": "abc2",
        },
    ]
    requests = offline(lambda r: httpx.Response(200, json={"items": rows}))
    result = fetch(SourceType.XIAOHONGSHU, ["AI 编程"], 48)
    assert requests[0].url.path == "/socialdatax/api/v1/xhs/note/search"
    assert json.loads(requests[0].content)["publish_time_range"] == "week"
    first, second = result.items
    assert first.content == XHS["summary"] and first.title == XHS["title"]
    assert first.metadata["collect_count"] == 42
    assert str(first.url) == XHS["note_url"]
    assert str(second.url) == "https://www.xiaohongshu.com/explore/abc2"
    assert second.title == XHS["summary"]


@pytest.mark.parametrize(
    "payload",
    [{"code": 0, "message": "test-key", "items": []}, {}, [], {"items": None}],
)
def test_malformed_or_business_failure_keeps_successful_queries(offline, payload):
    def respond(request):
        if json.loads(request.content)["keyword"] == "bad":
            return httpx.Response(200, json=payload)
        return httpx.Response(200, json={"items": [XHS]})

    requests = offline(respond)
    result = fetch(SourceType.XIAOHONGSHU, ["bad", "ok"])
    assert len(requests) == 2
    assert result.status == "partial_failure" and len(result.items) == 1
    assert list(result.failures) == ["bad"]
    assert "test-key" not in result.failures["bad"]


def test_timeout_never_retries_a_paid_post(offline):
    def timeout(request):
        raise httpx.ReadTimeout("timeout")

    requests = offline(timeout)
    result = fetch(SourceType.DOUYIN, ["AI"])
    assert result.status == "failure" and len(requests) == 1


def test_offline_demo_and_missing_key_are_never_billed(offline, monkeypatch, tmp_path):
    requests = offline(lambda r: pytest.fail("unexpected network request"))
    monkeypatch.delenv("SOCIALDATAX_API_KEY")
    page = run_local(tmp_path, demo=True)
    soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    assert "模拟样例" in soup.text and not soup.find("a")
    assert len(soup.select("h3")) == 8
    assert "转发 —" in soup.text and "12/27 21:00" in soup.text
    with pytest.raises(ValueError, match="SOCIALDATAX_API_KEY"):
        run_local(tmp_path)
    assert not requests


def test_local_daily_real_pipeline_with_mock_http_cache_and_failures(offline, tmp_path):
    def respond(request):
        if "/douyin/" in request.url.path:
            if json.loads(request.content)["keyword"] == "AI 编程":
                return httpx.Response(429)
            rows = [
                DOUYIN,
                {
                    **DOUYIN,
                    "aweme_id": "offtopic",
                    "description": "Daily train，今天吃什么",
                },
            ]
        else:
            rows = [
                {
                    **XHS,
                    "author": {"name": "<script>x</script> [link](https://bad.example)"},
                }
            ]
        return httpx.Response(200, json={"items": rows})

    requests = offline(respond)
    page = run_local(tmp_path)
    assert len(requests) == 16
    assert page.stem == datetime.now(BEIJING).date().isoformat()
    assert run_local(tmp_path) == page and len(requests) == 16
    md = page.with_suffix(".md").read_text(encoding="utf-8")
    assert "抖音 1 条" in md and "小红书 1 条" in md
    assert "部分数据缺失" in md and "| AI 编程 | 查询失败 |" in md
    assert "今天吃什么" not in md and "test-key" not in md
    assert "今日选题解读" in md and "排除纯娱乐 1 条" in md
    assert "比较两次输出" in md and "图文 1 条" in md
    social_daily.generate(
        demo=False, refresh=False, reanalyze=True, output=tmp_path, console=Console(file=StringIO())
    )
    assert len(requests) == 16
    soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    assert not soup.select("script")
    assert {a["href"] for a in soup.select("a")} == {
        DOUYIN["share_url"],
        XHS["note_url"],
    }
    assert "评论 —" in soup.text and "转发 0" in soup.text
    assert "最高 76 赞" in soup.text
    offline(lambda r: httpx.Response(401))
    with pytest.raises(RuntimeError, match="全部查询失败"):
        run_local(tmp_path, refresh=True)
    assert page.with_suffix(".md").read_text(encoding="utf-8") == md


def test_platform_quota_ranking_and_failed_platform():
    config, report, at = social_daily.sample_report()
    config.digest.category_groups["douyin"].limit = 1
    report.outcomes[1].items.clear()
    report.outcomes[1].status = "failure"
    digest = render_digest(config, report, at, demo=True)
    assert digest.count("### ") == 1 and "### 01　AI 视频换镜头" in digest
    assert "查询失败，暂无数据" in digest and "最高 8,900 赞" in digest
    assert "小红书 查询失败" in digest and "小红书 0 条" not in digest


def test_topic_tags_and_user_keywords_are_valid_relevance_clues(offline):
    rows = [
        {**DOUYIN, "description": "运镜对比", "topic_tags": [{"name": "AI视频"}]},
        {**DOUYIN, "aweme_id": "121", "description": "新产品 ExampleModel 开箱"},
    ]
    offline(lambda r: httpx.Response(200, json={"items": rows}))
    result = fetch(SourceType.DOUYIN, ["ExampleModel"])
    assert len(result.items) == 2
    assert all(is_ai_post(item) for item in result.items)


def test_screening_precedes_popularity_and_reserves_illustrated_content():
    config, report, at = social_daily.sample_report()
    source = report.outcomes[0]
    first, second, entertainment, image_post = source.items
    second.metadata["keywords"] = first.metadata["keywords"]
    extra = image_post.model_copy(deep=True, update={"id": "douyin:post:extra"})
    extra.metadata.update(keywords=["AI 工作流"], collect_count=1)
    source.items.append(extra)
    review = Review(
        ratings={
            i.id: Rating(n=index, kind="useful", score=9, title=i.title)
            for index, i in enumerate(report.items, 1)
        }
    )
    review.ratings[entertainment.id].kind = "entertainment"
    review.ratings[extra.id].score = 5
    config.digest.category_groups["douyin"].limit = 3
    _, selected = curated_groups(config, report, review)
    picks = selected[SourceType.DOUYIN]
    assert set(i.id for i in picks) == {first.id, image_post.id, extra.id}
    digest = render_digest(config, report, at, review=review)
    assert entertainment.title not in digest and "排除纯娱乐 1 条" in digest


def test_invalid_model_references_never_make_it_into_the_digest():
    from unittest.mock import AsyncMock

    _, report, _ = social_daily.sample_report()
    bad = AsyncMock()
    bad.complete.return_value = '{"items":[{"n":0,"kind":"useful","score":8}]}'
    with pytest.raises(ValueError, match="DeepSeek"):
        asyncio.run(screen_posts(bad, report.items[:1], 1))
    review = asyncio.run(screen_posts(FakeEditor(), report.items[:1], 1))
    bad.complete.return_value = '{"ideas":[{"title":"A","why":"B","plan":"C","refs":[99]}]}'
    with pytest.raises(ValueError, match="DeepSeek"):
        asyncio.run(pitch_stories(bad, review, report.items[:1]))
    assert not review.ideas and not review.references


def test_missing_model_key_never_triggers_paid_collection(offline, tmp_path, monkeypatch):
    requests = offline(lambda r: pytest.fail("unexpected paid search"))
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        run_local(tmp_path)
    assert not requests


def test_model_error_keeps_cache_and_previous_report(offline, tmp_path, monkeypatch):
    class FailingClient:
        async def complete(self, **kwargs):
            raise RuntimeError("test-model-key")

    offline(lambda r: httpx.Response(200, json={"items": [XHS]}))
    page = tmp_path / f"{datetime.now(BEIJING).date()}.html"
    page.write_text("previous", encoding="utf-8")
    monkeypatch.setattr(social_daily, "create_ai_client", lambda _: FailingClient())
    with pytest.raises(RuntimeError, match="--reanalyze") as caught:
        run_local(tmp_path, refresh=True)
    assert "test-model-key" not in str(caught.value)
    assert page.read_text(encoding="utf-8") == "previous"
    assert page.with_suffix(".search.json").is_file()


def test_second_click_after_interrupted_analysis_reuses_search(offline, tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    requests = offline(lambda r: httpx.Response(200, json={"items": [XHS]}))
    broken = AsyncMock()
    broken.complete.side_effect = ValueError("invalid model response")
    monkeypatch.setattr(social_daily, "create_ai_client", lambda _: broken)
    with pytest.raises(RuntimeError, match="--reanalyze"):
        run_local(tmp_path)
    assert len(requests) == 16
    monkeypatch.setattr(social_daily, "create_ai_client", lambda _: FakeEditor())
    monkeypatch.delenv("SOCIALDATAX_API_KEY")
    assert run_local(tmp_path).exists()
    assert len(requests) == 16
