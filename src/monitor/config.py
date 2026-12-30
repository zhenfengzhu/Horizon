"""Settings for paid extensions. No network operations at import or config time."""

import asyncio
import json
import re
from contextvars import ContextVar
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Pages = Annotated[int, Field(ge=1, le=10)]
DOMESTIC = ("douyin", "xiaohongshu")


class PlatformOptions(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    pages: Pages = 1
    keyword_pages: dict[str, Pages] = Field(default_factory=dict, max_length=100)
    authors: list[str] = Field(default_factory=list, max_length=50)
    author_pages: Pages = 1
    max_items: int = Field(default=0, ge=0, le=2000)

    @field_validator("keyword_pages")
    @classmethod
    def keys(cls, values):
        if any(not k.strip() or len(k) > 100 or not k.isprintable() for k in values):
            raise ValueError("无效关键词")
        return values

    @field_validator("authors")
    @classmethod
    def handles(cls, values):
        return list(dict.fromkeys(v.strip() for v in values if v.strip()))

    def targets(self, keywords):
        return sum(
            self.keyword_pages.get(k, self.pages) for k in keywords
        ) + self.author_pages * len(self.authors)


class MonitorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cross_day: bool = True
    window: int = Field(7, ge=1, le=90)
    similarity: int = Field(88, ge=60, le=100)
    budget: int = Field(200, ge=0, le=100000)
    comments_enabled: bool = False
    comments_pages: Pages = 1
    growth_enabled: bool = False
    video_enabled: bool = False
    max_minutes: int = Field(5, ge=1, le=90)
    batch: int = Field(3, ge=1, le=20)
    min_score: int = Field(7, ge=0, le=10)
    rounds: int = Field(1, ge=1, le=12)
    interval: int = Field(30, ge=1, le=1440)
    douyin: PlatformOptions = Field(default_factory=PlatformOptions)
    xiaohongshu: PlatformOptions = Field(default_factory=PlatformOptions)

    @model_validator(mode="after")
    def validate_authors(self):
        for platform in DOMESTIC:
            options = getattr(self, platform)
            cleaned = []
            for value in options.authors:
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,180}", value):
                    link = urlsplit(value)
                    domain = "douyin.com" if platform == "douyin" else "xiaohongshu.com"
                    prefix = "/user/" if platform == "douyin" else "/user/profile/"
                    if (
                        link.scheme != "https"
                        or link.netloc.lower() not in {domain, "www." + domain}
                        or not link.path.startswith(prefix)
                    ):
                        raise ValueError("请使用正确的博主 ID 或完整主页地址")
                    value = link.path[len(prefix) :].rstrip("/")
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,180}", value):
                        raise ValueError("请检查主页地址")
                cleaned.append(value)
            options.authors = list(dict.fromkeys(cleaned))
        return self

    @classmethod
    def load(cls, data: Path):
        path = data / "config.monitor.json"
        return cls.model_validate_json(path.read_bytes()) if path.is_file() else cls()


def configure(source, options, platform):
    extra = getattr(options, platform)
    for name in PlatformOptions.model_fields:
        setattr(source, name, getattr(extra, name))


def estimate(data: Path, options: MonitorConfig, domestic=True, overseas=True):
    pages = 0
    if domestic:
        domestic_sources = json.loads((data / "config.socialdatax.json").read_bytes())[
            "sources"
        ]
        for platform in DOMESTIC:
            settings = domestic_sources.get(platform) or {}
            if settings.get("enabled"):
                pages += getattr(options, platform).targets(
                    settings.get("keywords", [])
                )
    if overseas and (data / "sources.overseas.json").exists():
        cfg = (
            json.loads((data / "sources.overseas.json").read_bytes()).get("twitter")
            or {}
        )
        if cfg.get("enabled") and cfg.get("mode") == "socialdatax":
            pages += len(cfg.get("keywords", [])) + len(cfg.get("users", []))
    return 10 * pages


class Budget:
    """Reserve up front. A lost response never releases an uncertain charge."""

    def __init__(self, limit):
        self.limit = limit
        self.used = 0
        self.next_at = 0.0

    def check(self, amount):
        if amount < 0 or amount + self.used > self.limit:
            raise ValueError(
                f"预计需 {amount} 积分，剩余预算 {self.limit - self.used} 积分。请减少任务范围或调整预算。"
            )

    def reserve(self, amount):
        self.check(amount)
        self.used += amount

    async def pace(self):
        now = monotonic()
        due = max(self.next_at, now)
        self.next_at = due + 0.22
        if due > now:
            await asyncio.sleep(due - now)


current_budget: ContextVar[Budget | None] = ContextVar(
    "socialdatax_budget", default=None
)
