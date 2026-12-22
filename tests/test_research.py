import json
import unittest

import httpx

from backend.openai_api import OpenAIApiClient, OpenAIApiError
from backend.research import (
    PageFetcher,
    ResearchBudget,
    SearXNGSearchSource,
    SearchError,
    extract_text,
    host_matches,
)


ALLOWED = ("www.bcb.gov.br", "www.reuters.com")


def report_payload(status="available", bias="supports_upside", confidence="medium"):
    """Return a valid structured macroeconomic report (v8)."""
    available = status == "available"
    return {
        "status": status,
        "summary": "Juros externos sustentam o dólar.",
        "assessment": {
            "bias": bias, "confidence": confidence, "horizon": "intraday", "attention": "medium",
            "rationale": "Corte de juros nos EUA reduz o diferencial.",
            "invalidators": "Copia de payroll divergente.",
        },
        "drivers": [{
            "factor": "fed_policy", "direction": "supports_upside",
            "detail": "Ciclo de juros descendente nos EUA.",
            "channel": "Juros dos EUA pressionam a demanda por dólar.",
            "relevance": "high",
        }] if available else [],
        "events": [],
        "sources": [{
            "title": "Comunicado do Federal Reserve", "url": "https://www.federalreserve.gov/fato",
            "published_at": None, "confirmation": "official_confirmation", "relevance": "high",
            "direction": "supports_upside", "impact": "high",
            "channel": "Juros dos EUA sustentam o dólar global.",
        }] if available else [],
    }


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
        import asyncio
        results = asyncio.run(source.search("juros Fed"))
        self.assertEqual([result.url for result in results],
                         ["https://www.federalreserve.gov/a", "https://www.reuters.com/b"])
        self.assertEqual(results[0].engines, ("google", "bing"))
        self.assertEqual(results[0].published_at, "2026-12-18T10:00:00Z")
        self.assertEqual(results[0].as_tool_payload()["title"], "Fed decide")

    def test_provider_failures_are_reported_as_search_errors(self):
        import asyncio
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
        import asyncio
        source = SearXNGSearchSource("http://localhost:8080")
        with self.assertRaises(SearchError):
            asyncio.run(source.search("   "))

    def test_language_and_time_range_reach_the_searxng_url(self):
        import asyncio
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
        import asyncio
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
        import asyncio
        results = asyncio.run(source.search("ptax"))
        self.assertEqual([result.title for result in results],
                         ["Comunicado do Copom", "Dólar hoje", "O que é PTAX"])


class PageFetcherTests(unittest.TestCase):
    def fetch(self, url, response):
        import asyncio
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
        # A page rendered by JavaScript answers with a shell: it must not look
        # like a confirmation of the fact.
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
        import asyncio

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
        budget = ResearchBudget(max_searches=2, max_fetches=1, max_turns=3)
        self.assertTrue(budget.allow_search())
        budget.searches += 1
        budget.searched += 1
        budget.searches += 1
        self.assertFalse(budget.allow_search())
        self.assertTrue(budget.allow_fetch())
        budget.fetches += 1
        budget.readable_fetches += 1
        self.assertFalse(budget.allow_fetch())
        self.assertTrue(budget.allow_turn())
        budget.turns += 1
        evidence = budget.evidence()
        self.assertEqual(evidence["searches"], 2)
        self.assertEqual(evidence["fetches"], 1)
        self.assertTrue(evidence["executed"])

    def test_unreadable_page_does_not_consume_the_download_budget(self):
        budget = ResearchBudget(max_fetches=1)
        budget.fetches += 1
        self.assertTrue(budget.allow_fetch())
        budget.readable_fetches += 1
        self.assertFalse(budget.allow_fetch())

    def test_search_without_results_does_not_mark_the_research_as_executed(self):
        budget = ResearchBudget()
        budget.searches += 1
        self.assertFalse(budget.evidence()["executed"])
        budget.searched += 1
        self.assertTrue(budget.evidence()["executed"])


