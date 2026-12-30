"""Local dashboard checks. No production data, credentials or network services."""

import asyncio
import json
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from src.dashboard.server import create_app
from src.dashboard.library import snapshot, report_html
from src.dashboard.settings import read_settings, update_settings
from src.dashboard.jobs import Jobs, clean_line, command
from src.dashboard.library import stage_items


@pytest.fixture
def workspace(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for name in ("config.socialdatax", "sources.overseas"):
        (data / f"{name}.json").write_bytes(Path(f"data/{name}.json").read_bytes())
    (data / "config.json").write_bytes(
        Path("data/config.socialdatax.json").read_bytes()
    )
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=hidden-example\nOTHER=keep\n")
    return tmp_path


def test_real_artifacts(workspace):
    base = workspace / "data/social-daily"
    base.mkdir()
    day = "2026-01-02"
    item = {
        "id": "abc",
        "source_type": "douyin",
        "title": "old",
        "url": "https://example.com",
        "metadata": {"keywords": ["Codex"], "like_count": 22},
    }
    raw = {
        "report": {
            "outcomes": [{"source_name": "抖音", "status": "success", "items": [item]}]
        }
    }
    review = {
        "ratings": {"abc": {"kind": "useful", "score": 7, "title": "new"}},
        "references": ["abc"],
        "ideas": [{"refs": [1], "title": "why", "why": "reason", "plan": "how"}],
    }
    for suffix, doc in (("search", raw), ("review", review)):
        (base / f"{day}.{suffix}.json").write_text(json.dumps(doc))
    (base / f"{day}.md").write_text(
        "# Test\n\n<script>alert(1)</script>\n\n[go](javascript:bad)"
    )
    (base / f"{day}-before.md").write_text("ignore")
    state = snapshot(workspace, "")
    assert state["day"] == day
    assert len(state["reports"]) == 1
    assert state["items"][0]["selected"] and state["items"][0]["title"] == "new"
    assert state["topics"][0]["refs"] == ["abc"]
    html = report_html(base / f"{day}.md")
    assert "Test" in html and "<script" not in html and "javascript:" not in html
    assert not snapshot(workspace, "2026-01-03")["items"]


def test_settings_patch_and_secrets(workspace):
    current = read_settings(workspace)
    assert "hidden-example" not in json.dumps(current)
    update_settings(
        workspace,
        {
            "area": "social",
            "values": {"hours": 36, "threshold": 6},
            "revision": current["revision"],
        },
    )
    config = json.loads((workspace / "data/config.socialdatax.json").read_bytes())
    assert config["collection"]["time_window_hours"] == 36
    assert config["ai"]["api_key_env"] == "DEEPSEEK_API_KEY"
    assert config["processing"]["profile_settings"]["ai-creator"]["threshold"] == 6
    with pytest.raises(ValueError):
        update_settings(
            workspace,
            {"area": "social", "values": {"hours": 1}, "revision": current["revision"]},
        )
    revision = read_settings(workspace)["revision"]
    for bad in ({"hours": 0}, {"model": "\nx"}, {"unknown": 1}):
        with pytest.raises(ValueError):
            update_settings(
                workspace, {"area": "social", "values": bad, "revision": revision}
            )
    update_settings(
        workspace,
        {
            "area": "keys",
            "values": {"DEEPSEEK_API_KEY": "new-value"},
            "revision": revision,
        },
    )
    assert "OTHER=keep" in (workspace / ".env").read_text()
    assert "new-value" not in json.dumps(read_settings(workspace))


def test_command_allowlist(workspace):
    assert command(workspace, {"kind": "domestic", "mode": "reanalyze"})[-2:] == [
        "--domestic-only",
        "--reanalyze",
    ]
    assert "--open" not in command(workspace, {"kind": "creator", "mode": "refresh"})
    assert "--demo" in command(workspace, {"kind": "demo"})
    for bad in (
        {"kind": "shell"},
        {"kind": "creator", "mode": "--open"},
        {"kind": "general", "hours": -2},
        {"kind": "domestic", "mode": "overseas"},
    ):
        with pytest.raises(ValueError):
            command(workspace, bad)


def test_http(workspace):
    async def check():
        async with (
            asyncio.timeout(10),
            TestClient(TestServer(create_app(workspace))) as client,
        ):
            response = await client.get("/")
            assert response.status == 200
            assert (await client.get("/.env")).status == 404
            assert (
                await client.get("/api/state", headers={"Host": "bad.test"})
            ).status == 403
            assert (await client.post("/api/run", json={"kind": "demo"})).status == 403
            headers = {
                "Origin": str(client.make_url("/")).rstrip("/"),
                "X-Horizon": "1",
            }
            state = await (await client.get("/api/state", headers=headers)).json()
            assert "hidden-example" not in json.dumps(state)
            for asset in ("/app.js", "/icons.js", "/style.css"):
                assert (await client.get(asset)).status == 200
            settings = {
                "area": "social",
                "values": {"hours": 48},
                "revision": state["settings"]["revision"],
            }
            assert (
                await client.post("/api/settings", json=settings, headers=headers)
            ).status == 200
            assert read_settings(workspace)["social"]["hours"] == 48
            assert (
                await client.post("/api/run", json={"kind": "bogus"}, headers=headers)
            ).status == 400
            assert (
                await client.get("/api/report?id=../.env", headers=headers)
            ).status == 404

    asyncio.run(check())


def test_sources_and_keywords(workspace):
    def change(area, values):
        update_settings(
            workspace,
            {
                "area": area,
                "values": values,
                "revision": read_settings(workspace)["revision"],
            },
        )

    with pytest.raises(ValueError):
        change("social", {"switches": {"douyin": [False], "xiaohongshu": [False]}})
    change(
        "social",
        {"douyin": {"keywords": ["ai", "video"], "images": ["ai"], "limit": 4}},
    )
    change("overseas", {"repo": "demo/demo"})
    change("overseas", {"feed": {"name": "Demo", "url": "https://example.org/rss"}})
    settings = read_settings(workspace)
    assert settings["social"]["douyin"]["images"] == ["ai"]
    assert settings["social"]["douyin"]["limit"] == 4
    assert settings["overseas"]["sources"]["github"][-1]["name"] == "demo/demo"
    assert settings["overseas"]["sources"]["rss"][-1]["name"] == "Demo"
    assert (workspace / "data/dashboard/config.socialdatax.json.bak").is_file()


def test_job_history(workspace):
    async def check():
        manager = Jobs(workspace)
        row = manager.start({"kind": "demo"})
        with pytest.raises(ValueError):
            manager.start({"kind": "demo"})
        await manager.task
        assert row["status"] == "success"
        assert "log" not in Jobs(workspace).rows[0]

    async def fake(self, args, row):
        row.update(status="success", log=["private output"])
        self.save()

    from unittest.mock import patch

    with patch.object(Jobs, "execute", fake):
        asyncio.run(check())
    assert "hidden-example" not in clean_line("test hidden-example", {"hidden-example"})


def test_mcp_review_and_run_scope(workspace):
    folder = workspace / "data/mcp-runs/example"
    folder.mkdir(parents=True)
    (folder / "meta.json").write_text('{"run_id":"example","scored_count":1}')
    (folder / "scored_items.json").write_text(
        '[{"id":"entry","processing":{"analysis":{"score":8,"reason":"ok"}}}]'
    )
    row = stage_items(workspace, "example", "scored")[0]
    assert row["score"] == 8 and row["reason"] == "ok"
    assert (
        command(workspace, {"kind": "mcp", "mode": "filter_items", "run": "example"})[
            -1
        ]
        == "example"
    )
    with pytest.raises(ValueError):
        command(workspace, {"kind": "mcp", "mode": "enrich_items", "run": "example"})
    with pytest.raises(ValueError):
        stage_items(workspace, "../example", "scored")
