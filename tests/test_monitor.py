"""Offline coverage of monitoring, archival rollups and metered tasks."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import httpx
import pytest

from src.models import SocialDataXConfig, SourceType
from src.scrapers.socialdatax import SocialDataXScraper
from src.monitor.config import MonitorConfig, Budget, configure, estimate
from src.monitor.archive import compare, overview, weekly, save_sample
from src.monitor.actions import run_one, quote
from src.dashboard.library import catalog, records
from src.dashboard.jobs import command
from src.dashboard.settings import read_settings, update_settings

DAY = "2026-12-28"
UID = "douyin:post:12"


@pytest.fixture
def workspace(tmp_path):
    data = tmp_path / "data"
    for d in ("social-daily", "creator-daily"):
        (data / d).mkdir(parents=True)
    for f in (
        "config.socialdatax.json",
        "sources.overseas.json",
        "config.creator.json",
    ):
        (data / f).write_bytes((Path("data") / f).read_bytes())
    return tmp_path


def store(data, day=DAY, title="Codex 1.0 设计测试", uid=UID, likes=5):
    entry = {
        "id": uid,
        "source_type": "douyin",
        "title": title,
        "url": "https://www.douyin.com/video/" + uid.split(":")[-1],
        "content": title,
        "published_at": day + "T10:00:00+08:00",
        "metadata": {
            "keywords": ["Codex"],
            "content_type": "video",
            "like_count": likes,
            "comment_count": 4,
        },
    }
    folder = data / "social-daily"
    (folder / (day + ".search.json")).write_text(
        json.dumps(
            dict(
                at=day + "T12:00:00+08:00",
                report={
                    "outcomes": [
                        dict(source_name="抖音", status="success", items=[entry])
                    ]
                },
            )
        )
    )
    (folder / (day + ".review.json")).write_text(
        json.dumps(
            dict(
                ratings={uid: dict(title=title, score=8, kind="useful", summary=title)}
            )
        )
    )


@pytest.mark.parametrize("platform", ["douyin", "xiaohongshu"])
def test_paid_pages_and_accounts(monkeypatch, platform):
    monkeypatch.setenv("SOCIALDATAX_API_KEY", "offline")
    seen = []

    def handle(req):
        body = json.loads(req.content)
        seen.append((req.url.path, body))
        n = 2 if body["page_token"] else 1
        row = {
            "aweme_id": str(n),
            "note_id": str(n),
            "description": "Codex 演示",
            "title": "Codex 演示",
            "publish_time": int(datetime.now(timezone.utc).timestamp()) - 10,
        }
        return httpx.Response(200, json={"items": [row], "next_page_token": "second"})

    async def run():
        cfg = SocialDataXConfig(enabled=True, keywords=["Codex"])
        configure(
            cfg, MonitorConfig(**{platform: dict(pages=4, authors=["alpha"])}), platform
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await SocialDataXScraper(SourceType(platform), cfg, http).fetch(
                datetime.now(timezone.utc) - timedelta(hours=24)
            )

    result = asyncio.run(run())
    assert len(seen) == 3 and len(result.items) == 2
    assert any(x.metadata.get("tracked_user") == "alpha" for x in result.items)
    assert any(
        body.get("sec_user_id" if platform == "douyin" else "user_id") == "alpha"
        for _, body in seen
    )


def test_estimates_and_settings(workspace):
    cfg = MonitorConfig()
    assert estimate(workspace / "data", cfg) == 190

    def save(values):
        update_settings(
            workspace,
            dict(
                area="monitor",
                values=values,
                revision=read_settings(workspace)["revision"],
            ),
        )

    save(
        {
            "budget": 300,
            "douyin": {"keyword_pages": {"Codex": 2}, "authors": ["id1", "id1"]},
        }
    )
    cfg = MonitorConfig.load(workspace / "data")
    assert estimate(workspace / "data", cfg) == 210
    for vals in [
        {"budget": -1},
        {"video_enabled": 1},
        {"douyin": {"pages": 40}},
        {"douyin": {"authors": ["https://example.org/user/abc"]}},
    ]:
        with pytest.raises(ValueError):
            save(vals)
    b = Budget(10)
    b.reserve(10)
    with pytest.raises(ValueError):
        b.reserve(10)
    assert b.used == 10


def test_repeats_week_and_growth(workspace):
    data = workspace / "data"
    store(data, "2026-12-27")
    store(data, likes=9)
    rows = records(data, DAY)["items"]
    cfg = MonitorConfig()
    assert compare(data, DAY, rows, cfg)[0]["id"] == UID
    changed = dict(
        rows[0],
        title="Codex 2.0 设计测试",
        id="new",
        url="https://example.com/new",
        summary="new",
    )
    assert not compare(data, DAY, [changed], cfg)
    save_sample(
        data,
        DAY,
        UID,
        {"like_count": 13, "comment_count": 5},
        "2026-12-28T14:00:00+08:00",
    )
    result = overview(data, DAY, 7, cfg)
    assert len(result["series"]) == 7 and result["available"] == 2
    assert result["growth"][0]["per_hour"] == 2.5
    assert result["growth"][0]["delta"]["like_count"] == 4
    assert result["keywords"][0]["name"] == "Codex"
    assert result["repeats"]
    page = weekly(data, DAY)
    assert "Codex" in page.read_text(encoding="utf-8")
    assert any(r["id"] == "weekly/" + DAY for _, r in catalog(workspace))
    assert command(workspace, dict(kind="monitor", day=DAY, mode="weekly"))
    with pytest.raises(ValueError):
        command(workspace, dict(kind="monitor", day="../.env", mode="weekly"))
    with pytest.raises(ValueError):
        quote(data, DAY, "comments", UID, cfg)


def test_comment_video_and_sampling(workspace, monkeypatch):
    data = workspace / "data"
    store(data)
    item = records(data, DAY)["items"][0]
    cfg = MonitorConfig(
        comments_enabled=True, growth_enabled=True, video_enabled=True, max_minutes=2
    )
    calls = []
    monkeypatch.setenv("SOCIALDATAX_API_KEY", "offline")

    def handle(req):
        calls.append(req.url.path)
        if req.url.path.endswith("comment/list"):
            out = dict(
                items=[
                    dict(comment_id="x", content="怎样安装？"),
                    dict(comment_id="x", content="怎样安装？"),
                ]
            )
        elif req.url.path.endswith("detail"):
            out = dict(
                aweme_id="12",
                video=dict(duration_ms=61000),
                like_count=10,
                comment_count=6,
            )
        elif req.url.path.endswith("submit"):
            out = dict(job_id="job", status="succeeded", is_terminal=True)
        else:
            out = dict(
                job_id="job",
                status="succeeded",
                is_terminal=True,
                transcript={"text": "打开应用，选择设置。"},
            )
        return httpx.Response(200, json=out)

    class Editor:
        async def complete(self, **kw):
            if "comments" in json.loads(kw["user"]):
                return json.dumps(
                    {"needs": [{"need": "安装", "refs": [1], "idea": "演示安装"}]}
                )
            return json.dumps(
                dict(summary="配置软件", steps=["打开应用"], ideas=["设置教程"])
            )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            for mode in ("growth", "comments", "video", "video"):
                await run_one(data, DAY, mode, item, cfg, client, Editor(), budget)

    budget = Budget(50)
    asyncio.run(run())
    assert budget.used == 50 and len(calls) == 5
    results = overview(data, DAY, 7, cfg)["results"][UID]
    assert results["comments"]["needs"][0]["count"] == 1
    assert results["video"]["transcript"] and results["video"]["steps"]
    assert quote(data, DAY, "video", UID, cfg)["cost"] == 0
    assert quote(data, DAY, "comments", UID, cfg)["cost"] == 0
    assert "job" not in results["video"]


def test_refresh_preserves_metrics_and_gaps(workspace):
    from src.monitor.archive import preserve_baseline

    data = workspace / "data"
    store(data)
    preserve_baseline(data, DAY)
    preserve_baseline(data, DAY)
    store(data, likes=15)
    path = data / "social-daily" / (DAY + ".search.json")
    path.write_text(path.read_text().replace("T12:00", "T14:00"))
    cfg = MonitorConfig()
    r = overview(data, DAY, 30, cfg, "douyin", "codex")
    assert r["growth"][0]["observations"] == 2 and r["growth"][0]["per_hour"] == 5
    assert r["available"] == 1 and r["series"][-2]["total"] is None
    assert overview(data, DAY, 90, cfg, "rss")["available"] == 0
    assert overview(data, DAY, 7, cfg, "douyin", "missing")["series"][-1]["total"] == 0


def test_monitor_http(workspace):
    from aiohttp.test_utils import TestClient, TestServer
    from src.dashboard.server import create_app

    data = workspace / "data"
    store(data)

    async def check():
        async with TestClient(TestServer(create_app(workspace))) as client:
            headers = {
                "Origin": str(client.make_url("/")).rstrip("/"),
                "X-Horizon": "1",
            }
            path = f"/api/monitor?day={DAY}"
            assert (await client.get("/monitor.js")).status == 200
            assert (await client.get(path)).status == 403
            response = await client.get(path, headers=headers)
            assert (await response.json())["unique"] == 1
            assert (await client.get(path + "&days=10", headers=headers)).status == 400
            uri = f"/api/quote?day={DAY}&mode=growth"
            assert (await client.get(uri, headers=headers)).status == 400
            assert (
                await client.post("/api/stop", headers=headers, json={})
            ).status == 400
            update_settings(
                workspace,
                dict(
                    area="monitor",
                    values={"growth_enabled": True, "rounds": 3},
                    revision=read_settings(workspace)["revision"],
                ),
            )
            plan = await (await client.get(uri, headers=headers)).json()
            assert plan["cost"] == 30 and plan["items"][0]["id"] == UID
            payload = dict(
                kind="monitor",
                mode="growth",
                day=DAY,
                cost=20,
                revision=read_settings(workspace)["revision"],
            )
            assert (
                await client.post("/api/run", headers=headers, json=payload)
            ).status == 400
            assert (
                await client.get(uri + "&uid=../file", headers=headers)
            ).status == 400

    asyncio.run(check())


@pytest.mark.parametrize("duration", [0, None, 60001])
def test_duration_and_budget_blocks(workspace, monkeypatch, duration):
    data = workspace / "data"
    store(data)
    cfg = MonitorConfig(video_enabled=True, max_minutes=1, budget=10)
    with pytest.raises(ValueError, match="预算"):
        quote(data, DAY, "video", "", cfg)
    cfg.budget = 20
    item = quote(data, DAY, "video", UID, cfg)["items"][0]
    monkeypatch.setenv("SOCIALDATAX_API_KEY", "offline")

    def handle(req):
        assert req.url.path.endswith("/detail")
        return httpx.Response(200, json={"video": {"duration_ms": duration}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            budget = Budget(20)
            with pytest.raises(ValueError, match="时长"):
                await run_one(data, DAY, "video", item, cfg, client, None, budget)
            assert budget.used == 10

    asyncio.run(run())


def test_continue_job_after_lost_response(workspace, monkeypatch):
    data = workspace / "data"
    store(data)
    monkeypatch.setenv("SOCIALDATAX_API_KEY", "offline")
    cfg = MonitorConfig(video_enabled=True)
    item = quote(data, DAY, "video", UID, cfg)["items"][0]
    calls = []

    def handle(req):
        kind = req.url.path.split("/")[-1]
        calls.append(kind)
        if kind == "detail":
            return httpx.Response(200, json={"video": {"duration_ms": 16000}})
        if kind == "submit":
            return httpx.Response(200, json={"job_id": "saved", "is_terminal": True})
        assert json.loads(req.content) == {"job_id": "saved"}
        if calls.count("get") == 1:
            raise httpx.ReadTimeout("lost")
        return httpx.Response(
            200, json={"status": "succeeded", "transcript": {"text": "一个演示"}}
        )

    class Editor:
        async def complete(self, **kw):
            return json.dumps({"summary": "演示", "steps": [], "ideas": []})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            with pytest.raises(httpx.ReadTimeout):
                await run_one(
                    data, DAY, "video", item, cfg, client, Editor(), Budget(20)
                )
            assert quote(data, DAY, "video", UID, cfg)["cost"] == 0
            await run_one(data, DAY, "video", item, cfg, client, Editor(), Budget(0))

    asyncio.run(run())
    assert calls == ["detail", "submit", "get", "get"]


def test_citation_and_version_guard(workspace):
    from src.monitor.actions import needs, clean

    data = workspace / "data"
    store(data, "2026-12-27")
    store(data, title="Codex 2.0 设计测试")
    rows = records(data, DAY)["items"]
    assert not compare(data, DAY, rows, MonitorConfig())[0]["hide"]
    assert not compare(data, DAY, rows, MonitorConfig(cross_day=False))
    with pytest.raises(ValueError):
        needs({"needs": [{"need": "test", "idea": "demo", "refs": [1, 9]}]}, ["one"])
    assert "example" not in clean("你好 @example https://example.org hi@example.com")


def test_excluded_sources_preserve_archive_positions(workspace):
    from src.ai.creator_daily import compare_topics
    from src.ai.social_daily import Review, Rating
    from src.models import ContentItem
    from src.processing.creator_insights import analyze
    from src.services.creator_daily import insight_sections
    from rich.console import Console

    data = workspace / "data"
    store(data, "2026-12-27")
    store(data)
    (data / "config.creator.json").write_text("{}")
    item = ContentItem.model_validate(
        json.loads((data / "social-daily" / (DAY + ".search.json")).read_bytes())[
            "report"
        ]["outcomes"][0]["items"][0]
    )
    review = Review(
        ratings={
            UID: Rating(
                n=1, kind="useful", score=8, title=item.title, summary=item.title
            )
        }
    )
    page = data / "creator-daily" / (DAY + ".html")
    info = asyncio.run(
        analyze(
            None,
            [],
            [item],
            Review(ratings={}),
            review,
            page,
            datetime.fromisoformat(DAY).date(),
            Console(),
        )
    )
    excluded = {r["id"] for r in info["cross_day"] if r["hide"]}
    assert excluded == {UID}
    overseas = item.model_copy(update={"id": "rss:77", "source_type": SourceType.RSS})
    result = asyncio.run(
        compare_topics(None, [overseas], review, [item], review, excluded=excluded)
    )
    result.insights = info
    result.check_references()
    assert result.domestic == [UID] and result.topics == []
    assert "折叠 1 条" in "\n".join(insight_sections(info, [item], review.ratings))
