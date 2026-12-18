"""Backend-executed web research for the macroeconomic report.

The configured LLM provider has no hosted search tool, so the backend
declares ordinary function tools (``web_search`` and ``web_fetch``), executes
them locally and feeds the results back to the model. The search source is a
local SearXNG instance; it is free and needs no provider key.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable
from urllib.parse import urlencode, urlsplit

import httpx

from backend.config import (
    macro_research_fetch_max_bytes,
    macro_research_fetch_timeout_seconds,
    macro_research_max_fetches,
    macro_research_max_searches,
    macro_research_max_turns,
    macro_research_search_timeout_seconds,
    searxng_url,
)


# Function tools handed to the model. The names and parameters match the
# hosted-search contract of the provider, so the prompt describes them once.
RESEARCH_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the public web and return up to eight results, each with a "
                "URL, a title and matching passages. Use focused queries about "
                "macroeconomic facts: rates, policy decisions, official data, "
                "balance of payments, prices and the economic calendar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 500},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": (
                "Open one web page and return its readable text. Only pages from "
                "the allowed source list can be opened; every other URL is refused."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "minLength": 8, "maxLength": 1000},
                },
                "required": ["url"],
            },
        },
    },
]


@dataclass(frozen=True)
class SearchResult:
    """One search result offered to the model."""

    title: str
    url: str
    snippet: str
    published_at: str | None
    engines: tuple[str, ...]

    def as_tool_payload(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "published_at": self.published_at,
            "engines": list(self.engines),
        }


@dataclass(frozen=True)
class FetchedPage:
    """The outcome of opening one page."""

    url: str
    status: str
    text: str
    detail: str

    def as_tool_payload(self) -> dict:
        return {"url": self.url, "status": self.status, "text": self.text, "detail": self.detail}


class SearchError(RuntimeError):
    """Raised when the search source cannot answer a query."""


def _timestamp(value: object) -> str | None:
    """Return an ISO 8601 UTC timestamp, or None when the value is unusable."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def host_matches(host: str, domains: Iterable[str]) -> bool:
    """Return whether the host belongs to one of the domains or its subdomains."""
    host = (host or "").lower()
    return any(host == domain or host.endswith("." + domain) for domain in domains)


class SearXNGSearchSource:
    """Search the public web through a local SearXNG instance."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_seconds: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = (base_url if base_url is not None else searxng_url()).rstrip("/")
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else macro_research_search_timeout_seconds()
        self.transport = transport

    async def search(self, query: str, *, limit: int = 8) -> list[SearchResult]:
        """Return the search results of one query."""
        cleaned = (query or "").strip()
        if not cleaned:
            raise SearchError("A consulta de busca web está vazia.")
        parameters = {
            "q": cleaned[:500],
            "format": "json",
            "categories": "news,general",
            "language": "pt-BR",
            "time_range": "day",
        }
        url = f"{self.base_url}/search?{urlencode(parameters)}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.get(url, headers={"Accept": "application/json"})
        except httpx.TimeoutException as exc:
            raise SearchError("A busca web excedeu o tempo limite.") from exc
        except httpx.HTTPError as exc:
            raise SearchError("A busca web não pôde ser executada.") from exc
        if response.status_code >= 400:
            raise SearchError(f"A busca web respondeu HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise SearchError("A busca web respondeu um corpo inválido.") from exc
        raw_results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(raw_results, list):
            raise SearchError("A busca web respondeu um corpo inválido.")
        results = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            link = item.get("url")
            if not isinstance(link, str) or not link.startswith("https://"):
                continue
            engines = item.get("engines")
            results.append(SearchResult(
                title=str(item.get("title") or "")[:300],
                url=link[:1000],
                snippet=str(item.get("content") or "")[:800],
                published_at=_timestamp(item.get("publishedDate")),
                engines=tuple(str(engine) for engine in engines) if isinstance(engines, list) else (),
            ))
            if len(results) >= limit:
                break
        return results


class PageFetcher:
    """Open a page from the allowed source list and return its readable text."""

    def __init__(
        self,
        allowed_domains: Iterable[str],
        *,
        timeout_seconds: float | None = None,
        max_bytes: int | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.allowed_domains = tuple(allowed_domains)
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else macro_research_fetch_timeout_seconds()
        self.max_bytes = max_bytes if max_bytes is not None else macro_research_fetch_max_bytes()
        self.transport = transport

    def is_allowed(self, url: str) -> bool:
        """Return whether the URL may be opened."""
        try:
            parsed = urlsplit(url)
        except ValueError:
            return False
        if parsed.scheme != "https" or parsed.username or parsed.password:
            return False
        return host_matches(parsed.hostname or "", self.allowed_domains)

    async def fetch(self, url: str) -> FetchedPage:
        """Open the URL and return its readable text."""
        if not self.is_allowed(url):
            return FetchedPage(url, "blocked", "", "URL fora da lista de fontes permitidas.")
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport, follow_redirects=True) as client:
                response = await client.get(url, headers={
                    "User-Agent": "AssistedTradingBackend/0.1 (macro research)",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                })
        except httpx.TimeoutException:
            return FetchedPage(url, "error", "", "A página excedeu o tempo limite.")
        except httpx.HTTPError:
            return FetchedPage(url, "error", "", "A página não pôde ser aberta.")
        if response.status_code >= 400:
            return FetchedPage(url, "error", "", f"A página respondeu HTTP {response.status_code}.")
        # A redirect may lead outside the allowed list.
        if not self.is_allowed(str(response.url)):
            return FetchedPage(url, "blocked", "", "O redirecionamento levou a uma URL fora da lista permitida.")
        content = response.content[: self.max_bytes]
        text = extract_text(content.decode(response.encoding or "utf-8", "ignore"))
        return FetchedPage(url, "ok", text, "")


_SCRIPT_PATTERN = re.compile(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>")
_COMMENT_PATTERN = re.compile(r"(?s)<!--.*?-->")
_TAG_PATTERN = re.compile(r"(?s)<[^>]+>")
_WHITESPACE_PATTERN = re.compile(r"\s+")


def extract_text(markup: str) -> str:
    """Return the readable text of an HTML document."""
    without_scripts = _SCRIPT_PATTERN.sub(" ", markup)
    without_comments = _COMMENT_PATTERN.sub(" ", without_scripts)
    without_tags = _TAG_PATTERN.sub(" ", without_comments)
    unescaped = html.unescape(without_tags)
    return _WHITESPACE_PATTERN.sub(" ", unescaped).strip()


class ResearchBudget:
    """Track how much research one macro run may consume."""

    def __init__(
        self,
        *,
        max_searches: int | None = None,
        max_fetches: int | None = None,
        max_turns: int | None = None,
    ):
        self.max_searches = max_searches if max_searches is not None else macro_research_max_searches()
        self.max_fetches = max_fetches if max_fetches is not None else macro_research_max_fetches()
        self.max_turns = max_turns if max_turns is not None else macro_research_max_turns()
        self.searches = 0
        self.fetches = 0
        self.turns = 0

    def allow_search(self) -> bool:
        return self.searches < self.max_searches

    def allow_fetch(self) -> bool:
        return self.fetches < self.max_fetches

    def allow_turn(self) -> bool:
        return self.turns < self.max_turns

    def evidence(self) -> dict:
        """Return the auditable evidence of the research performed."""
        return {
            "searches": self.searches,
            "fetches": self.fetches,
            "turns": self.turns,
            "max_searches": self.max_searches,
            "max_fetches": self.max_fetches,
            "max_turns": self.max_turns,
            "executed": self.searches > 0,
        }


SearchSourceFactory = Callable[[], SearXNGSearchSource]
