import asyncio
import json
import unittest
import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.main import analyze, app
from backend.macro_repository import MacroRepository
from backend.models import HttpRequestLog, MacroExecution
from backend.repository import AnalysisRepository
from backend.risk import _effective_stop_distance
from backend.openai_api import OpenAIApiError
from scripts.backend_contract import validate_response


def stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def macro_report(status="available"):
    """Return a valid structured macroeconomic report (v8)."""
    available = status == "available"
    return {
        "status": status, "summary": "Juros externos sustentam o dólar.",
        "assessment": {
            "bias": "supports_upside" if available else "unclear",
            "confidence": "medium" if available else "low",
            "horizon": "intraday", "attention": "medium" if available else "low",
            "rationale": "Corte de juros nos EUA reduz o diferencial de juros." if available else "Sem fato macro material.",
            "invalidators": "Copia de juros divergente.",
        },
        "drivers": [{"factor": "fed_policy", "direction": "supports_upside",
                     "detail": "Ciclo de juros descendente nos EUA.",
                     "channel": "Juros dos EUA pressionam a demanda por dólar.",
                     "relevance": "high"}] if available else [],
        "events": [{"name": "Payroll", "time_brl": "2026-11-26T10:00:00-03:00",
                    "state": "upcoming", "impact": "mixed", "expectation_vs_result": ""}] if available else [],
        "sources": [{"title": "Comunicado do Federal Reserve", "url": "https://www.federalreserve.gov/fato",
                     "published_at": None, "confirmation": "official_confirmation",
                     "relevance": "high", "direction": "supports_upside", "impact": "high",
                     "channel": "Juros dos EUA sustentam o dólar global."}] if available else [],
        "model_id": "test/macro",
    }


def market_request(*, instrument="WDO", candles=20, age_seconds=0, window_minutes=7 * 24 * 60):
    request = json.loads((Path(__file__).resolve().parents[1] / "contracts/examples/request-valid.json").read_text())
    end = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(seconds=age_seconds)
    request["sent_at"] = stamp(end)
    request["window"]["to"] = stamp(end)
    request["window"]["from"] = stamp(end - timedelta(minutes=window_minutes))
    request["history_first_available_at"] = stamp(end - timedelta(minutes=window_minutes + 5))
    request["current_quote"]["timestamp"] = stamp(end)
    request["tick_flow"]["to"] = stamp(end)
    request["tick_flow"]["from"] = stamp(end - timedelta(minutes=1))
    request["instrument"]["logical_symbol"] = instrument
    request["instrument"]["broker_symbol"] = f"{instrument}Z26"
    request["candles"] = []
    for index in range(candles):
        close = 100 + index
        request["candles"].append({
            "timestamp": stamp(end - timedelta(minutes=5 * (candles - index))),
            "open": close - 0.5, "high": close + 1, "low": close - 1,
            "close": close, "tick_volume": 1, "real_volume": None,
            "buy_volume": None, "sell_volume": None,
        })
    request["terminal_indicators"]["source"] = "synthetic"
    request["terminal_indicators"]["values"] = [
        {
            "timestamp": candle["timestamp"],
            "ema_9": None,
            "ema_20": None,
            "ema_50": None,
            "rsi_14": None,
            "atr_14": None,
            "daily_vwap": None,
        }
        for candle in request["candles"][-288:]
    ]
    if "forming_candle" in request:
        last_candle = request["candles"][-1] if request["candles"] else {
            "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "tick_volume": 1,
        }
        request["forming_candle"].update({
            "timestamp": stamp(end),
            "open": last_candle["close"],
            "high": last_candle["high"],
            "low": last_candle["low"],
            "close": last_candle["close"],
            "tick_volume": last_candle["tick_volume"],
            "real_volume": None,
        })
    request["unavailable_fields"] = list(dict.fromkeys([
        *request["unavailable_fields"],
        "terminal_indicators.ema_9", "terminal_indicators.ema_20",
        "terminal_indicators.ema_50", "terminal_indicators.rsi_14",
        "terminal_indicators.atr_14", "terminal_indicators.daily_vwap",
    ]))
    return request


