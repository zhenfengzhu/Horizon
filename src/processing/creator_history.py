"""Index archived report sections for interactive search and previous-day context."""

from collections import Counter
from datetime import date, timedelta
import html
from pathlib import Path
import re

from .history import HistoryEntry, _plain_text, _rank, _read_entries, _tokenize
from ..common.links import http_link

_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s]+?)\)(?=\s|$)")
_SECTIONS = re.compile(r"(?m)^## (.+?)\s*$")
_ENTRIES = re.compile(r"(?m)^###\s+(?:\d+\s+)?(.+)$")
_ARCHIVE = re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")
_GENERAL = re.compile(r"horizon-\d{4}-\d{2}-\d{2}-[a-zA-Z]{2,8}(?:[-_][\w]{1,8})*\.md")


def _clean(text):
    return _plain_text(_LINK.sub(r"\1", text).replace("*", ""))


def _stories(doc):
    """Ignore secondary citations, background lookups and previously generated history."""
    pieces = _SECTIONS.split(doc)
    for heading, body in zip(pieces[1::2], pieces[2::2]):
        if heading == "海外 AI 动态":
            for line in body.splitlines():
                if line.startswith("- ") and (link := _LINK.search(line)):
                    yield (
                        _clean(link[1]),
                        _clean(line[link.end() :]),
                        html.unescape(link[2]),
                    )
        elif heading in {
            "跨平台选题",
            "国内选题解读",
            "今日选题解读",
            "抖音精选",
            "小红书精选",
        }:
            blocks = _ENTRIES.split(body)
            for title, content in zip(blocks[1::2], blocks[2::2]):
                link = _LINK.search(title) or _LINK.search(content)
                description = next(
                    (
                        line
                        for line in content.splitlines()
                        if line.strip()
                        and not line.startswith(
                            ("*查看原文", "参考作品", "---", "国内取样说明", "**")
                        )
                        and not (line.startswith("*") and line.endswith("*"))
                    ),
                    "",
                )
                yield (
                    _clean(title),
                    _clean(description),
                    html.unescape(link[2]) if link else "",
                )


class Archive:
    def __init__(self, data: Path, before: date, days: int):
        self.entries = []
        since = before - timedelta(days=days)
        for kind, folder in (
            ("creator", "creator-daily"),
            ("domestic", "social-daily"),
        ):
            for path in (data / folder).glob("*.md"):
                if path.is_symlink() or not _ARCHIVE.fullmatch(path.name):
                    continue
                try:
                    day = date.fromisoformat(path.stem)
                    if not since <= day < before:
                        continue
                    content = path.read_text(encoding="utf-8-sig")
                except (ValueError, OSError):
                    continue
                for title, body, url in _stories(content):
                    terms = Counter(_tokenize(f"{title} {title} {body}"))
                    self.entries.append(
                        HistoryEntry(
                            title, url, body[:220], day, f"{kind}/{path.stem}", terms
                        )
                    )
        for entry in _read_entries(data / "summaries"):
            if (
                since <= entry.digest_date < before
                and _GENERAL.fullmatch(entry.filename)
                and not entry.filename.endswith("-preview.md")
            ):
                self.entries.append(
                    HistoryEntry(
                        entry.title,
                        entry.url,
                        entry.summary[:220],
                        entry.digest_date,
                        "general/" + Path(entry.filename).stem,
                        entry.terms,
                    )
                )

    def search(self, query: str, limit=15, *, related=False):
        terms = set(_tokenize(query))
        seen = set()
        results = []
        for entry in _rank(self.entries, query):
            overlap = terms.intersection(entry.terms)
            if (
                related
                and len(overlap) < 2
                and not any(
                    len(t) >= 4 and t not in {"agent", "code", "tools", "模型"}
                    for t in overlap
                )
            ):
                continue
            key = (entry.digest_date, entry.title.casefold())
            if key in seen:
                continue
            seen.add(key)
            results.append(
                dict(
                    title=entry.title,
                    day=entry.digest_date.isoformat(),
                    report=entry.filename,
                    text=entry.summary,
                    url=http_link(entry.url) or "",
                )
            )
            if len(results) >= limit:
                break
        return results
