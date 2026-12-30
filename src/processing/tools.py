"""Built-in tools available to enrichment blocks."""

import asyncio
import io
import os
from dataclasses import dataclass
from datetime import timezone
import logging
from pathlib import Path
from time import monotonic
from typing import Any

from ddgs import DDGS
import feedparser
import httpx

from ..common.html import html_to_text
from ..common.links import http_link
from ..common.url_security import _read_bounded_body
from ..models import ContentItem
from .history import HistorySearchTool

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolResult:
    request_id: str
    block_id: str
    tool: str
    results: list[dict[str, str]]


def _search_links(query: str, timeout: float) -> list[dict[str, str]]:
    """Up to three results the summarizer can link.

    Some ``ddgs`` backends (brave) answer with relative ``/go/v1/...`` redirects, so ask for
    more. Backends are picked at random, so one retry usually reaches another. The retry gets
    only the time left: a search thread abandoned at the deadline still delays the run's end.
    """
    deadline, left = monotonic() + timeout, timeout
    for _ in range(2):
        found = DDGS(timeout=max(1, int(left))).text(query, max_results=10) or []
        linked = [{**r, "href": link} for r in found if (link := http_link(r.get("href", "")))]
        left = deadline - monotonic()
        if linked or not found or left <= 0:
            return linked[:3]
    return []


async def _report_search(query: str) -> list[dict[str, str]]:
    """Use a cancellable search request in the local report worker.

    DDGS uses a thread pool whose pending requests can block worker shutdown.
    """
    async with httpx.AsyncClient(timeout=httpx.Timeout(10,connect=5)) as client:
        for attempt in range(2):
            try:
                async with client.stream(
                    "GET", "https://www.bing.com/search",params={"q":query,"format":"rss"},
                    headers={"User-Agent":"Horizon/1.0","Accept":"application/rss+xml"},
                ) as response:
                    response.raise_for_status()
                    page=await _read_bounded_body(response,1024*1024)
                break
            except httpx.TransportError:
                if attempt:
                    raise
    rows=[]
    for entry in feedparser.parse(io.BytesIO(page.content)).entries:
        url=http_link(entry.get("link",""))
        text=html_to_text(entry.get("summary","")).strip()
        if url and text:
            rows.append(dict(title=html_to_text(entry.get("title","")),url=url,text=text))
    return rows[:6]


class WebSearchTool:
    name = "web_search"
    default_timeout_sec = 60.0

    def __init__(self, *, report: bool=False):
        self.report=report

    @staticmethod
    def validate_arguments(arguments: dict[str, Any]) -> None:
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("web_search requires a non-empty query")

    async def execute(self, arguments: dict[str, Any]) -> list[dict[str, str]]:
        self.validate_arguments(arguments)
        query = arguments["query"]
        try:
            timeout_sec = max(0.1, float(os.getenv("HORIZON_WEB_SEARCH_TIMEOUT", self.default_timeout_sec)))
        except ValueError:
            timeout_sec = self.default_timeout_sec
        try:
            if self.report:
                return await asyncio.wait_for(_report_search(query.strip()),timeout=min(25,timeout_sec))
            raw = await asyncio.wait_for(
                asyncio.to_thread(_search_links, query.strip(), timeout_sec),
                timeout=timeout_sec,
            )
        except asyncio.TimeoutError:
            logger.warning("web_search timed out after %.1fs for %r", timeout_sec, query)
            return []
        except Exception as exc:
            logger.warning("web_search failed for %r: %s", query, exc)
            return []
        return [
            {
                "title": str(result.get("title", "")),
                "url": result["href"],
                "text": str(result.get("body", "")),
            }
            for result in raw
        ]


class ToolRegistry:
    """Small allowlisted registry for executable profile tools."""

    def __init__(self, summaries_dir: Path | None = None):
        self._tools = {
            WebSearchTool.name: WebSearchTool(),
            HistorySearchTool.name: HistorySearchTool(summaries_dir),
        }

    @property
    def names(self) -> set[str]:
        return set(self._tools)

    def validate_arguments(self, tool: str, arguments: dict[str, Any]) -> None:
        """Raise ValueError if the tool would reject these arguments."""
        self._tools[tool].validate_arguments(arguments)

    async def execute(
        self,
        request_id: str,
        block_id: str,
        tool: str,
        arguments: dict[str, Any],
        current_item: ContentItem | None = None,
    ) -> ToolResult:
        try:
            implementation = self._tools[tool]
        except KeyError as exc:
            raise ValueError(f"Unknown enrichment tool: {tool}") from exc
        if isinstance(implementation, HistorySearchTool) and current_item is not None:
            results = await implementation.execute(
                arguments,
                before=current_item.published_at.astimezone(timezone.utc).date(),
                exclude_url=str(current_item.url),
            )
        else:
            results = await implementation.execute(arguments)
        return ToolResult(
            request_id=request_id,
            block_id=block_id,
            tool=tool,
            results=results,
        )
