import asyncio
import os
import unittest
from unittest.mock import patch

import httpx

from backend.macro_research import (
    QUERY_CATALOG,
    collect_macro_research,
    planned_search_specs,
)
from backend.openai_api import OpenAIApiError
from backend.research import (
    PageFetcher,
    ResearchBudget,
    SEARCH_LANGUAGES,
    SEARCH_TIME_RANGES,
    SearchResult,
)
from backend.sources import MACRO_CITABLE_DOMAINS


def result(url, *, citable=True, snippet="trecho da notícia", title="Título"):
    return SearchResult(
        title=title, url=url, snippet=snippet, published_at="2026-12-22T12:00:00Z",
        engines=("google",), citable=citable,
    )


class FakeSource:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    async def search(self, query, *, limit=None, language=None, time_range=None):
        self.calls.append({"query": query, "language": language, "time_range": time_range})
        value = self.handler(query)
        if isinstance(value, Exception):
            raise value
        return value


class MacroCollectorTests(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(os.environ, {
            "MACRO_RESEARCH_MIN_PAGE_CHARS": "400",
            "MACRO_RESEARCH_MAX_SEARCHES": "12",
            "MACRO_RESEARCH_MAX_FETCHES": "10",
            "MACRO_RESEARCH_TIME_RANGE": "week",
        })
        self._env.start()
        self.addCleanup(self._env.stop)

    def fetcher(self, respond=None):
        respond = respond or (lambda _request: httpx.Response(200, html=f"<p>{'Fato macro confirmado. ' * 40}</p>"))
        return PageFetcher(MACRO_CITABLE_DOMAINS, transport=httpx.MockTransport(respond))

    def collect(self, source, *, fetcher=None, budget=None, instrument="WDO", calendar=None):
        return asyncio.run(collect_macro_research(
            instrument, calendar=calendar, budget=budget or ResearchBudget(),
            source=source, fetcher=fetcher or self.fetcher(),
        ))

    def test_catalog_uses_only_closed_set_parameters_for_both_instruments(self):
        for instrument in ("WDO", "WIN"):
            self.assertGreaterEqual(len(QUERY_CATALOG[instrument]), 8)
            for query, language, time_range in QUERY_CATALOG[instrument]:
                self.assertTrue(query.strip())
                self.assertIn(language, SEARCH_LANGUAGES)
                self.assertIn(time_range, SEARCH_TIME_RANGES)

    def test_calendar_high_impact_queries_come_first_and_respect_search_cap(self):
        calendar = [
            {"name": "Core PCE Price Index", "currency": "USD", "impact_level": "high"},
            {"name": "Minor Low Impact", "currency": "USD", "impact_level": "low"},
            {"name": "Fed Chair Speaks", "currency": "USD", "impact_level": "high"},
        ]
        specs = planned_search_specs("WDO", calendar, max_searches=5)
        self.assertEqual(len(specs), 5)
        self.assertIn("Core PCE Price Index USD", specs[0].query)
        self.assertIn("Fed Chair Speaks USD", specs[1].query)
        self.assertEqual(specs[0].language, "en")
        self.assertEqual(specs[0].time_range, "day")
        self.assertFalse(any("Minor Low Impact" in s.query for s in specs))

        budget = ResearchBudget(max_searches=5, max_fetches=2)
        source = FakeSource(lambda _q: [result("https://www.bcb.gov.br/a1")])
        self.collect(source, budget=budget, calendar=calendar)
        self.assertEqual(len(source.calls), 5)
        self.assertEqual(budget.searches, 5)

    def test_only_citable_allowed_deduplicated_urls_are_opened(self):
        def handler(query):
            return [
                result("https://www.bcb.gov.br/noticia/1"),
                result("https://www.bcb.gov.br/noticia/1"),  # duplicate within one search
                result("https://www.bcb.gov.br/noticia/2"),
                result("https://fora-lista.example/x", citable=False),
                result("https://www.bcb.gov.br.nao-existe.example/y", citable=True),
            ]

        source = FakeSource(handler)
        fetched_urls = []

        def respond(request):
            fetched_urls.append(str(request.url))
            return httpx.Response(200, html=f"<p>{'Texto legível confirmado. ' * 30}</p>")

        collection = self.collect(source, fetcher=self.fetcher(respond), budget=ResearchBudget(max_searches=3, max_fetches=10))
        self.assertEqual(sorted(fetched_urls), ["https://www.bcb.gov.br/noticia/1", "https://www.bcb.gov.br/noticia/2"])
        self.assertEqual(collection.readable_urls, set(fetched_urls))
        for page in collection.pages:
            self.assertEqual(page["status"], "ok")
            self.assertTrue(page["text"])
        self.assertEqual(len(collection.search_results), 3)
        self.assertEqual(len(source.calls), 3)

    def test_attempt_download_cap_counts_unreadable_pages_and_fails_honestly(self):
        urls = [f"https://www.bcb.gov.br/noticia/{i}" for i in range(8)]
        source = FakeSource(lambda _q: [result(url) for url in urls])
        fetched = []

        def respond(request):
            fetched.append(str(request.url))
            # Short shell: answers HTTP 200 but below the 400-char readability bar.
            return httpx.Response(200, html="<p>página renderizada por JS</p>")

        budget = ResearchBudget(max_searches=2, max_fetches=2)
        with self.assertRaises(OpenAIApiError) as caught:
            self.collect(source, fetcher=self.fetcher(respond), budget=budget)
        self.assertEqual(caught.exception.code, "research_unavailable")
        self.assertEqual(len(fetched), 2)
        self.assertEqual(budget.fetches, 2)
        self.assertEqual(budget.readable_fetches, 0)

    def test_no_search_results_at_all_is_research_unavailable(self):
        from backend.research import SearchError
        source = FakeSource(lambda _q: [])
        budget = ResearchBudget(max_searches=3)
        with self.assertRaises(OpenAIApiError) as caught:
            self.collect(source, budget=budget)
        self.assertEqual(caught.exception.code, "research_unavailable")
        self.assertEqual(budget.searches, 3)
        self.assertEqual(budget.searched, 0)
        self.assertFalse(budget.evidence()["executed"])

        # Search errors also never mark research as executed.
        source_err = FakeSource(lambda _q: SearchError("SearXNG indisponível"))
        with self.assertRaises(OpenAIApiError):
            self.collect(source_err, budget=ResearchBudget(max_searches=2))
        self.assertEqual(len(source_err.calls), 2)

    def test_context_sizes_are_bounded_per_query_and_per_page(self):
        long_snippet = "s" * 900
        many_results = [
            result(f"https://www.bcb.gov.br/item/{i}", snippet=long_snippet) for i in range(12)
        ]
        source = FakeSource(lambda _q: many_results)
        with patch("backend.macro_research.RESULTS_PER_QUERY_IN_CONTEXT", 3), \
             patch("backend.macro_research.SNIPPET_CHARS_IN_CONTEXT", 100), \
             patch("backend.macro_research.MAX_PAGE_CHARS_IN_CONTEXT", 500):
            collection = self.collect(
                source,
                budget=ResearchBudget(max_searches=1, max_fetches=1),
            )
        entry = collection.search_results[0]
        self.assertEqual(entry["results_count"], 12)
        self.assertEqual(len(entry["results"]), 3)
        self.assertEqual(len(entry["results"][0]["snippet"]), 100)
        self.assertEqual(len(collection.pages[0]["text"]), 500)

    def test_error_and_non_ok_pages_expose_no_text_to_the_model(self):
        urls = ["https://www.bcb.gov.br/boa", "https://www.bcb.gov.br/quebrada"]

        def respond(request):
            if str(request.url).endswith("boa"):
                return httpx.Response(200, html=f"<p>{'Boa página. ' * 50}</p>")
            return httpx.Response(503)

        collection = self.collect(
            FakeSource(lambda _q: [result(u) for u in urls]),
            fetcher=self.fetcher(respond),
            budget=ResearchBudget(max_searches=1, max_fetches=2),
        )
        by_url = {p["url"]: p for p in collection.pages}
        self.assertEqual(by_url["https://www.bcb.gov.br/boa"]["status"], "ok")
        self.assertEqual(by_url["https://www.bcb.gov.br/quebrada"]["status"], "error")
        self.assertEqual(by_url["https://www.bcb.gov.br/quebrada"]["text"], "")
        self.assertEqual(collection.readable_urls, {"https://www.bcb.gov.br/boa"})


if __name__ == "__main__":
    unittest.main()
