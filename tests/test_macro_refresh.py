import asyncio
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, patch

from backend.__main__ import main
from backend.database import Base, make_engine
from backend.macro_repository import MacroRepository
from backend.openai_api import OpenAIApiError
from sqlalchemy.orm import sessionmaker
import httpx


def macro_report(status="no_relevant_news"):
    """Return a valid structured macroeconomic report (v8)."""
    return {
        "status": status, "summary": "No relevant facts.",
        "assessment": {
            "bias": "unclear", "confidence": "low", "horizon": "intraday", "attention": "low",
            "rationale": "Sem fato macro material confirmado.",
            "invalidators": "Copia de juros divergente.",
        },
        "drivers": [], "events": [], "sources": [], "model_id": "test/news",
    }


class FakeProvider:
    def __init__(self, _key_provider):
        self.calls = 0
        self.researched = True
        self.contexts = []

    async def analyze_news(self, context):
        self.calls += 1
        instrument = context.get("instrument", {}).get("logical_symbol")
        if instrument == "WDO":
            return macro_report()
        return {"status": "no_relevant_news", "summary": "No relevant facts.", "items": [], "model_id": "test/news"}

    async def research_macro(self, context, *, source, fetcher, budget, x_reader=None):
        self.calls += 1
        self.contexts.append(context)
        if self.researched:
            budget.searches += 1
            budget.searched += 1
            budget.fetches += 1
            budget.readable_fetches += 1
        budget.turns += 1
        return {**macro_report(), "research": budget.evidence(), "model_id": "test/news"}


