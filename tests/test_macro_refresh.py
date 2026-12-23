import asyncio
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.__main__ import main
from backend.database import Base, make_engine
from backend.macro_repository import MacroRepository
from backend.macro_refresh import refresh_macro
from backend.macro_research import MacroCollection
from backend.models import MacroExecution
from backend.openai_api import OpenAIApiClient, OpenAIApiError


def macro_report(status="no_relevant_news"):
    """Return a valid structured macroeconomic report (schema v9)."""
    return {
        "status": status, "summary": "Sem fatos macro materiais confirmados.",
        "assessment": {
            "bias": "unclear", "confidence": "low", "horizon": "intraday", "attention": "low",
            "rationale": "Sem fato macro material confirmado.",
            "invalidators": "Cópia de juros divergente.",
        },
        "drivers": [], "events": [], "sources": [], "model_id": "test/macro",
    }


def fake_collect(instrument, *, calendar=None, budget=None, source=None, fetcher=None):
    budget.searches += 1
    budget.searched += 1
    budget.fetches += 1
    budget.readable_fetches += 1
    budget.record_search("BCB dólar hoje", results=3, language="pt-BR", time_range="day")
    budget.record_fetch("https://www.bcb.gov.br/a", status="ok", text_length=1200)
    return MacroCollection(
        search_results=[{"query": "BCB dólar hoje", "language": "pt-BR", "time_range": "day",
                         "status": "ok", "results_count": 3, "results": []}],
        pages=[{"url": "https://www.bcb.gov.br/a", "status": "ok", "text": "Fato confirmado.", "detail": ""}],
        readable_urls={"https://www.bcb.gov.br/a"},
    )


class FakeProvider:
    def __init__(self, _key_provider=None, behaviour=None):
        self.behaviour = behaviour
        self.calls = 0
        self.contexts = []

    async def analyze_macro(self, context, *, allowed_source_urls=None):
        self.calls += 1
        self.contexts.append((context, allowed_source_urls))
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        if callable(self.behaviour):
            return self.behaviour(self.calls, context)
        return macro_report(), 1


