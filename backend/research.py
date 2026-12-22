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
    macro_research_min_page_chars,
    macro_research_search_limit,
    macro_research_search_timeout_seconds,
    macro_research_time_range,
    macro_research_user_agent,
    searxng_url,
)
from backend.sources import MACRO_CITABLE_DOMAINS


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
                    "language": {
                        "type": "string",
                        "enum": ["pt-BR", "en"],
                        "description": (
                            "Optional query language: pt-BR for the Brazilian "
                            "press and official sources, en for the American "
                            "and global press. Default pt-BR."
                        ),
                    },
                    "time_range": {
                        "type": "string",
                        "enum": ["day", "week"],
                        "description": (
                            "Optional recency window: day for intraday themes "
                            "and week for weekly data and positioning. When "
                            "omitted the run default (week) applies."
                        ),
                    },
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
    citable: bool = False

    def as_tool_payload(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "published_at": self.published_at,
            "engines": list(self.engines),
            "citable": self.citable,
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


# URL fragments of quote and aggregator pages. They carry a price, not a
# dated fact, and the report prompt rejects them; demoting them keeps the
# citable articles at the head of the search result.
_QUOTE_PAGE_MARKERS = (
    "/cotacao", "/cotacoes", "/preco-de-", "/dolar-hoje", "/conversor",
    "/indices-economicos", "/historical-data", "/rates", "/charts/",
    "/calculator", "/moeda", "/price-chart",
)

# URL and title fragments of educational, glossary and simulator pages. They
# explain what an instrument or a market concept is, not what is happening
# now; the report prompt already rejects them and the ranking keeps them
# below the quote pages so they only reach the model on short result lists.
_EDUCATIONAL_PAGE_MARKERS = (
    "/o-que-e", "/o-que-e-", "/o_que_e", "-o-que-e-", "/glossario", "/glossary",
    "/como-operar", "/como-investir", "/curso", "/cursos", "/tutorial",
    "/simulador", "/apostila", "/educacional", "/educacao-financeira",
    "/definicao", "/what-is-", "/what-is.html", "o-que-e-ptax",
)


def _educational_page(result: SearchResult) -> bool:
    """Return whether the result looks like an educational or glossary page."""
    haystack = " ".join((result.url.lower(), result.title.lower()))
    return any(marker in haystack for marker in _EDUCATIONAL_PAGE_MARKERS)


def is_citable_url(url: str) -> bool:
    """Return whether the URL belongs to a source the report may cite."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    return host_matches(parsed.hostname or "", MACRO_CITABLE_DOMAINS)


def _result_rank(result: SearchResult) -> tuple[int, int]:
    """Return the sort key of a search result: citable articles first, then
    quote pages, then educational and glossary pages."""
    url = result.url.lower()
    if _educational_page(result):
        demotion = 2
    elif any(marker in url for marker in _QUOTE_PAGE_MARKERS):
        demotion = 1
    else:
        demotion = 0
    return (0 if result.citable else 1, demotion)


# Languages the web_search tool accepts, validated fail-closed before the
# request reaches the SearXNG instance.
SEARCH_LANGUAGES = ("pt-BR", "en")

# Recency windows the web_search tool accepts per query. The global default
# stays a week; intraday themes narrow it to a single day.
SEARCH_TIME_RANGES = ("day", "week")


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

    async def search(
        self, query: str, *, limit: int | None = None,
        language: str | None = None, time_range: str | None = None,
    ) -> list[SearchResult]:
        """Return the search results of one query, citable articles first.

        ``language`` and ``time_range`` narrow one query: an English query
        reaches the American press and an intraday theme uses a one-day
        window. Invalid values are rejected instead of silently falling
        back, so a malformed tool call never turns into a wrong search.
        """
        cleaned = (query or "").strip()
        if not cleaned:
            raise SearchError("A consulta de busca web está vazia.")
        selected_language = language if language is not None else "pt-BR"
        if selected_language not in SEARCH_LANGUAGES:
            raise SearchError(
                "A consulta de busca web usa um idioma não suportado; "
                "use pt-BR ou en."
            )
        selected_time_range = time_range if time_range is not None else macro_research_time_range()
        if selected_time_range and selected_time_range not in SEARCH_TIME_RANGES:
            raise SearchError(
                "A consulta de busca web usa uma janela temporal não suportada; "
                "use day ou week."
            )
        if limit is None:
            limit = macro_research_search_limit()
        parameters = {
            "q": cleaned[:500],
            "format": "json",
            "categories": "news,general",
            "language": selected_language,
        }
        if selected_time_range:
            parameters["time_range"] = selected_time_range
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
                citable=is_citable_url(link),
            ))
        # The engine order mixes articles with quote pages and with domains the
        # report may not cite; rank before handing the list to the model.
        results.sort(key=_result_rank)
        return results[:limit]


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
                    "User-Agent": macro_research_user_agent(),
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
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
        minimum = macro_research_min_page_chars()
        if len(text) < minimum:
            # The page answered but exposes no readable text: it is rendered by
            # JavaScript. Reporting it as readable would make the model believe
            # it confirmed the fact.
            return FetchedPage(
                url, "unreadable", "",
                "A página não expôs texto legível; confirme o fato em outra fonte.",
            )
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
    """Track how much research one macro run may consume.

    The budget counts what the run really achieved, not what it attempted: a
    blocked or unreadable page does not consume the download budget, and only
    a search that returned results marks the research as executed.
    """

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
        self.searched = 0
        self.fetches = 0
        self.readable_fetches = 0
        self.turns = 0
        self.calls: list[dict] = []

    def allow_search(self) -> bool:
        return self.searches < self.max_searches

    def allow_fetch(self) -> bool:
        return self.readable_fetches < self.max_fetches

    def allow_turn(self) -> bool:
        return self.turns < self.max_turns

    def record_search(self, query: str, *, results: int, error: str | None = None,
                      language: str = "", time_range: str = "") -> None:
        """Record one web search attempt and its outcome."""
        self.calls.append({
            "tool": "web_search",
            "query": query[:200],
            "status": "error" if error else "ok",
            "results": results,
            "detail": error or "",
            "language": language[:10],
            "time_range": time_range[:10],
        })

    def record_fetch(self, url: str, *, status: str, text_length: int, detail: str = "") -> None:
        """Record one page download and its outcome."""
        self.calls.append({
            "tool": "web_fetch",
            "url": url[:300],
            "status": status,
            "text_length": text_length,
            "detail": detail[:200],
        })

    def evidence(self) -> dict:
        """Return the auditable evidence of the research performed."""
        return {
            "searches": self.searches,
            "searched": self.searched,
            "fetches": self.fetches,
            "readable_fetches": self.readable_fetches,
            "turns": self.turns,
            "max_searches": self.max_searches,
            "max_fetches": self.max_fetches,
            "max_turns": self.max_turns,
            "executed": self.searched > 0,
            "calls": self.calls,
        }


SearchSourceFactory = Callable[[], SearXNGSearchSource]