class FakeProvider:
    model = "test/decision"
    technical_model = "test/technical"

    def __init__(self, outcome=None):
        self.outcome = outcome or {
            "action": "BUY", "confidence": "medium",
            "scenario": "Candidate.", "model_id": "test/decision",
        }
        self.calls = []

    async def analyze_macro(self, _context, **_kwargs):
        raise AssertionError("HTTP endpoint must not run macro synthesis")

    async def interpret_technical(self, context):
        self.calls.append(("technical", context))
        return {
            "trend": "bullish", "momentum": "positive",
            "saturation": "none", "structure": "pullback",
            "support": 99.0, "resistance": 125.0,
            "entry_timing": "favorable", "summary": "Current indicators.",
            "rationale": "Tendência de alta em pullback sem saturação.",
            "model_id": "test/technical",
        }

    async def decide(self, context):
        self.calls.append(("decision", context))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class HealthNewsConfigurationTests(unittest.TestCase):
    def test_legacy_and_unknown_versions_are_rejected(self):
        async def post_version(version):
            request = market_request()
            request["schema_version"] = version
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json=request)

        for version in ("1.4", "1.3", "1.2", "1.1", "1.0", "2.0"):
            with self.subTest(version=version):
                response = asyncio.run(post_version(version))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "unsupported_schema_version")
                self.assertEqual(response.json()["schema_version"], "1.5")

    def test_health_exposes_only_current_agent_flags_and_ignores_legacy_news_switch(self):
        async def get_health():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.get("/health")

        for value in (None, "true", "false"):
            with self.subTest(value=value), patch.dict("os.environ", {}, clear=True):
                if value is not None:
                    with patch.dict("os.environ", {"AGENT_NEWS_ANALYSIS_ENABLED": value}):
                        response = asyncio.run(get_health())
                else:
                    response = asyncio.run(get_health())
                self.assertEqual(response.status_code, 200)
                agents = response.json()["agents"]
                self.assertEqual(set(agents), {"decision", "technical_interpretation", "macro_context"})
                self.assertIs(agents["macro_context"], False)

    def test_health_reports_the_macro_context_switch(self):
        async def get_health():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.get("/health")

        for value, expected in ((None, False), ("true", True), ("false", False)):
            with self.subTest(value=value), patch.dict("os.environ", {}, clear=True):
                if value is None:
                    response = asyncio.run(get_health())
                else:
                    with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": value}):
                        response = asyncio.run(get_health())
                self.assertEqual(response.status_code, 200)
                self.assertIs(response.json()["agents"]["macro_context"], expected)


