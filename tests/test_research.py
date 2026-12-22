import asyncio
import unittest

import httpx

from backend.research import (
    PageFetcher,
    ResearchBudget,
    SearXNGSearchSource,
    SearchError,
    extract_text,
    host_matches,
)


ALLOWED = ("www.bcb.gov.br", "www.reuters.com")


class SearXNGSearchSourceTests(unittest.TestCase):
    def test_results_are_normalized_and_filtered(self):
        payload = {
            "results": [
                {"title": "Fed decide", "url": "https://www.federalreserve.gov/a", "content": "Texto",
                 "publishedDate": "2026-12-18T10:00:00Z", "engines": ["google", "bing"]},
                {"title": "Insegura", "url": "http://inseguro.example/a", "content": "x"},
                {"title": "Outro", "url": "https://www.reuters.com/b", "content": "y"},
            ],
        }

        def respond(request):
            self.assertIn("format=json", str(request.url))
            self.assertIn("q=", str(request.url))
            return httpx.Response(200, json=payload)

        source = SearXNGSearchSource("http://localhost:8080", transport=httpx.MockTransport(respond))
        results = asyncio.run(source.search("juros Fed"))
        self.assertEqual([result.url for result in results],
                         ["https://www.federalreserve.gov/a", "https://www.reuters.com/b"])
        self.assertEqual(results[0].engines, ("google", "bing"))
        self.assertEqual(results[0].published_at, "2026-12-18T10:00:00Z")
        self.assertEqual(results[0].as_dict()["title"], "Fed decide")

    def test_provider_failures_are_reported_as_search_errors(self):
        for response, diagnostic in (
            (httpx.Response(503), "HTTP 503"),
            (httpx.Response(200, text="nao e json"), "corpo inválido"),
        ):
            with self.subTest(diagnostic=diagnostic):
                source = SearXNGSearchSource("http://localhost:8080", transport=httpx.MockTransport(lambda _r: response))
                with self.assertRaises(SearchError) as caught:
                    asyncio.run(source.search("juros"))
                self.assertIn(diagnostic, str(caught.exception))

    def test_empty_query_is_rejected(self):
        source = SearXNGSearchSource("http://localhost:8080")
        with self.assertRaises(SearchError):
            asyncio.run(source.search("   "))

    def test_language_and_time_range_reach_the_searxng_url(self):
        captured = {}

        def respond(request):
            captured["url"] = str(request.url)
            return httpx.Response(200, json={"results": []})

        source = SearXNGSearchSource("http://localhost:8080", transport=httpx.MockTransport(respond))
        results = asyncio.run(source.search("treasury yield", language="en", time_range="day"))
        self.assertIn("language=en", captured["url"])
        self.assertIn("time_range=day", captured["url"])
        self.assertEqual(results, [])

    def test_unsupported_language_and_time_range_are_rejected(self):
        source = SearXNGSearchSource("http://localhost:8080")
        with self.assertRaises(SearchError):
            asyncio.run(source.search("juros", language="es"))
        with self.assertRaises(SearchError):
            asyncio.run(source.search("juros", time_range="month"))

    def test_educational_pages_rank_below_quote_pages(self):
        payload = {
            "results": [
                {"title": "O que é PTAX", "url": "https://infomoney.com.br/aprenda/o-que-e-ptax", "content": "Guia"},
                {"title": "Dólar hoje", "url": "https://infomoney.com.br/mercado/dolar-hoje", "content": "Cotação"},
                {"title": "Comunicado do Copom", "url": "https://www.bcb.gov.br/noticia", "content": "Fato"},
            ],
        }

        def respond(request):
            return httpx.Response(200, json=payload)

        source = SearXNGSearchSource("http://localhost:8080", transport=httpx.MockTransport(respond))
        results = asyncio.run(source.search("ptax"))
        self.assertEqual([result.title for result in results],
                         ["Comunicado do Copom", "Dólar hoje", "O que é PTAX"])


