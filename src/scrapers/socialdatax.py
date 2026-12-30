"""Public Douyin and Xiaohongshu search through the SocialDataX HTTP API."""

import asyncio
import os
import re
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl, ValidationError

from ..common.datetime import ensure_utc
from ..monitor.config import current_budget
from ..models import ContentItem, SocialDataXConfig, SourceType, TwitterConfig
from .base import BaseScraper, FetchResult
from .social import post_title, tweet_title

PLATFORM_NAMES = {SourceType.DOUYIN: "抖音", SourceType.XIAOHONGSHU: "小红书"}
_ENDPOINTS = {
    SourceType.DOUYIN: "douyin/video/search",
    SourceType.XIAOHONGSHU: "xhs/note/search",
}
METRICS = ("like_count", "collect_count", "comment_count", "share_count")


def _time_range(window: timedelta) -> str:
    # Allow for the time between Horizon computing 'since' and starting the scraper.
    if window <= timedelta(days=1, minutes=1):
        return "day"
    if window <= timedelta(days=7, minutes=1):
        return "week"
    return "all"


def _post_link(raw: object, fallback: str, domains: tuple[str, ...]) -> str:
    """Keep platform-supplied share parameters only on genuine platform links."""
    if isinstance(raw, str):
        try:
            link = HttpUrl(raw)
            host = link.host or ""
            if (
                link.scheme == "https"
                and not link.username
                and not link.password
                and any(host == d or host.endswith("." + d) for d in domains)
            ):
                return str(link)
        except ValidationError:
            pass
    return fallback


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _api_key() -> str:
    key = os.getenv("SOCIALDATAX_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable():
        raise ValueError("请在 .env 中配置有效的 SOCIALDATAX_API_KEY")
    return key


async def api_payload(
    client: httpx.AsyncClient, url: str, key: str, params: dict, *, budget=None, cost=10
) -> dict:
    budget = budget or current_budget.get()
    if budget is not None:
        budget.reserve(cost)
    # 1005 is an explicit, unbilled service failure. Never replay ambiguous timeouts.
    for delay in (0, 5, 15):
        if delay:
            await asyncio.sleep(delay)
        if budget is not None:
            await budget.pace()
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
            json=params,
            timeout=65,
            follow_redirects=False,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or str(payload.get("code")) != "1005":
            break
    if not isinstance(payload, dict):
        raise ValueError("SocialDataX 返回格式异常")
    # A code field, even code=0 with HTTP 200, means an API error.
    if "code" in payload:
        code = str(payload["code"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", code) or key in code:
            code = "unknown"
        raise ValueError(f"SocialDataX 业务错误 ({code})，请检查密钥、积分及调用记录")
    return payload


async def _page(client, url, key, params):
    payload = await api_payload(client, url, key, params)
    if not isinstance(payload.get("items"), list):
        raise ValueError("SocialDataX 响应缺少 items 列表")
    return payload["items"]


class SocialDataXTwitterScraper(BaseScraper):
    """Read a single page per X keyword or public profile, without fetching replies."""

    def __init__(self, config: TwitterConfig, http_client: httpx.AsyncClient):
        super().__init__({"twitter": config}, http_client)
        self.settings = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.settings.enabled:
            return result
        key = _api_key()
        now = datetime.now(UTC)
        for kind, targets in (
            ("user", self.settings.users),
            ("search", self.settings.keywords),
        ):
            labels = dict.fromkeys(
                t.strip().lstrip("@") if kind == "user" else t.strip() for t in targets
            )
            for label in filter(None, labels):
                await result.collect(
                    f"{kind}:{label}",
                    self._posts(kind, label, key, ensure_utc(since), now),
                )
        # Both search and account pages may return the same post.
        tracked = {name.strip().lstrip("@").casefold() for name in self.settings.users}
        result.items = list({item.id: item for item in result.items}.values())
        for item in result.items:
            handle = item.metadata["screen_name"]
            if handle.casefold() in tracked:
                item.metadata["tracked_user"] = handle
        return result

    async def _posts(
        self, kind: str, label: str, key: str, since: datetime, now: datetime
    ):
        base = "https://mcp.socialdatax.com/socialdatax/api/v1/x/"
        if kind == "user":
            path, params = "user/post/list", {"username": label}
        else:
            path, params = "post/search", {"keyword": label, "sort_type": "hot"}
        rows = await _page(self.client, base + path, key, {**params, "page_token": ""})
        posts = []
        for row in rows:
            if (
                not isinstance(row, dict)
                or row.get("reply_to_post_id")
                or row.get("reposted_post")
            ):
                continue
            author = row.get("author")
            handle = (
                _text(author.get("username")).lstrip("@")
                if isinstance(author, dict)
                else ""
            )
            post_id = str(row.get("post_id") or "")
            text = _text(row.get("text"))
            if (
                not text
                or not re.fullmatch(r"[a-zA-Z0-9_]{1,15}", handle)
                or not post_id.isdecimal()
            ):
                continue
            try:
                published = datetime.fromtimestamp(int(row["publish_time"]), UTC)
            except (KeyError, ValueError, TypeError, OverflowError, OSError):
                continue
            if since <= published <= now:
                posts.append(
                    ContentItem(
                        id=self._generate_id("twitter", "tweet", post_id),
                        source_type=SourceType.TWITTER,
                        title=tweet_title(handle, text),
                        content=text,
                        url=f"https://x.com/{handle}/status/{post_id}",
                        author=handle,
                        published_at=published,
                        profile=self.settings.profile,
                        metadata={
                            "tweet_id": post_id,
                            "screen_name": handle,
                            "category": self.settings.category,
                            "favorite_count": row.get("like_count"),
                            "retweet_count": row.get("repost_count"),
                            "reply_count": row.get("reply_count"),
                            "lang": row.get("lang"),
                        },
                    )
                )
        return posts[: max(self.settings.fetch_limit, 0)]


class SocialDataXScraper(BaseScraper):
    def __init__(
        self,
        platform: SourceType,
        config: SocialDataXConfig,
        http_client: httpx.AsyncClient,
    ):
        super().__init__({platform.value: config}, http_client)
        self.platform = platform
        self.settings = config
        self.url = (
            "https://mcp.socialdatax.com/socialdatax/api/v1/" + _ENDPOINTS[platform]
        )

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        cfg = self.settings
        if not cfg.enabled or not (cfg.keywords or cfg.authors):
            return result
        key = _api_key()
        since, now = ensure_utc(since), datetime.now(UTC)
        slots = asyncio.Semaphore(2)
        douyin = self.platform == SourceType.DOUYIN
        endpoint = "douyin/user/video/list" if douyin else "xhs/user/note/list"
        author_url = "https://mcp.socialdatax.com/socialdatax/api/v1/" + endpoint

        async def collect(label, author, cap=0):
            out = FetchResult()
            new_ids = set()
            image_only = not author and label in cfg.image_keywords
            if author:
                params = {"sec_user_id" if douyin else "user_id": label}
            else:
                params = {
                    "keyword": label,
                    "sort_type": cfg.sort_type,
                    "publish_time_range": _time_range(now - since),
                }
                if image_only:
                    params["content_type" if douyin else "note_type"] = "image"
            token = ""
            seen = set()
            pages = (
                cfg.author_pages if author else cfg.keyword_pages.get(label, cfg.pages)
            )
            for page in range(min(pages, 10)):
                try:
                    async with slots:
                        payload = await api_payload(
                            self.client,
                            author_url if author else self.url,
                            key,
                            {**params, "page_token": token},
                        )
                    rows = payload.get("items")
                    if not isinstance(rows, list):
                        raise ValueError("SocialDataX 响应缺少 items 列表")
                    out.successful += 1
                    for raw in rows:
                        if not isinstance(raw, dict):
                            continue
                        item = parse_post(self.platform, cfg, raw, label, since, now)
                        if not item or (
                            image_only and item.metadata["content_type"] != "image"
                        ):
                            continue
                        if author:
                            item.metadata.update(tracked_user=label, keywords=[])
                        out.items.append(item)
                        if cap and item.id not in unique:
                            new_ids.add(item.id)
                            if len(new_ids) >= cap:
                                return out
                    token = _text(payload.get("next_page_token"))
                    if not rows or not token or token in seen:
                        break
                    seen.add(token)
                except Exception as exc:
                    target = "博主 " + label if author else label
                    out.fail(target if not page else f"{target} 第{page + 1}页", exc)
                    break
            return out

        unique = {}

        def merge(out):
            result.failures.update(out.failures)
            result.successful += out.successful
            for item in out.items:
                previous = unique.setdefault(item.id, item)
                if item.metadata.get("tracked_user"):
                    previous.metadata["tracked_user"] = item.metadata["tracked_user"]
                for keyword in item.metadata["keywords"]:
                    if keyword not in previous.metadata["keywords"]:
                        previous.metadata["keywords"].append(keyword)

        targets = [(name, True) for name in cfg.authors] + [
            (word, False) for word in cfg.keywords
        ]
        if cfg.max_items:
            for label, author in targets:
                if len(unique) >= cfg.max_items:
                    break
                merge(await collect(label, author, cfg.max_items - len(unique)))
        else:
            for out in await asyncio.gather(*(collect(*t) for t in targets)):
                merge(out)
        result.items = list(unique.values())
        return result


def parse_post(
    platform: SourceType,
    settings: SocialDataXConfig,
    raw: dict,
    keyword: str,
    since: datetime,
    now: datetime,
) -> ContentItem | None:
    if raw.get("is_ad") or raw.get("is_cooperation_note") or raw.get("is_goods_note"):
        return None
    try:
        published = datetime.fromtimestamp(int(raw["publish_time"]), UTC)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    if not since <= published <= now:
        return None

    douyin = platform == SourceType.DOUYIN
    native_id = str(raw.get("aweme_id" if douyin else "note_id") or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", native_id):
        return None
    if douyin:
        content = _text(raw.get("description"))
        title = post_title(content, cjk_only=True)
        kind = "note" if raw.get("content_type") == "image" else "video"
        url = _post_link(
            raw.get("share_url"),
            f"https://www.douyin.com/{kind}/{native_id}",
            ("douyin.com", "iesdouyin.com"),
        )
    else:
        content = _text(raw.get("summary"))
        title = post_title(_text(raw.get("title")) or content, cjk_only=True)
        url = _post_link(
            raw.get("note_url"),
            f"https://www.xiaohongshu.com/explore/{native_id}",
            ("xiaohongshu.com", "xhslink.com"),
        )
    if not title:
        return None

    author = raw.get("author")
    name = _text(author.get("name")) if isinstance(author, dict) else ""
    user_id = (
        _text(author.get("sec_user_id" if douyin else "user_id"))
        if isinstance(author, dict)
        else ""
    )
    tags = raw.get("topic_tags")
    topics = (
        [
            _text(tag.get("name"))
            for tag in tags
            if isinstance(tag, dict) and _text(tag.get("name"))
        ]
        if isinstance(tags, list)
        else []
    )
    metrics = {k: v for k in METRICS if type(v := raw.get(k)) is int and v >= 0}
    return ContentItem(
        id=f"{platform.value}:{'post' if douyin else 'note'}:{native_id}",
        source_type=platform,
        title=title,
        content=content or None,
        author=name or None,
        url=url,
        published_at=published,
        profile=settings.profile,
        metadata={
            "category": settings.category or platform.value,
            "author_id": user_id,
            "keywords": [keyword],
            "topic_tags": topics,
            "content_type": _text(raw.get("content_type" if douyin else "note_type")),
            **metrics,
        },
    )