class MacroRefreshTests(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(os.environ, {"AGENT_MACRO_CONTEXT_ENABLED": "true"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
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
        self.addCleanup(self.tempdir.cleanup)
        self.addCleanup(self.engine.dispose)

    def records(self):
        with self.factory() as session:
            return list(session.scalars(select(MacroExecution).order_by(MacroExecution.id)).all())

    def test_cli_refresh_wdo_persists_and_returns_safe_output_without_uvicorn(self):
        provider = FakeProvider()
        output = io.StringIO()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.collect_macro_research", side_effect=fake_collect), \
             patch("backend.__main__.uvicorn.run", side_effect=AssertionError("server must not start")), \
             redirect_stdout(output):
            code = main(["refresh-macro", "--instrument", "WDO"])
        self.assertEqual(code, 0)
        text = output.getvalue()
        self.assertIn("state=no_relevant_news", text)
        self.assertIn("valid_until=", text)
        self.assertNotIn("secret", text)
        self.assertIn("prompt_version=macroeconomic-analysis-wdo-v1", text)
        self.assertIn("format=report searches=1 fetches=1 llm_calls=1", text)
        self.assertNotIn("attempts=", text)

        cached = MacroRepository(self.factory).latest_report("WDO")
        self.assertIsNotNone(cached)
        self.assertEqual(cached["prompt_version"], "macroeconomic-analysis-wdo-v1")
        self.assertEqual(cached["report"]["assessment"]["bias"], "unclear")
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.records()[0].items, None)

        context, allowed_urls = provider.contexts[0]
        self.assertIn("search_results", context)
        self.assertIn("pages", context)
        self.assertIn("economic_calendar", context)
        self.assertIn("market_correlations", context)
        self.assertNotIn("existing_news_evidence", context)
        self.assertEqual(allowed_urls, {"https://www.bcb.gov.br/a"})

    def test_win_uses_the_same_structured_macro_agent(self):
        provider = FakeProvider(behaviour=lambda _call, _ctx: ({
            **macro_report(),
            "status": "available",
            "assessment": {
                "bias": "supports_upside", "confidence": "medium", "horizon": "session", "attention": "medium",
                "rationale": "Fluxo externo positivo.", "invalidators": "Choque fiscal.",
            },
            "drivers": [{"factor": "external_flows", "direction": "supports_upside",
                         "detail": "Entrada de capital estrangeiro.", "channel": "Fluxo para bolsa.",
                         "relevance": "high"}],
            "sources": [{"title": "Notícia", "url": "https://www.bcb.gov.br/a", "published_at": None,
                         "confirmation": "single_report", "relevance": "high",
                         "direction": "supports_upside", "impact": "medium", "channel": "Fluxo."}],
        }, 2))
        success, message = self._run_refresh("WIN", provider)
        self.assertTrue(success)
        self.assertIn("prompt_version=macroeconomic-analysis-win-v1", message)
        self.assertIn("llm_calls=2", message)
        cached = MacroRepository(self.factory).latest_report("WIN")
        self.assertIsNotNone(cached)
        self.assertEqual(cached["report"]["status"], "available")
        self.assertEqual(cached["research"]["turns"], 2)
        row = self.records()[0]
        self.assertIsNone(row.items)
        self.assertIsNone(row.rss_evidence)

    def _run_refresh(self, instrument, provider):
        async def run():
            return await refresh_macro(instrument)

        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.collect_macro_research", side_effect=fake_collect):
            return asyncio.run(run())

    def test_provider_failure_is_recorded_with_research_evidence(self):
        provider = FakeProvider(behaviour=OpenAIApiError("invalid_model_output", "missing fields: summary", retryable=False))
        success, message = self._run_refresh("WIN", provider)
        self.assertFalse(success)
        self.assertIn("invalid_model_output", message)
        self.assertIsNone(MacroRepository(self.factory).latest_report("WIN"))
        rows = self.records()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].state, "unavailable")
        self.assertEqual(rows[0].error_code, "invalid_model_output")
        self.assertTrue(rows[0].research["executed"])

    def test_collection_research_unavailable_saves_failure_with_evidence(self):
        def failing_collect(instrument, *, calendar=None, budget=None, source=None, fetcher=None):
            budget.searches = 2
            budget.record_search("q1", results=0, error="HTTP 503", language="pt-BR", time_range="day")
            raise OpenAIApiError("research_unavailable", "Nenhuma consulta devolveu resultado.", retryable=True)

        output = io.StringIO()
        provider = FakeProvider()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.collect_macro_research", side_effect=failing_collect), \
             redirect_stdout(output):
            code = main(["refresh-macro", "--instrument", "WDO"])
        self.assertEqual(code, 1)
        self.assertIn("research_unavailable", output.getvalue())
        self.assertEqual(provider.calls, 0)
        self.assertIsNone(MacroRepository(self.factory).latest_report("WDO"))
        rows = self.records()
        self.assertEqual(rows[0].error_code, "research_unavailable")
        self.assertEqual(rows[0].research["searches"], 2)
        self.assertFalse(rows[0].research["executed"])

    def test_command_requires_macro_context_flag_and_ignores_legacy_switch(self):
        with patch.dict(os.environ, {"AGENT_NEWS_ANALYSIS_ENABLED": "true"}, clear=True), \
             patch("backend.macro_refresh.get_session_factory", return_value=self.factory):
            success, message = asyncio.run(refresh_macro("WDO"))
        self.assertFalse(success)
        self.assertIn("macro_context_disabled", message)
        self.assertIn("AGENT_MACRO_CONTEXT_ENABLED", message)
        self.assertEqual(self.records(), [])

    def test_calendar_and_market_correlations_reach_context(self):
        provider = FakeProvider()
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_refresh.collect_macro_research", side_effect=fake_collect), \
             patch("backend.macro_refresh._calendar_context", new=AsyncMock(return_value=[{"name": "PCE", "impact_level": "high"}])), \
             patch("backend.macro_refresh._correlation_context", new=AsyncMock(return_value=[{"symbol": "DX-Y.NYB", "price": 106.1}])):
            success, _ = asyncio.run(refresh_macro("WDO"))
        self.assertTrue(success)
        context, _ = provider.contexts[0]
        self.assertEqual(context["economic_calendar"], [{"name": "PCE", "impact_level": "high"}])
        self.assertEqual(context["market_correlations"], [{"symbol": "DX-Y.NYB", "price": 106.1}])

    def test_real_client_sends_no_tools_and_persists_only_clean_report(self):
        def recorded(request):
            body = json.loads(request.content)
            self.assertNotIn("tools", body)
            self.assertNotIn("tool_choice", body)
            self.assertEqual(body["model"], "test/macro")
            self.assertIn("macroeconomic-analysis-wdo-v1", body["messages"][0]["content"])
            self.assertEqual(body["response_format"]["json_schema"]["name"], "macroeconomic_report")
            payload = macro_report()
            payload.pop("model_id")
            return httpx.Response(200, json={
                "model": "recorded/model",
                "choices": [{"message": {"content": json.dumps(payload)}}],
            })

        transport = httpx.MockTransport(recorded)
        with patch("backend.macro_refresh.get_session_factory", return_value=self.factory), \
             patch("backend.macro_refresh.OpenAIApiClient", side_effect=lambda _key: OpenAIApiClient(
                 lambda: "secret-test-key", macro_model="test/macro",
                 base_url="https://provider.example/v1", transport=transport,
             )), \
             patch("backend.macro_refresh.collect_macro_research", side_effect=fake_collect):
            success, message = asyncio.run(refresh_macro("WDO"))
        self.assertTrue(success)
        cached = MacroRepository(self.factory).latest_report("WDO")
        self.assertEqual(cached["model_id"], "recorded/model")
        self.assertEqual(cached["prompt_version"], "macroeconomic-analysis-wdo-v1")
        self.assertEqual(set(cached["report"]), {"status", "summary", "assessment", "drivers", "events", "sources"})
        self.assertNotIn("secret-test-key", json.dumps(cached) + message)

    def test_default_command_starts_server(self):
        with patch("backend.__main__.uvicorn.run") as run:
            self.assertEqual(main([]), 0)
            run.assert_called_once()

    def test_generate_test_request_command_is_removed(self):
        with patch("backend.__main__.uvicorn.run") as run:
            with self.assertRaises(SystemExit):
                main(["generate-test-request", "--instrument", "WDO"])
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