class PageFetcherTests(unittest.TestCase):
    def fetch(self, url, response):
        fetcher = PageFetcher(ALLOWED, transport=httpx.MockTransport(lambda _request: response))
        return asyncio.run(fetcher.fetch(url))

    def test_allowed_page_is_opened_and_reduced_to_text(self):
        body = "Selic mantida em 13,75%. " + ("Comunicado do Copom. " * 30)
        page = self.fetch("https://www.bcb.gov.br/noticia", httpx.Response(
            200, html="<html><head><style>x{}</style><script>y()</script></head>"
                      f"<body><p>{body}</p><p>Copom</p></body></html>"))
        self.assertEqual(page.status, "ok")
        self.assertIn("Selic mantida", page.text)
        self.assertIn("Copom", page.text)
        self.assertNotIn("y()", page.text)

    def test_page_without_readable_text_is_reported_as_unreadable(self):
        page = self.fetch("https://www.bcb.gov.br/noticia", httpx.Response(
            200, html="<html><body><div>Banco Central do Brasil</div></body></html>"))
        self.assertEqual(page.status, "unreadable")
        self.assertEqual(page.text, "")
        self.assertIn("legível", page.detail)

    def test_pages_outside_the_allowed_list_are_refused(self):
        for url in ("http://www.bcb.gov.br/a", "https://blog.example/a",
                    "https://user:pass@www.bcb.gov.br/a"):
            with self.subTest(url=url):
                page = self.fetch(url, httpx.Response(200, html="<p>x</p>"))
                self.assertEqual(page.status, "blocked")
                self.assertEqual(page.text, "")

    def test_redirect_outside_the_allowed_list_is_refused(self):
        def respond(request):
            if "bcb.gov.br" in str(request.url):
                return httpx.Response(302, headers={"Location": "https://blog.example/a"})
            return httpx.Response(200, html="<p>x</p>")

        fetcher = PageFetcher(ALLOWED, transport=httpx.MockTransport(respond))
        page = asyncio.run(fetcher.fetch("https://www.bcb.gov.br/a"))
        self.assertEqual(page.status, "blocked")
        self.assertIn("redirecionamento", page.detail)

    def test_http_failures_are_reported_without_content(self):
        page = self.fetch("https://www.bcb.gov.br/a", httpx.Response(500))
        self.assertEqual(page.status, "error")
        self.assertIn("HTTP 500", page.detail)


class TextExtractionTests(unittest.TestCase):
    def test_markup_becomes_readable_text(self):
        text = extract_text("<div><p>Olá&nbsp;mundo</p><!-- oculto --><b>bold</b></div>")
        self.assertIn("Olá mundo", text)
        self.assertNotIn("oculto", text)
        self.assertIn("bold", text)


class HostMatchingTests(unittest.TestCase):
    def test_subdomains_of_the_allowed_domains_match(self):
        self.assertTrue(host_matches("www.bcb.gov.br", ("bcb.gov.br",)))
        self.assertFalse(host_matches("bcb.gov.br.example.com", ("bcb.gov.br",)))
        self.assertFalse(host_matches("", ("bcb.gov.br",)))


class ResearchBudgetTests(unittest.TestCase):
    def test_limits_are_enforced_and_evidence_is_reported(self):
        budget = ResearchBudget(max_searches=2, max_fetches=1)
        self.assertTrue(budget.allow_search())
        budget.searches += 1
        budget.searched += 1
        budget.searches += 1
        self.assertFalse(budget.allow_search())
        self.assertTrue(budget.allow_fetch())
        budget.fetches += 1
        budget.readable_fetches += 1
        self.assertFalse(budget.allow_fetch())
        budget.turns = 1
        evidence = budget.evidence()
        self.assertEqual(evidence["searches"], 2)
        self.assertEqual(evidence["fetches"], 1)
        self.assertEqual(evidence["turns"], 1)
        self.assertNotIn("max_turns", evidence)
        self.assertTrue(evidence["executed"])

    def test_unreadable_page_attempt_still_consumes_the_download_attempt_cap(self):
        budget = ResearchBudget(max_fetches=1)
        budget.fetches += 1
        self.assertFalse(budget.allow_fetch())
        budget.readable_fetches += 1
        self.assertFalse(budget.allow_fetch())

    def test_search_without_results_does_not_mark_the_research_as_executed(self):
        budget = ResearchBudget()
        budget.searches += 1
        self.assertFalse(budget.evidence()["executed"])
        budget.searched += 1
        self.assertTrue(budget.evidence()["executed"])


if __name__ == "__main__":
    unittest.main()
