"""Small, typed edits to existing config files. Never export .env or the full config."""

import hashlib
import json
import os
import re
from pathlib import Path

from dotenv import dotenv_values
from pydantic import ValidationError

from ..common.files import atomic_write_text
from ..common.url_security import validate_http_url
from ..models import Config, SourcesConfig, SOURCE_REGISTRY
from ..processing.creator_insights import InsightConfig
from ..monitor.config import MonitorConfig, configure
from .library import read_json

FILES = {
    "social": "data/config.socialdatax.json",
    "general": "data/config.json",
    "overseas": "data/sources.overseas.json",
    "analysis": "data/config.creator.json",
    "monitor": "data/config.monitor.json",
    "keys": ".env",
}
KEYS = ("DEEPSEEK_API_KEY", "SOCIALDATAX_API_KEY", "APIFY_TOKEN")
DOMESTIC = ("douyin", "xiaohongshu")


def revision(root):
    h = hashlib.sha256()
    for filename in FILES.values():
        path = root / filename
        if path.is_file():
            if filename == ".env":
                h.update(str(path.stat().st_mtime_ns).encode())
            else:
                h.update(path.read_bytes())
    return h.hexdigest()


def read_settings(root):
    try:
        env = dotenv_values(root / ".env", encoding="utf-8-sig", interpolate=False)
    except PermissionError:
        env = None
    result = {
        "keys": {
            k: bool(os.getenv(k) or env.get(k)) if env is not None else None
            for k in KEYS
        },
        "revision": revision(root),
        "analysis": InsightConfig.load(root / "data").model_dump(),
        "monitor": MonitorConfig.load(root / "data").model_dump(),
    }
    for area in ("social", "general", "overseas"):
        raw = read_json(root / FILES[area])
        if not raw:
            result[area] = {}
            continue
        sources = raw if area == "overseas" else raw["sources"]
        toggles = {}
        for key, value in sources.items():
            if (area == "social" and key not in DOMESTIC) or (
                area == "overseas" and key not in {"rss", "twitter", "github"}
            ):
                continue
            if not value or key not in SOURCE_REGISTRY:
                continue
            rows = value if isinstance(value, list) else [value]
            toggles[key] = [
                dict(
                    enabled=row.get("enabled", True),
                    name=row.get("name")
                    or (
                        row.get("owner", "") + "/" + row.get("repo", "")
                        if row.get("repo")
                        else row.get("type", "")
                    ),
                )
                for row in rows
            ]
        view = result[area] = {"sources": toggles}
        if area == "overseas":
            view["keywords"] = (sources.get("twitter") or {}).get("keywords", [])
            view["users"] = (sources.get("twitter") or {}).get("users", [])
            view["metered"] = (sources.get("twitter") or {}).get(
                "mode"
            ) == "socialdatax"
            continue
        ai = raw["ai"]
        model = ai.get("models", [ai])[0]
        profile = (
            "ai-creator"
            if area == "social"
            else raw.get("processing", {}).get("default_profile", "tech-news")
        )
        rules = raw.get("processing", {}).get("profile_settings", {}).get(profile, {})
        view.update(
            hours=raw.get("collection", {}).get("time_window_hours", 24),
            profile=profile,
            threshold=rules.get("threshold"),
            model=model.get("model", ""),
            provider=model.get("provider", ""),
            concurrency=ai.get("analysis_concurrency", 1),
            languages=ai.get("languages", ["en"]),
            delivery=[
                k
                for k in ("webhook", "email", "wechat")
                if (raw.get(k) or {}).get("enabled")
            ],
        )
        if area == "social":
            for platform in DOMESTIC:
                src = sources.get(platform) or {}
                group = (
                    raw.get("digest", {}).get("category_groups", {}).get(platform, {})
                )
                view[platform] = dict(
                    keywords=src.get("keywords", []),
                    images=src.get("image_keywords", []),
                    limit=group.get("limit", 5),
                    sort=src.get("sort_type", "like_count_descending"),
                )
    return result


def number(value, low, high, decimal=False):
    if (
        type(value) not in ((int, float) if decimal else (int,))
        or not low <= value <= high
    ):
        raise ValueError(f"数值须在 {low} 到 {high} 之间")
    return value


def words(values):
    if (
        not isinstance(values, list)
        or len(values) > 100
        or not all(
            isinstance(v, str) and 0 < len(v.strip()) <= 100 and v.isprintable()
            for v in values
        )
    ):
        raise ValueError("请检查关键词，每项不超过 100 个字符")
    return list(dict.fromkeys(v.strip() for v in values))


def save_keys(path, values):
    text = path.read_bytes().decode("utf-8-sig") if path.exists() else ""
    for key, value in values.items():
        if (
            key not in KEYS
            or not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9_.:/+=~-]{3,1024}", value)
        ):
            raise ValueError("请检查密钥格式，不要包含空格或引号")
        line = f"{key}={value}"
        text, n = re.subn(
            r"(?m)^[ \t]*(?:export[ \t]+)?" + key + r"[ \t]*=[^\r\n]*", line, text
        )
        if not n:
            text = text.rstrip("\r\n") + ("\n" if text else "") + line + "\n"
    if os.name == "nt" and path.exists():
        # Keep the file's restricted Windows ACL when updating an existing .env.
        with path.open("r+b") as stream:
            original = stream.read()
            try:
                stream.seek(0)
                stream.write(text.encode("utf-8"))
                stream.truncate()
                stream.flush()
            except OSError:
                stream.seek(0)
                stream.write(original)
                stream.truncate()
                raise
    else:
        atomic_write_text(path, text)