class ResearchLoopTests(unittest.TestCase):
    """The model asks for tools and the backend answers them."""

    def client(self, responses):
        state = {"calls": 0}

        def respond(request):
            body = json.loads(request.content)
            state["calls"] += 1
            state["bodies"].append(body)
            return responses[min(state["calls"] - 1, len(responses) - 1)]

        state["bodies"] = []
        return OpenAIApiClient(
            lambda: "secret-test-key", news_model="test/news",
            base_url="https://llm.example.com/v1",
            transport=httpx.MockTransport(respond),
        ), state

    def execute_loop(self, responses, *, source=None, fetcher=None):
        import asyncio
        client, state = self.client(responses)
        source = source or FakeSource()
        body = "Selic mantida em 13,75%. " + ("Comunicado do Copom. " * 30)
        fetcher = fetcher or PageFetcher(ALLOWED, transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, html=f"<p>{body}</p>")))
        budget = ResearchBudget(max_searches=3, max_fetches=2, max_turns=4)
        result = asyncio.run(client.research_macro(
            {"instrument": {"logical_symbol": "WDO"}}, source=source, fetcher=fetcher, budget=budget))
        return result, state, budget

    def test_tool_call_is_executed_and_the_report_is_returned(self):
        tool_call = {
            "choices": [{"message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call_1", "type": "function", "function": {
                    "name": "web_search", "arguments": json.dumps({"query": "juros Fed"})}}],
            }}],
        }
        final = {"choices": [{"message": {"role": "assistant", "content": json.dumps(report_payload())}}]}
        result, state, budget = self.execute_loop([httpx.Response(200, json=tool_call), httpx.Response(200, json=final)])
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["assessment"]["bias"], "supports_upside")
        self.assertEqual(result["research"]["searches"], 1)
        self.assertTrue(result["research"]["executed"])
        # One collection turn with tools, one collection turn that closes the
        # collection and one consolidation turn.
        self.assertEqual(result["research"]["turns"], 3)
        # The tool result was sent back to the model.
        second = state["bodies"][1]
        tool_messages = [message for message in second["messages"] if message.get("role") == "tool"]
        self.assertEqual(len(tool_messages), 1)
        payload = json.loads(tool_messages[0]["content"])
        self.assertEqual(payload["query"], "juros Fed")
        self.assertEqual(payload["results"][0]["url"], "https://www.bcb.gov.br/noticia")
        self.assertEqual(budget.searches, 1)
        # The consolidation turn carries no tools and asks for the report.
        consolidation = state["bodies"][2]
        self.assertNotIn("tools", consolidation)
        self.assertIn("FASE DE CONSOLIDAÇÃO", consolidation["messages"][-1]["content"])
        self.assertEqual(consolidation["response_format"]["json_schema"]["name"], "macroeconomic_report")

    def test_language_and_time_range_reach_the_search_source(self):
        tool_call = {
            "choices": [{"message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call_1", "type": "function", "function": {
                    "name": "web_search", "arguments": json.dumps(
                        {"query": "treasury yield", "language": "en", "time_range": "day"})}}],
            }}],
        }
        final = {"choices": [{"message": {"role": "assistant", "content": json.dumps(report_payload())}}]}

        class RecordingSource(FakeSource):
            def __init__(self):
                self.calls = []

            async def search(self, query, *, limit=None, language=None, time_range=None):
                self.calls.append({"query": query, "language": language, "time_range": time_range})
                return await super().search(query, limit=limit)

        source = RecordingSource()
        result, _, budget = self.execute_loop(
            [httpx.Response(200, json=tool_call), httpx.Response(200, json=final)], source=source)
        self.assertEqual(source.calls, [{"query": "treasury yield", "language": "en", "time_range": "day"}])
        call = result["research"]["calls"][0]
        self.assertEqual(call["language"], "en")
        self.assertEqual(call["time_range"], "day")

    def test_invalid_language_and_time_range_are_rejected_fail_closed(self):
        for arguments, diagnostic in (
            ({"query": "juros", "language": "es"}, "language"),
            ({"query": "juros", "time_range": "month"}, "time_range"),
        ):
            with self.subTest(arguments=arguments):
                tool_call = {
                    "choices": [{"message": {
                        "role": "assistant", "content": None,
                        "tool_calls": [{"id": "call_1", "type": "function", "function": {
                            "name": "web_search", "arguments": json.dumps(arguments)}}],
                    }}],
                }
                final = {"choices": [{"message": {"role": "assistant", "content": json.dumps(report_payload())}}]}
                result, state, _ = self.execute_loop(
                    [httpx.Response(200, json=tool_call), httpx.Response(200, json=final)])
                self.assertEqual(result["status"], "available")
                # The rejected call never consumed the search budget and told
                # the model why the search did not run.
                self.assertEqual(result["research"]["searches"], 0)
                self.assertFalse(result["research"]["executed"])
                tool_messages = [message for message in state["bodies"][1]["messages"] if message.get("role") == "tool"]
                self.assertIn(diagnostic, tool_messages[0]["content"])

    def test_fetch_tool_opens_the_page_and_counts_it(self):
        tool_call = {
            "choices": [{"message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call_1", "type": "function", "function": {
                    "name": "web_fetch", "arguments": json.dumps({"url": "https://www.bcb.gov.br/noticia"})}}],
            }}],
        }
        final = {"choices": [{"message": {"role": "assistant", "content": json.dumps(report_payload())}}]}
        result, state, budget = self.execute_loop([httpx.Response(200, json=tool_call), httpx.Response(200, json=final)])
        self.assertEqual(result["research"]["fetches"], 1)
        self.assertEqual(result["research"]["readable_fetches"], 1)
        tool_messages = [message for message in state["bodies"][1]["messages"] if message.get("role") == "tool"]
        payload = json.loads(tool_messages[0]["content"])
        self.assertEqual(payload["status"], "ok")
        self.assertIn("Selic", payload["text"])
        # The call is auditable: the page opened and how much text it carried.
        calls = result["research"]["calls"]
        self.assertEqual(calls[0]["tool"], "web_fetch")
        self.assertEqual(calls[0]["status"], "ok")
        self.assertGreater(calls[0]["text_length"], 400)

    def test_budget_exhausted_during_collection_fails_as_unavailable(self):
        tool_call = {
            "choices": [{"message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call_1", "type": "function", "function": {
                    "name": "web_search", "arguments": json.dumps({"query": "juros Fed"})}}],
            }}],
        }
        import asyncio
        client, _ = self.client([httpx.Response(200, json=tool_call)])
        budget = ResearchBudget(max_searches=3, max_fetches=2, max_turns=1)
        with self.assertRaises(OpenAIApiError) as caught:
            asyncio.run(client.research_macro(
                {"instrument": {"logical_symbol": "WDO"}}, source=FakeSource(),
                fetcher=PageFetcher(ALLOWED), budget=budget))
        self.assertEqual(caught.exception.code, "research_unavailable")

    def test_budget_without_a_final_answer_fails_as_unavailable(self):
        broken = {"choices": [{"message": {"role": "assistant", "content": json.dumps({"status": "available"})}}]}
        import asyncio
        client, state = self.client([httpx.Response(200, json=broken)])
        budget = ResearchBudget(max_searches=1, max_fetches=1, max_turns=4)
        with self.assertRaises(OpenAIApiError) as caught:
            asyncio.run(client.research_macro(
                {"instrument": {"logical_symbol": "WDO"}}, source=FakeSource(),
                fetcher=PageFetcher(ALLOWED), budget=budget))
        self.assertEqual(caught.exception.code, "invalid_model_output")
        # Collection turn, consolidation turn and the consolidation format retry.
        self.assertEqual(state["calls"], 3)

    def test_model_without_tool_calls_is_reported_as_no_research(self):
        final = {"choices": [{"message": {"role": "assistant", "content": json.dumps(report_payload())}}]}
        result, _, _ = self.execute_loop([httpx.Response(200, json=final)])
        self.assertEqual(result["research"]["searches"], 0)
        self.assertFalse(result["research"]["executed"])


class FakeSource:
    """Search source returning a single deterministic result."""

    async def search(self, query, *, limit=8, language=None, time_range=None):
        from backend.research import SearchResult
        return [SearchResult(
            title="Comunicado do Banco Central",
            url="https://www.bcb.gov.br/noticia",
            snippet="Selic mantida",
            published_at="2026-12-18T10:00:00Z",
            engines=("google",),
        )]


if __name__ == "__main__":
    unittest.main()
