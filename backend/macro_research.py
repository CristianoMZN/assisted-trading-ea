"""Deterministic backend collection for the macroeconomic analysis agent.

The macro LLM never searches and never calls tools: this module chooses the
queries from an instrument catalog plus high-impact calendar events, runs them
against local SearXNG, opens pages from the allowed source list and packages
both the raw search results and the fetched page texts for one synthesis call.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from backend.openai_api import OpenAIApiError
from backend.research import (
    PageFetcher,
    ResearchBudget,
    SearchError,
    SearchResult,
    SearXNGSearchSource,
)
from backend.sources import MACRO_CITABLE_DOMAINS


# Hard bounds for what goes into the single synthesis prompt, independent of
# how many results SearXNG returned or how long a fetched page was.
RESULTS_PER_QUERY_IN_CONTEXT = 10
SNIPPET_CHARS_IN_CONTEXT = 500
MAX_PAGE_CHARS_IN_CONTEXT = 12000
CALENDAR_QUERIES_LIMIT = 3
SEARCH_CONCURRENCY = 3
FETCH_CONCURRENCY = 4

# Each entry is (query, language, time_range) with closed-set values accepted
# by SearXNGSearchSource (language: pt-BR or en; time_range: day or week).
QUERY_CATALOG: dict[str, tuple[tuple[str, str, str], ...]] = {
    "WDO": (
        ("BCB leilão swap cambial hoje intervenção câmbio", "pt-BR", "day"),
        ("dólar hoje real câmbio fechamento", "pt-BR", "day"),
        ("BCB fluxo cambial semana saldo", "pt-BR", "week"),
        ("Boletim Focus câmbio Selic IPCA mercado", "pt-BR", "week"),
        ("Copom ata comunicado Selic Banco Central", "pt-BR", "day"),
        ("leilão Tesouro Nacional NTN-B LFT demanda fiscal Brasil CDS", "pt-BR", "week"),
        ("FOMC Fed rate expectations two-year treasury yield", "en", "day"),
        ("Treasury auction 10-year demand Fed speakers rate path", "en", "week"),
        ("US CPI PCE inflation report actual forecast previous", "en", "day"),
        ("US payroll JOLTS jobless claims ISM report actual forecast", "en", "week"),
        ("CFTC Commitments of Traders dollar index BRL positioning", "en", "week"),
        ("oil price OPEC iron ore China stimulus emerging currencies today", "en", "day"),
    ),
    "WIN": (
        ("Ibovespa hoje fechamento bolsa B3", "pt-BR", "day"),
        ("fluxo estrangeiro B3 bolsa investidor estrangeiro semana", "pt-BR", "week"),
        ("Boletim Focus Selic IPCA mercado expectativas Brasil", "pt-BR", "week"),
        ("Copom Selic comunicado decisão juros Brasil", "pt-BR", "day"),
        ("arcabouço fiscal resultado primário Tesouro leilões Brasil", "pt-BR", "week"),
        ("juros futuros DI1 curva DI B3 reação fiscal", "pt-BR", "day"),
        ("Fed interest rates FOMC US Treasury yields global markets", "en", "day"),
        ("global stocks risk appetite US dollar emerging markets today", "en", "day"),
        ("iron ore price China stimulus steel Vale", "en", "week"),
        ("oil price Brent OPEC Petrobras commodities", "en", "week"),
        ("Ibovespa Vale Petrobras bancos dividendos resultado trimestre", "pt-BR", "week"),
        ("dólar hoje câmbio real apetite risco exterior", "pt-BR", "day"),
    ),
}


@dataclass(frozen=True)
class SearchSpec:
    query: str
    language: str
    time_range: str


@dataclass
class MacroCollection:
    """Raw search results and fetched pages collected by the backend."""

    search_results: list[dict]
    pages: list[dict]
    readable_urls: set[str]

    def prompt_blocks(self) -> dict:
        return {
            "search_results": self.search_results,
            "pages": self.pages,
        }


def calendar_search_specs(calendar: list[dict] | None, *, limit: int = CALENDAR_QUERIES_LIMIT) -> list[SearchSpec]:
    """Build focused English queries from high-impact calendar events."""
    specs: list[SearchSpec] = []
    for event in calendar or []:
        if len(specs) >= limit:
            break
        if not isinstance(event, dict) or event.get("impact_level") != "high":
            continue
        name = str(event.get("name") or "").strip()
        currency = str(event.get("currency") or "").strip()
        if name and currency:
            specs.append(SearchSpec(f"{name} {currency} actual forecast previous", "en", "day"))
    return specs


def planned_search_specs(instrument: str, calendar: list[dict] | None, max_searches: int) -> list[SearchSpec]:
    """Order calendar queries first and fill remaining slots with the catalog."""
    if instrument not in QUERY_CATALOG:
        raise ValueError("instrument must be WIN or WDO")
    candidates = calendar_search_specs(calendar) + [
        SearchSpec(query, language, time_range)
        for query, language, time_range in QUERY_CATALOG[instrument]
    ]
    planned: list[SearchSpec] = []
    seen: set[str] = set()
    for spec in candidates:
        key = spec.query.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        planned.append(spec)
        if len(planned) >= max_searches:
            break
    return planned


async def collect_macro_research(
    instrument: str,
    *,
    calendar: list[dict] | None = None,
    budget: ResearchBudget | None = None,
    source: SearXNGSearchSource | None = None,
    fetcher: PageFetcher | None = None,
) -> MacroCollection:
    """Run the backend searches and page downloads without involving the LLM."""
    if instrument not in QUERY_CATALOG:
        raise ValueError("instrument must be WIN or WDO")
    budget = budget if budget is not None else ResearchBudget()
    source = source if source is not None else SearXNGSearchSource()
    fetcher = fetcher if fetcher is not None else PageFetcher(MACRO_CITABLE_DOMAINS)
    specs = planned_search_specs(instrument, calendar, budget.max_searches)
    search_sem = asyncio.Semaphore(SEARCH_CONCURRENCY)

    async def run_search(spec: SearchSpec) -> tuple[dict, list[SearchResult]]:
        async with search_sem:
            if not budget.allow_search():
                return ({
                    "query": spec.query, "language": spec.language, "time_range": spec.time_range,
                    "status": "skipped_budget", "results_count": 0, "results": [],
                }, [])
            budget.searches += 1
            try:
                results = await source.search(
                    spec.query, language=spec.language, time_range=spec.time_range
                )
            except SearchError as exc:
                budget.record_search(
                    spec.query, results=0, error=str(exc),
                    language=spec.language, time_range=spec.time_range,
                )
                return ({
                    "query": spec.query, "language": spec.language, "time_range": spec.time_range,
                    "status": "error", "results_count": 0, "results": [], "detail": str(exc),
                }, [])
            if results:
                budget.searched += 1
            budget.record_search(
                spec.query, results=len(results),
                language=spec.language, time_range=spec.time_range,
            )
            items = []
            for result in results[:RESULTS_PER_QUERY_IN_CONTEXT]:
                item = result.as_dict()
                item["snippet"] = item["snippet"][:SNIPPET_CHARS_IN_CONTEXT]
                items.append(item)
            return ({
                "query": spec.query, "language": spec.language, "time_range": spec.time_range,
                "status": "ok", "results_count": len(results), "results": items,
            }, results)

    search_outcomes = await asyncio.gather(*(run_search(spec) for spec in specs))
    search_results = [entry for entry, _results in search_outcomes]
    if budget.searched == 0:
        raise OpenAIApiError(
            "research_unavailable",
            "Nenhuma consulta ao SearXNG devolveu resultados de busca nesta execução.",
            retryable=True,
        )

    candidate_urls: list[str] = []
    seen_urls: set[str] = set()
    for _entry, results in search_outcomes:
        for result in results:
            if not result.citable or not fetcher.is_allowed(result.url):
                continue
            if result.url not in seen_urls:
                seen_urls.add(result.url)
                candidate_urls.append(result.url)
            if len(candidate_urls) >= budget.max_fetches:
                break
        if len(candidate_urls) >= budget.max_fetches:
            break

    fetch_sem = asyncio.Semaphore(FETCH_CONCURRENCY)
    readable_urls: set[str] = set()

    async def run_fetch(url: str) -> dict | None:
        async with fetch_sem:
            if not budget.allow_fetch():
                return None
            budget.fetches += 1
            page = await fetcher.fetch(url)
            if page.status == "ok":
                budget.readable_fetches += 1
                readable_urls.add(url)
            budget.record_fetch(url, status=page.status, text_length=len(page.text), detail=page.detail)
            return {
                "url": url,
                "status": page.status,
                "text": page.text[:MAX_PAGE_CHARS_IN_CONTEXT] if page.status == "ok" else "",
                "detail": page.detail,
            }

    fetched = await asyncio.gather(*(run_fetch(url) for url in candidate_urls))
    pages = [page for page in fetched if page is not None]
    if not readable_urls:
        raise OpenAIApiError(
            "research_unavailable",
            "Nenhuma página da lista permitida retornou texto legível nesta execução.",
            retryable=True,
        )

    return MacroCollection(
        search_results=search_results,
        pages=pages,
        readable_urls=readable_urls,
    )
