"""Run only known Horizon entry points. Keep the browser responsive during collection."""

import asyncio
import json
import os
import re
import sys
from datetime import datetime
from uuid import uuid4

from dotenv import dotenv_values

from ..common.files import atomic_write_text
from .library import BEIJING, read_json, runs, can_enhance
from .settings import number, revision
from ..monitor.actions import quote
from ..monitor.config import MonitorConfig

MODES = {
    "default": [],
    "refresh": ["--refresh"],
    "overseas": ["--refresh-overseas"],
    "reanalyze": ["--reanalyze"],
}
STEPS = {
    "score_items": "raw",
    "filter_items": "scored",
    "enrich_items": "filtered",
    "generate_summary": None,
}


def command(root, payload):
    kind, mode = payload.get("kind"), payload.get("mode", "default")
    if (
        not isinstance(kind, str)
        or not isinstance(mode, str)
        or (kind in ("demo", "general") and mode != "default")
    ):
        raise ValueError("不支持此任务")
    base = [sys.executable, "-u", "-m"]
    if kind == "monitor":
        data = root / "data"
        day, uid = payload.get("day"), payload.get("uid", "")
        plan = quote(data, day, mode, uid, MonitorConfig.load(data))
        if "revision" in payload and (
            payload["revision"] != revision(root) or payload.get("cost") != plan["cost"]
        ):
            raise ValueError("设置或用量已变化，请刷新后重新确认")
        return base + ["src.monitor.worker", mode, day, uid]
    if kind == "general":
        return base + [
            "src.main",
            "--hours",
            str(number(payload.get("hours", 24), 1, 8760)),
        ]
    if kind == "demo":
        return base + ["src.social_daily", "--demo"]
    if kind == "creator" and mode == "enhance":
        day = payload.get("day")
        if not can_enhance(root / "data", day):
            raise ValueError("缺少该日的采集和国内评分缓存")
        return base + ["src.social_daily", "--enhance", day]
    if kind in ("creator", "domestic") and mode in MODES:
        if kind == "domestic" and mode == "overseas":
            raise ValueError("国内版没有海外来源")
        return (
            base
            + ["src.social_daily"]
            + (["--domestic-only"] if kind == "domestic" else [])
            + MODES[mode]
        )
    if kind == "mcp":
        prefix = base + ["src.dashboard.worker"]
        if mode in ("run_pipeline", "fetch_items", "validate_config"):
            return prefix + [mode]
        if mode in STEPS:
            run_id = payload.get("run")
            for run in runs(root):
                if (
                    run["id"] == run_id
                    and run["stages"]
                    and (not STEPS[mode] or STEPS[mode] in run["stages"])
                ):
                    return prefix + [mode, run_id]
            raise ValueError("该记录缺少前置阶段数据")
    raise ValueError("不支持此任务")


def clock():
    return datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def clean_line(line, secrets):
    line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line)
    for secret in secrets:
        line = line.replace(secret, "***")
    line = re.sub(r"https?://\S+", "[链接]", line)
    line = re.sub(
        r"(?i)(authorization|api[_-]?key|token|password|cookie|secret|bearer)\b.*",
        r"\1 ***",
        line,
    )
    return line.strip()[:400]


class Jobs:
    def __init__(self, root):
        self.root = root
        self.path = root / "data/dashboard/history.json"
        self.rows = read_json(self.path, [])
        for row in self.rows:
            if row["status"] == "running":
                row["status"] = "interrupted"
        self.task = None
        self.process = None

    @property
    def busy(self):
        return self.task is not None and not self.task.done()

    def save(self):
        self.path.parent.mkdir(exist_ok=True)
        # Only store task metadata. Raw console output stays in memory.
        atomic_write_text(
            self.path,
            json.dumps([{k: v for k, v in r.items() if k != "log"} for r in self.rows]),
        )

    def start(self, payload):
        if self.busy:
            raise ValueError("已有任务运行中，请等待完成")
        args = command(self.root, payload)
        if payload["kind"] == "monitor" and payload.get("mode") == "growth":
            (self.root / "data/monitor/stop").unlink(missing_ok=True)
        row = dict(
            id=uuid4().hex,
            kind=payload["kind"],
            day=payload.get("day") if payload["kind"] == "monitor" else None,
            mode=payload.get("mode", "default"),
            time=clock(),
            status="running",
            log=[],
        )
        self.rows = [row, *self.rows[:49]]
        self.save()
        self.task = asyncio.create_task(self.execute(args, row))
        return row

    async def execute(self, args, row):
        try:
            env = (
                {}
                if row["kind"] == "demo"
                else dotenv_values(self.root / ".env", encoding="utf-8-sig")
            )
            secrets = {
                v
                for k, v in [*env.items(), *os.environ.items()]
                if v
                and len(v) > 3
                and (k in env or re.search("KEY|TOKEN|SECRET|PASSWORD", k))
            }
            self.process = await asyncio.create_subprocess_exec(
                *args,
                cwd=self.root,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env={**os.environ, "PYTHONUTF8": "1", "NO_COLOR": "1"},
                limit=2**20,
            )
            async for raw in self.process.stdout:
                message = clean_line(raw.decode("utf-8", "replace"), secrets)
                if message:
                    row["log"].append(message)
                    del row["log"][:-100]
            code = await self.process.wait()
            row["status"] = (
                "success"
                if code == 0
                else (
                    "interrupted" if code == 2 and row["mode"] == "growth" else "failed"
                )
            )
        except (ValueError, OSError, RuntimeError) as exc:
            row["status"] = "failed"
            row["log"].append(f"任务执行异常（{type(exc).__name__}），请检查本地环境。")
        finally:
            if self.process and self.process.returncode is None:
                self.process.terminate()
                await self.process.wait()
            self.process = None
            if row["status"] == "running":
                row["status"] = "interrupted"
            row["end"] = clock()
            self.save()

    def stop_growth(self):
        if not self.busy or self.rows[0]["mode"] != "growth":
            raise ValueError("没有运行中的增长采样")
        marker = self.root / "data/monitor/stop"
        marker.parent.mkdir(exist_ok=True)
        marker.touch()

    async def close(self):
        if self.busy:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