def patch(raw, area, values, monitor=None):
    sources = raw if area == "overseas" else raw["sources"]
    for field, value in values.items():
        if field == "switches" and isinstance(value, dict):
            for key, flags in value.items():
                if key not in SOURCE_REGISTRY or key not in sources:
                    raise ValueError("未知信息源")
                rows = (
                    sources[key] if isinstance(sources[key], list) else [sources[key]]
                )
                if (
                    not isinstance(flags, list)
                    or len(rows) != len(flags)
                    or any(type(f) is not bool for f in flags)
                ):
                    raise ValueError("请刷新信息源列表")
                for row, flag in zip(rows, flags):
                    row["enabled"] = flag
        elif area == "overseas":
            if field == "users":
                handles = {}
                for word in words(value):
                    handle = word.removeprefix("@")
                    if not re.fullmatch(r"[a-zA-Z0-9_]{1,15}", handle):
                        raise ValueError(
                            "请输入 X 用户名，可带 @，只允许 1 到 15 位英文字母、数字或下划线"
                        )
                    handles.setdefault(handle.casefold(), handle)
                if (
                    not sources.get("twitter")
                    or sources["twitter"].get("mode") != "socialdatax"
                ):
                    raise ValueError("请先在海外来源中配置 X 的 SocialDataX 模式")
                sources["twitter"]["users"] = list(handles.values())
            elif field == "keywords":
                sources["twitter"]["keywords"] = words(value)
            elif field == "feed":
                name, url = value["name"].strip(), value["url"].strip()
                if (
                    not name
                    or len(name) > 100
                    or not url.startswith("https://")
                    or len(url) > 1000
                ):
                    raise ValueError("请填写订阅名和 HTTPS 地址")
                sources.setdefault("rss", []).append(
                    {"name": name, "url": validate_http_url(url)}
                )
            elif (
                field == "repo"
                and isinstance(value, str)
                and re.fullmatch(r"[\w.-]+/[\w.-]+", value)
            ):
                owner, repo = value.split("/")
                sources.setdefault("github", []).append(
                    {"type": "repo_releases", "owner": owner, "repo": repo}
                )
            else:
                raise ValueError("仓库格式应为 owner/repo")
        elif field == "hours":
            raw.setdefault("collection", {})["time_window_hours"] = number(
                value, 1, 8760
            )
        elif field == "threshold":
            proc = raw.setdefault("processing", {})
            name = (
                "ai-creator"
                if area == "social"
                else proc.get("default_profile", "tech-news")
            )
            rules = proc.setdefault("profile_settings", {}).setdefault(name, {})
            rules["threshold"] = number(value, 0, 10, True)
        elif (
            field == "model"
            and isinstance(value, str)
            and re.fullmatch(r"[\w.:\-+/]{1,120}", value)
        ):
            ai = raw["ai"]
            ai.get("models", [ai])[0]["model"] = value
        elif field == "concurrency":
            raw["ai"]["analysis_concurrency"] = number(value, 1, 24)
        elif area == "social" and field in DOMESTIC and isinstance(value, dict):
            src = sources[field]
            if "keywords" in value:
                src["keywords"] = words(value["keywords"])
                src["image_keywords"] = [
                    v for v in words(value.get("images", [])) if v in src["keywords"]
                ]
            if "sort" in value:
                src["sort_type"] = value["sort"]
            if "limit" in value:
                raw["digest"]["category_groups"][field]["limit"] = number(
                    value["limit"], 1, 100
                )
        else:
            raise ValueError("不支持的配置项或格式")
    config = (
        SourcesConfig.model_validate(sources)
        if area == "overseas"
        else Config.model_validate(raw).sources
    )
    if monitor and area == "social":
        for platform in DOMESTIC:
            source = getattr(config, platform, None)
            if source:
                configure(source, monitor, platform)
    counts = config.enabled_target_counts()
    if area == "overseas" and set(counts) - {"github", "twitter", "rss"}:
        raise ValueError("海外配置只支持 GitHub、X 和 RSS")
    if area == "social" and set(counts) - set(DOMESTIC):
        raise ValueError("国内配置只支持抖音和小红书")
    if not counts or (area == "social" and not set(counts).intersection(DOMESTIC)):
        raise ValueError("至少保留一个启用且有采集目标的信息源")


def update_settings(root: Path, payload: dict):
    area, values = payload.get("area"), payload.get("values")
    if (
        not isinstance(area, str)
        or area not in FILES
        or not isinstance(values, dict)
        or not values
    ):
        raise ValueError("没有可保存的设置")
    if payload.get("revision") != revision(root):
        raise ValueError("配置已变化，请刷新后再试")
    path = root / FILES[area]
    if path.is_symlink():
        raise ValueError("请直接编辑链接指向的配置文件")
    if area == "keys":
        save_keys(path, values)
        return
    raw = read_json(path)
    if not raw and (area not in ("analysis", "monitor") or path.exists()):
        raise ValueError("请先创建有效的配置文件")
    try:
        if area == "monitor":
            merged = MonitorConfig.load(root / "data").model_dump()
            for k, v in values.items():
                merged[k] = (
                    {**merged[k], **v} if k in DOMESTIC and isinstance(v, dict) else v
                )
            raw = MonitorConfig.model_validate(merged).model_dump()
        elif area == "analysis":
            raw = InsightConfig.model_validate({**raw, **values}).model_dump()
        else:
            patch(
                raw,
                area,
                values,
                MonitorConfig.load(root / "data") if area == "social" else None,
            )
    except (ValidationError, KeyError, AttributeError, TypeError, IndexError):
        raise ValueError("配置格式不正确，请检查输入") from None
    backup = root / "data/dashboard"
    backup.mkdir(exist_ok=True)
    if path.exists():
        atomic_write_text(
            backup / (path.name + ".bak"), path.read_text(encoding="utf-8-sig")
        )
    atomic_write_text(path, json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