class AnalysisApiTests(unittest.TestCase):
    def setUp(self):
        # The macro switch is pinned so the operator's local .env cannot leak
        # into the route behaviour under test.
        self.snapshot_age_patch = patch.dict("os.environ", {"MARKET_SNAPSHOT_MAX_AGE_SECONDS": "30",
                                                            "AGENT_MACRO_CONTEXT_ENABLED": "false"})
        self.snapshot_age_patch.start()
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        self.repository = MacroRepository(self.factory)
        self.factory_patch = patch("backend.main.get_session_factory", return_value=self.factory)
        self.factory_patch.start()

    def tearDown(self):
        self.factory_patch.stop()
        self.snapshot_age_patch.stop()
        self.engine.dispose()

    def seed(self, instrument="WDO", status="available", completed=None):
        return self.seed_report(instrument, status=status, completed=completed)

    def seed_legacy_row(self, instrument="WDO"):
        completed = datetime.now(timezone.utc)
        with self.factory() as session:
            record = MacroExecution(
                logical_symbol=instrument, state="no_relevant_news", summary="Legado.",
                items=[], report=None, research={"executed": True}, rss_evidence=None,
                as_of=completed, completed_at=completed,
                model_id="test/legacy", prompt_version="macroeconomic-news-v6",
            )
            session.add(record)
            session.commit()

    def seed_report(self, instrument="WDO", status="available", completed=None, prompt_version=None):
        completed = completed or datetime.now(timezone.utc)
        prompt_version = prompt_version or f"macroeconomic-analysis-{instrument.lower()}-v1"
        return self.repository.save_success(
            instrument, macro_report(status),
            as_of=completed, completed_at=completed, prompt_version=prompt_version,
            research={"searches": 2, "fetches": 1, "turns": 1, "executed": True},
        )

    def run_async(self, request, provider=None):
        provider = provider or FakeProvider()
        with patch("backend.main.OpenAIApiClient", return_value=provider), patch("backend.macro_research.collect_macro_research", side_effect=AssertionError("Macro collection must not run during POST")):
            response = asyncio.run(analyze(request))
        return response, json.loads(response.body), provider

    def test_macro_flag_without_stored_report_keeps_the_route_free_of_macro_evidence(self):
        request = market_request()
        provider = FakeProvider()

        async def send():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json=request)

        with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true",
                                       "AGENT_DECISION_ENABLED": "true",
                                       "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true"}), \
             patch("backend.main.OpenAIApiClient", return_value=provider), \
             patch("backend.macro_research.collect_macro_research", side_effect=AssertionError("Macro collection called")):
            response = asyncio.run(send())

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "actionable")
        self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])
        self.assertEqual(provider.calls[0][1]["snapshot"]["terminal_indicators"],
                         request["terminal_indicators"])
        self.assertEqual(provider.calls[0][1]["terminal_indicators"], request["terminal_indicators"])
        self.assertEqual(provider.calls[0][1]["snapshot"]["forming_candle"], request["forming_candle"])
        self.assertEqual(provider.calls[1][1]["snapshot"]["forming_candle"], request["forming_candle"])
        self.assertEqual(provider.calls[1][1]["snapshot"]["terminal_indicators"],
                         request["terminal_indicators"])
        self.assertEqual(provider.calls[1][1]["active_subagents"], ["technical_interpretation"])
        self.assertEqual([source["type"] for source in body["sources"]], ["technical"])
        self.assertFalse(provider.calls[1][1]["macro_context"]["available"])
        self.assertIsNone(AnalysisRepository(self.factory).get(request["request_id"])["macro_execution_id"])

    def test_disabled_macro_flag_never_reads_the_stored_context(self):
        self.seed_report()
        request = market_request()
        with patch.dict("os.environ", {}, clear=True), \
             patch("backend.macro_repository.MacroRepository.latest_report",
                   side_effect=AssertionError("macro cache read")):
            response, body, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([source["type"] for source in body["sources"]], ["technical"])
        self.assertFalse(provider.calls[1][1]["macro_context"]["available"])
        self.assertIsNone(AnalysisRepository(self.factory).get(request["request_id"])["macro_execution_id"])

    def test_stored_report_is_reused_by_the_decision_agent(self):
        report_id = self.seed_report()
        request = market_request()
        with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}):
            response, body, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([source["type"] for source in body["sources"]], ["technical", "macroeconomic_news"])
        macro = body["sources"][1]
        self.assertEqual(macro["status"], "available")
        self.assertEqual(macro["source"], "macro-cache:WDO")
        self.assertEqual(macro["data"]["report_id"], report_id)
        self.assertEqual(macro["data"]["assessment"]["bias"], "supports_upside")
        self.assertFalse(macro["data"]["stale"])
        # The technical subagent interprets the chart, not the macro report.
        self.assertEqual([source["type"] for source in provider.calls[0][1]["evidence"]], ["technical"])
        decision_context = provider.calls[1][1]
        self.assertTrue(decision_context["macro_context"]["available"])
        self.assertEqual(decision_context["macro_context"]["assessment"]["bias"], "supports_upside")
        self.assertEqual(decision_context["macro_context"]["instrument"], "WDO")
        self.assertIn("macroeconomic_news", [source["type"] for source in decision_context["evidence"]])
        audited = AnalysisRepository(self.factory).get(request["request_id"])
        self.assertEqual(audited["macro_execution_id"], report_id)
        components = {item["component"] for item in audited["versions"]}
        self.assertIn("macro_context", components)
        self.assertEqual(len(audited["evidence"]), 2)

    def test_macro_report_is_reused_for_win_and_decision_receives_stop_and_rr(self):
        self.seed_report("WIN")
        request = market_request(instrument="WIN")
        with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}):
            response, body, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([source["type"] for source in body["sources"]], ["technical", "macroeconomic_news"])
        decision_context = provider.calls[1][1]
        self.assertTrue(decision_context["macro_context"]["available"])
        self.assertEqual(decision_context["macro_context"]["instrument"], "WIN")
        self.assertEqual(decision_context["stop_distance_points"], request["preferences"]["stop_distance_points"])
        self.assertEqual(decision_context["risk_reward"], request["preferences"]["risk_reward"])
        expected_multiple = 2.0 if request["preferences"]["risk_reward"] == "1:2" else 3.0
        expected_tp_distance = round(
            _effective_stop_distance(
                float(request["preferences"]["stop_distance_points"]),
                float(request["symbol_properties"]["tick_size"]),
            ) * expected_multiple,
            12,
        )
        self.assertAlmostEqual(decision_context["take_profit_distance_points"], expected_tp_distance)
        self.assertEqual(
            decision_context["subagent_outputs"]["technical_interpretation"]["entry_timing"],
            "favorable",
        )

    def test_decision_context_tp_distance_uses_effective_tick_stop_and_rr(self):
        request = market_request(instrument="WIN")
        request["preferences"]["stop_distance_points"] = 10.3
        request["preferences"]["risk_reward"] = "1:3"
        response, _, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        decision_context = provider.calls[1][1]
        self.assertAlmostEqual(decision_context["take_profit_distance_points"], 30.0)

    def test_macro_source_block_matches_the_terminal_source_rules(self):
        self.seed_report()
        request = market_request()
        with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}):
            response, body, provider = self.run_async(request)
        macro = body["sources"][1]
        # The MetaTrader client only accepts UTC timestamps with the Z suffix.
        self.assertTrue(macro["observed_at"].endswith("Z"), macro["observed_at"])
        self.assertTrue(macro["valid_until"].endswith("Z"), macro["valid_until"])
        self.assertEqual(macro["type"], "macroeconomic_news")
        self.assertIn(macro["status"], ("available", "no_relevant_news"))
        self.assertTrue(macro["source"])
        self.assertTrue(macro["summary"])
        observed = datetime.fromisoformat(macro["observed_at"].replace("Z", "+00:00"))
        valid_until = datetime.fromisoformat(macro["valid_until"].replace("Z", "+00:00"))
        self.assertLessEqual(observed, datetime.now(timezone.utc))
        self.assertGreater(valid_until, observed)

    def test_expired_report_is_reused_and_marked_as_stale(self):
        report_id = self.seed_report(completed=datetime.now(timezone.utc) - timedelta(minutes=120))
        request = market_request()
        with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}):
            response, body, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        macro = body["sources"][1]
        self.assertTrue(macro["data"]["stale"])
        self.assertGreaterEqual(macro["data"]["age_minutes"], 120)
        self.assertTrue(provider.calls[1][1]["macro_context"]["stale"])
        self.assertEqual(AnalysisRepository(self.factory).get(request["request_id"])["macro_execution_id"], report_id)

    def test_report_of_another_instrument_and_legacy_record_are_not_reused(self):
        self.seed_report("WIN")
        self.seed_legacy_row("WDO")
        request = market_request(instrument="WDO")
        with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}):
            response, body, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([source["type"] for source in body["sources"]], ["technical"])
        self.assertFalse(provider.calls[1][1]["macro_context"]["available"])
        self.assertIsNone(AnalysisRepository(self.factory).get(request["request_id"])["macro_execution_id"])

    def test_stored_cache_is_not_reused_for_multiple_snapshots_when_disabled(self):
        self.seed()
        for index in range(2):
            request = market_request()
            request["request_id"] = f"123e4567-e89b-42d3-a456-4266141740{index:02d}"
            response, body, provider = self.run_async(request)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(body["status"], "actionable")
            self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])
            self.assertEqual([source["type"] for source in body["sources"]], ["technical"])
            audited = AnalysisRepository(self.factory).get(request["request_id"])
            self.assertEqual(audited["request_snapshot"], request)
            self.assertIsNone(audited["macro_execution_id"])
            self.assertEqual(len(audited["evidence"]), len(body["sources"]))
            components = {item["component"] for item in audited["versions"]}
            self.assertTrue({"technical_interpretation_model", "decision_model"} <= components)
            self.assertNotIn("macro_analysis_model", components)
            self.assertNotIn("cached_news_prompt", components)
            self.assertNotIn("secret-test-key", json.dumps(body) + json.dumps(audited))
            validate_response(body, now=datetime.now(timezone.utc), expected_request_id=request["request_id"], expected_instrument=request["instrument"], tick_size=request["symbol_properties"]["tick_size"])

    def test_missing_wrong_instrument_and_invalid_report_are_ignored(self):
        for state in ("missing", "wrong_instrument", "invalid"):
            with self.subTest(state=state):
                request = market_request(instrument="WIN")
                request["request_id"] = f"123e4567-e89b-42d3-a456-4266141741{len(state):02d}"
                if state == "wrong_instrument":
                    self.seed_report("WDO")
                elif state == "invalid":
                    record_id = self.seed_report("WIN")
                    with self.factory() as session:
                        session.get(MacroExecution, record_id).report = {"status": "available"}
                        session.commit()
                with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}):
                    response, body, provider = self.run_async(request)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(body["status"], "actionable")
                self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])
                self.assertEqual([source["type"] for source in body["sources"]], ["technical"])
                self.assertFalse(provider.calls[1][1]["macro_context"]["available"])
                self.assertIsNone(AnalysisRepository(self.factory).get(request["request_id"])["macro_execution_id"])

    def test_json_string_body_is_rejected_with_422_without_models(self):
        request = market_request(candles=288, window_minutes=24 * 60)
        provider = FakeProvider()
        async def send():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json=json.dumps(request))
        with patch("backend.main.OpenAIApiClient", return_value=provider):
            response = asyncio.run(send())
        self.assertEqual(response.status_code, 422)
        body = response.json()
        self.assertEqual(body["message_type"], "error")
        self.assertEqual(body["error"]["code"], "invalid_request")
        self.assertEqual(provider.calls, [])

    def test_malformed_json_string_body_returns_contract_error(self):
        async def send():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json="{invalid")
        response = asyncio.run(send())
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "invalid_request")

    def test_cached_news_and_feed_failure_are_not_exposed(self):
        self.seed(status="no_relevant_news")
        response, body, _ = self.run_async(market_request())
        self.assertEqual(response.status_code, 200)
        self.assertEqual([source["type"] for source in body["sources"]], ["technical"])

    def test_insufficient_market_data_skips_cache_and_models(self):
        response, body, provider = self.run_async(market_request(candles=1))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["reason_code"], "insufficient_market_data")
        self.assertEqual(provider.calls, [])

    def test_missing_current_quote_is_sent_over_http_runs_technical_and_notifies_market_closed(self):
        request = market_request(instrument="WDO")
        del request["current_quote"]
        del request["forming_candle"]
        request["unavailable_fields"] = list(dict.fromkeys([
            *request["unavailable_fields"],
            "current_quote", "current_quote.bid", "current_quote.ask", "forming_candle",
        ]))
        provider = FakeProvider()

        async def send():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json=request)

        with patch.dict("os.environ", {
            "AGENT_DECISION_ENABLED": "true", "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
            "AGENT_MACRO_CONTEXT_ENABLED": "false",
        }), patch("backend.main.OpenAIApiClient", return_value=provider):
            response = asyncio.run(send())

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "quote_unavailable")
        self.assertIsNone(body["decision"])
        self.assertNotIn("position_feedback", body)
        self.assertIn("Sem BID/ASK", body["reason"])
        self.assertIn("9h às 19h", body["reason"])
        self.assertIn("mercado fechado", body["reason"])
        self.assertEqual(body["sources"][0]["summary"], "Current indicators.")
        self.assertEqual(body["sources"][0]["data"]["model_interpretation"]["trend"], "bullish")
        validate_response(
            body, now=datetime.now(timezone.utc), expected_request_id=request["request_id"],
            expected_instrument=request["instrument"], tick_size=request["symbol_properties"]["tick_size"],
            expected_entry_types=["MARKET"],
        )

        self.assertEqual([name for name, _ in provider.calls], ["technical"])
        self.assertNotIn("current_quote", provider.calls[0][1]["snapshot"])
        self.assertNotIn("forming_candle", provider.calls[0][1]["snapshot"])

        # Request and response are visible in the HTTP debug log table even without current_quote.
        with self.factory() as session:
            logs = list(session.scalars(select(HttpRequestLog)).all())
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].response_status, 200)
        self.assertNotIn("current_quote", json.loads(logs[0].request_body))
        self.assertEqual(json.loads(logs[0].response_body)["reason_code"], "quote_unavailable")

    def test_missing_current_quote_win_uses_generic_closed_market_hint_and_skips_decide(self):
        request = market_request(instrument="WIN")
        del request["current_quote"]
        provider = FakeProvider()
        with patch.dict("os.environ", {
            "AGENT_DECISION_ENABLED": "true", "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
            "AGENT_MACRO_CONTEXT_ENABLED": "false",
        }), patch("backend.main.OpenAIApiClient", return_value=provider):
            response, body, _ = self.run_async(request, provider)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["reason_code"], "quote_unavailable")
        self.assertIn("mercado fechado", body["reason"])
        self.assertNotIn("9h às 19h", body["reason"])
        self.assertEqual([name for name, _ in provider.calls], ["technical"])

    def test_missing_current_quote_respects_decision_flag_and_technical_flag_and_sent_at_age(self):
        # DECISION disabled keeps decision_agent_disabled precedence and skips all models.
        req1 = market_request()
        del req1["current_quote"]
        with patch.dict("os.environ", {"AGENT_DECISION_ENABLED": "false", "AGENT_MACRO_CONTEXT_ENABLED": "false"}):
            r1, b1, p1 = self.run_async(req1, FakeProvider())
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(b1["reason_code"], "decision_agent_disabled")
        self.assertEqual(p1.calls, [])

        # Technical disabled with DECISION enabled still notifies quote_unavailable using deterministic evidence.
        req2 = market_request()
        del req2["current_quote"]
        with patch.dict("os.environ", {"AGENT_DECISION_ENABLED": "true", "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "false",
                                      "AGENT_MACRO_CONTEXT_ENABLED": "false"}):
            r2, b2, p2 = self.run_async(req2, FakeProvider())
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(b2["reason_code"], "quote_unavailable")
        self.assertEqual(p2.calls, [])
        self.assertTrue(b2["sources"][0]["summary"])
        validate_response(b2, now=datetime.now(timezone.utc), expected_request_id=req2["request_id"],
                          expected_instrument=req2["instrument"], tick_size=req2["symbol_properties"]["tick_size"],
                          expected_entry_types=["MARKET"])

        # Stale sent_at still fails preflight even when current_quote is omitted (setUp pins max age to 30 s).
        req3 = market_request(age_seconds=90)
        del req3["current_quote"]
        with patch.dict("os.environ", {"AGENT_DECISION_ENABLED": "true", "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
                                      "AGENT_MACRO_CONTEXT_ENABLED": "false"}):
            r3, b3, p3 = self.run_async(req3, FakeProvider())
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(b3["reason_code"], "stale_market_snapshot")
        self.assertEqual(p3.calls, [])

    def test_sparse_window_reaches_models_with_partial_indicators(self):
        self.seed()
        request = market_request(candles=12, window_minutes=24 * 60)
        provider = FakeProvider({"action": "NO_SIGNAL",
                                 "confidence": "low", "scenario": "Sinais incompletos.", "model_id": "test/decision"})
        response, body, provider = self.run_async(request, provider)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["reason_code"], "model_no_signal")
        self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])
        self.assertEqual(provider.calls[0][1]["indicators"]["status"], "partial")
        self.assertIsNone(provider.calls[0][1]["indicators"]["values"]["sma_20"])

    def test_entry_strictness_prefers_request_value_including_zero(self):
        with patch.dict("os.environ", {"AGENT_DECISION_ENTRY_STRICTNESS": "65",
                                      "AGENT_DECISION_ENABLED": "true", "AGENT_MACRO_CONTEXT_ENABLED": "false",
                                      "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true"}):
            for override, expected in ((None, 65), (0, 0), (100, 100)):
                with self.subTest(override=override):
                    request = market_request()
                    request["preferences"].pop("entry_strictness", None)
                    if override is not None:
                        request["preferences"]["entry_strictness"] = override
                    response, body, provider = self.run_async(request)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(body["status"], "actionable")
                    self.assertNotIn("entry_strictness", provider.calls[0][1])
                    self.assertEqual(provider.calls[1][1]["entry_strictness"], expected)

    def test_invalid_entry_strictness_returns_422_before_calling_agents(self):
        for invalid in (-1, 101, True, None, "50", 50.0):
            with self.subTest(invalid=invalid):
                request = market_request()
                request["preferences"]["entry_strictness"] = invalid
                response, body, provider = self.run_async(request)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(body["error"]["code"], "invalid_request")
                self.assertIn("preferences.entry_strictness", body["error"]["message"])
                self.assertEqual(provider.calls, [])

    def test_partial_indicators_cannot_produce_actionable_response(self):
        self.seed()
        response, body, provider = self.run_async(market_request(candles=12, window_minutes=24 * 60))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "insufficient_market_data")
        self.assertIsNone(body["decision"])
        self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])

    def test_provider_error_is_audited_without_actionable_decision(self):
        self.seed()
        request = market_request()
        provider = FakeProvider(OpenAIApiError("provider_timeout", "LLM provider request timed out.", retryable=True))
        response, body, _ = self.run_async(request, provider)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(body["error"]["code"], "provider_timeout")
        self.assertNotIn("decision", body)
        self.assertEqual(AnalysisRepository(self.factory).get(request["request_id"])["state"], "failed")

    def test_stale_at_arrival_returns_no_signal_without_models(self):
        self.seed()
        response, body, provider = self.run_async(market_request(age_seconds=35))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["reason_code"], "stale_market_snapshot")
        self.assertEqual(provider.calls, [])

    def test_old_quote_with_current_sent_at_is_stale(self):
        self.seed()
        request = market_request()
        quote_at = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00")) - timedelta(seconds=35)
        request["current_quote"]["timestamp"] = stamp(quote_at)
        response, body, provider = self.run_async(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["reason_code"], "stale_market_snapshot")
        self.assertEqual(provider.calls, [])

    def test_action_expiry_is_capped_by_market_deadline(self):
        self.seed()
        request = market_request()
        response, body, _ = self.run_async(request)
        self.assertEqual(body["status"], "actionable")
        expiry = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
        sent = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))
        self.assertLessEqual(expiry, sent + timedelta(seconds=30))

    def test_logs_stage_durations_without_credentials(self):
        self.seed()
        with patch("backend.main.logger.info") as info:
            self.run_async(market_request())
        records = [str(call) for call in info.call_args_list]
        for stage in ("indicators", "technical_interpretation", "decision", "persistence"):
            self.assertTrue(any(stage in record and "duration_ms=" in record for record in records), stage)
        self.assertNotIn("macro_cache_read", " ".join(records))
        self.assertNotIn("secret-test-key", " ".join(records))
        self.assertTrue(any('"terminal_indicators"' in record and '"daily_vwap":null' in record
                            for record in records))

    def test_snapshot_becoming_stale_during_models_is_not_actionable(self):
        self.seed()
        request = market_request()
        base = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))
        class Clock(datetime):
            current = base + timedelta(seconds=1)
            @classmethod
            def now(cls, tz=None):
                return cls.current
        class DelayedProvider(FakeProvider):
            async def decide(self, context):
                result = await super().decide(context)
                Clock.current = base + timedelta(seconds=31)
                return result
        with patch("backend.main.datetime", Clock):
            response, body, provider = self.run_async(request, DelayedProvider())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "stale_market_snapshot")
        self.assertIsNone(body["decision"])
        self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])


if __name__ == "__main__":
    unittest.main()