class MacroRefreshTests(unittest.TestCase):
    def setUp(self):
        news_flag = patch.dict("os.environ", {"AGENT_NEWS_ANALYSIS_ENABLED": "true"})
        news_flag.start()
        self.addCleanup(news_flag.stop)
        # The external readings never run in the suite: they are network calls.
        calendar = patch("backend.macro_refresh._calendar_context", new=AsyncMock(return_value=[]))
        calendar.start()
        self.addCleanup(calendar.stop)
        correlations = patch("backend.macro_refresh._correlation_context", new=AsyncMock(return_value=[]))
        correlations.start()
        self.addCleanup(correlations.stop)
        self.tempdir = tempfile.TemporaryDirectory()
        self.engine = make_engine(f"sqlite:///{self.tempdir.name}/macro.db")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)

    def tearDown(self):
        self.engine.dispose()
        self.tempdir.cleanup()

    def test_cli_refresh_persists_and_returns_safe_output_without_uvicorn(self):
        output = io.StringIO()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", FakeProvider), patch("backend.macro_refresh.RSSNewsAdapter") as rss, patch("backend.__main__.uvicorn.run", side_effect=AssertionError("server must not start")), redirect_stdout(output):
            rss.return_value.collect.return_value = []
            code = main(["refresh-macro", "--instrument", "WDO"])
        self.assertEqual(code, 0)
        self.assertIn("state=no_relevant_news", output.getvalue())
        self.assertIn("valid_until=", output.getvalue())
        self.assertNotIn("secret", output.getvalue())
        self.assertIn("prompt_version=macroeconomic-news-v10", output.getvalue())
        self.assertIn("searches=1", output.getvalue())
        cached = MacroRepository(self.factory).latest_usable("WDO")
        self.assertEqual(cached["prompt_version"], "macroeconomic-news-v10")
        self.assertIsNotNone(cached["report"])
        self.assertEqual(cached["report"]["assessment"]["bias"], "unclear")

    def test_invalid_output_retries_once_then_records_failure(self):
        class InvalidProvider(FakeProvider):
            async def analyze_news(self, context):
                self.calls += 1
                raise OpenAIApiError("invalid_model_output", "missing fields: summary", retryable=False)

        provider = InvalidProvider(None)
        output = io.StringIO()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), patch("backend.macro_refresh.RSSNewsAdapter") as rss, redirect_stdout(output):
            rss.return_value.collect.return_value = []
            code = main(["refresh-macro", "--instrument", "WIN"])
        self.assertEqual(code, 1)
        self.assertEqual(provider.calls, 2)
        self.assertIn("invalid_model_output", output.getvalue())
        self.assertIsNone(MacroRepository(self.factory).latest_usable("WIN"))

    def test_invalid_output_recovers_on_single_retry(self):
        class RecoveringProvider(FakeProvider):
            contexts = []

            async def analyze_news(self, context):
                self.calls += 1
                self.contexts.append(context)
                if self.calls == 1:
                    raise OpenAIApiError("invalid_model_output", "A macroeconomic news item has an unsupported confirmation level.", retryable=False)
                return {"status": "no_relevant_news", "summary": "No relevant facts.", "items": [], "model_id": "test/news"}

        provider = RecoveringProvider(None)
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), patch("backend.macro_refresh.RSSNewsAdapter") as rss:
            rss.return_value.collect.return_value = []
            success, message = asyncio.run(__import__("backend.macro_refresh", fromlist=["refresh_macro"]).refresh_macro("WIN"))
        self.assertTrue(success)
        self.assertEqual(provider.calls, 2)
        self.assertNotIn("format_feedback", provider.contexts[0])
        self.assertEqual(provider.contexts[1]["format_feedback"], "A macroeconomic news item has an unsupported confirmation level.")
        self.assertEqual(MacroRepository(self.factory).latest_usable("WIN")["status"], "no_relevant_news")

    def test_web_unavailable_is_failure_not_no_relevant_news(self):
        class UnavailableProvider(FakeProvider):
            async def analyze_news(self, context):
                return {"status": "unavailable", "summary": "Research failed.", "items": [],
                        "model_id": "test/news", "tool_use": {"web_search_requests": 1}}

        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", UnavailableProvider), patch("backend.macro_refresh.RSSNewsAdapter") as rss:
            rss.return_value.collect.return_value = []
            success, message = asyncio.run(__import__("backend.macro_refresh", fromlist=["refresh_macro"]).refresh_macro("WIN"))
        self.assertFalse(success)
        self.assertIn("research_unavailable", message)
        self.assertIn("web_search_requests=1", message)
        self.assertIsNone(MacroRepository(self.factory).latest_usable("WIN"))

    def test_zero_search_unavailable_retries_from_rss_evidence(self):
        class ZeroSearchProvider(FakeProvider):
            contexts = []

            async def analyze_news(self, context):
                self.calls += 1
                self.contexts.append(context)
                if self.calls == 1:
                    return {"status": "unavailable", "summary": "Search did not run.", "items": [],
                            "model_id": "test/news", "tool_use": {"web_search_requests": 0}}
                return {"status": "no_relevant_news", "summary": "No relevant facts.", "items": [], "model_id": "test/news"}

        provider = ZeroSearchProvider(None)
        ZeroSearchProvider.contexts = []
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), patch("backend.macro_refresh.RSSNewsAdapter") as rss:
            rss.return_value.collect.return_value = []
            success, message = asyncio.run(__import__("backend.macro_refresh", fromlist=["refresh_macro"]).refresh_macro("WIN"))
        self.assertTrue(success)
        self.assertEqual(provider.calls, 2)
        self.assertNotIn("research_feedback", provider.contexts[0])
        self.assertIn("research_feedback", provider.contexts[1])
        self.assertEqual(MacroRepository(self.factory).latest_usable("WIN")["status"], "no_relevant_news")

    def test_recorded_provider_response_persists_versions_and_rss_without_secret(self):
        from backend.macro_refresh import refresh_macro
        from backend.config import DEFAULT_OPENAI_API_BASE_URL
        from backend.openai_api import OpenAIApiClient
        from backend.news import NewsSourceResult
        def recorded(request):
            body = json.loads(request.content)
            self.assertIn("PREÇO DO WIN", body["messages"][0]["content"])
            self.assertEqual(len(body["tools"]), 2)
            return httpx.Response(200, json={"model": "recorded/model", "choices": [{"message": {"content": json.dumps({
                "status": "available", "summary": "Fato relevante para o índice.", "items": [{
                    "title": "Comunicado", "url": "https://www.bcb.gov.br/comunicado",
                    "published_at": None, "confirmation": "official_confirmation", "relevance": "high",
                    "instrument_effect": "unclear", "fact_summary": "Comunicado publicado.",
                    "transmission_channel": "Pode afetar expectativas de juros.",
                }],
            })}}]})
        transport = httpx.MockTransport(recorded)
        feed = NewsSourceResult("unavailable", "feed.example", "2026-11-26T15:00:00Z", "2026-11-26T15:15:00Z", (), "Feed indisponível.")
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", side_effect=lambda _key: OpenAIApiClient(lambda: "secret-test-key", news_model="test/news", base_url=DEFAULT_OPENAI_API_BASE_URL, transport=transport)), patch("backend.macro_refresh.RSSNewsAdapter") as rss:
            rss.return_value.collect.return_value = [feed]
            success, message = asyncio.run(refresh_macro("WIN"))
        self.assertTrue(success)
        cached = MacroRepository(self.factory).latest_usable("WIN")
        self.assertEqual(cached["model_id"], "recorded/model")
        self.assertEqual(cached["prompt_version"], "macroeconomic-news-v7")
        self.assertEqual(cached["rss_evidence"][0]["status"], "unavailable")
        self.assertEqual(cached["items"][0]["instrument"], "WIN")
        self.assertNotIn("secret-test-key", json.dumps(cached) + message)

    def test_run_without_executed_research_fails_and_saves_no_usable_report(self):
        provider = FakeProvider(None)
        provider.researched = False
        output = io.StringIO()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), patch("backend.macro_refresh.RSSNewsAdapter") as rss, redirect_stdout(output):
            code = main(["refresh-macro", "--instrument", "WDO"])
        self.assertEqual(code, 1)
        self.assertIn("research_unavailable", output.getvalue())
        self.assertIsNone(MacroRepository(self.factory).latest_report("WDO"))
        self.assertIsNone(MacroRepository(self.factory).latest_usable("WDO"))

    def test_command_requires_the_macro_context_flag(self):
        output = io.StringIO()
        with patch.dict("os.environ", {}, clear=True), patch("backend.macro_refresh.get_session_factory", return_value=self.factory), patch("backend.macro_refresh.OpenAIApiClient", FakeProvider), redirect_stdout(output):
            code = main(["refresh-macro", "--instrument", "WDO"])
        self.assertEqual(code, 1)
        self.assertIn("macro_context_disabled", output.getvalue())
        self.assertIn("AGENT_NEWS_ANALYSIS_ENABLED", output.getvalue())
        self.assertIsNone(MacroRepository(self.factory).latest_usable("WDO"))

    def test_unconfigured_feed_does_not_reach_the_context(self):
        from backend.news import NewsSourceResult
        provider = FakeProvider(None)
        provider.contexts = []
        feed = NewsSourceResult("not_configured", "configuration", "2026-11-26T15:00:00Z",
                                "2026-11-26T15:15:00Z", (), "Nenhuma fonte de notícias configurada.")
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.RSSNewsAdapter") as rss:
            rss.return_value.collect.return_value = [feed]
            success, _ = asyncio.run(__import__("backend.macro_refresh", fromlist=["refresh_macro"]).refresh_macro("WDO"))
        self.assertTrue(success)
        self.assertNotIn("existing_news_evidence", provider.contexts[0])

    def test_configured_feed_reaches_the_context(self):
        from backend.news import NewsSourceResult
        provider = FakeProvider(None)
        provider.contexts = []
        feed = NewsSourceResult("available", "feed.example", "2026-11-26T15:00:00Z",
                                "2026-11-26T15:15:00Z", (), "Feed com notícias.")
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.RSSNewsAdapter") as rss:
            rss.return_value.collect.return_value = [feed]
            success, _ = asyncio.run(__import__("backend.macro_refresh", fromlist=["refresh_macro"]).refresh_macro("WDO"))
        self.assertTrue(success)
        self.assertIn("existing_news_evidence", provider.contexts[0])

    def test_run_without_a_readable_page_retries_and_keeps_one_record_per_attempt(self):
        class BlockedProvider(FakeProvider):
            async def research_macro(self, context, *, source, fetcher, budget, x_reader=None):
                self.calls += 1
                self.contexts.append(context)
                budget.searches += 1
                budget.searched += 1
                budget.fetches += 1
                budget.record_fetch("https://blog.example/a", status="blocked", text_length=0,
                                    detail="fora da lista")
                budget.turns += 1
                return {**macro_report(), "research": budget.evidence(), "model_id": "test/news"}

        provider = BlockedProvider(None)
        provider.contexts = []
        output = io.StringIO()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.RSSNewsAdapter") as rss, redirect_stdout(output):
            rss.return_value.collect.return_value = []
            code = main(["refresh-macro", "--instrument", "WDO"])
        self.assertEqual(code, 0)
        self.assertEqual(provider.calls, 2)
        self.assertNotIn("research_feedback", provider.contexts[0])
        self.assertIn("research_feedback", provider.contexts[1])
        self.assertIn("attempts=2", output.getvalue())
        # One record per attempt, and the last one is the report in use.
        from backend.models import MacroExecution
        from sqlalchemy import select
        with self.factory() as session:
            records = session.scalars(select(MacroExecution).order_by(MacroExecution.id)).all()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[-1].state, "no_relevant_news")

    def test_default_command_starts_server(self):
        with patch("backend.__main__.uvicorn.run") as run:
            self.assertEqual(main([]), 0)
            run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
