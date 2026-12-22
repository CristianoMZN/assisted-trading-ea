import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.main import app
from backend.openai_api import OpenAIApiError
from backend.repository import AnalysisRepository
from scripts.backend_contract import validate_response
from tests.test_analysis_api import FakeProvider, market_request


class OnlineFlowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        self.repository = AnalysisRepository(self.factory)
        self.stack = [
            patch.dict("os.environ", {"AGENT_DECISION_ENABLED": "true",
                                      "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
                                      "AGENT_MACRO_CONTEXT_ENABLED": "false",
                                      "MARKET_SNAPSHOT_MAX_AGE_SECONDS": "30"}),
            patch("backend.main.get_session_factory", return_value=self.factory),
            patch("backend.macro_research.collect_macro_research", side_effect=AssertionError("Macro collection called online")),
            # The stored macroeconomic context is opt-in: without the flag the
            # online route never reads it.
            patch("backend.macro_repository.MacroRepository.latest_report",
                  side_effect=AssertionError("macro cache read")),
        ]
        for item in self.stack:
            item.start()
            self.addCleanup(item.stop)

    def send(self, request, provider):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json=request)
        with patch("backend.main.OpenAIApiClient", return_value=provider):
            return asyncio.run(run())

    def test_actionable_and_no_signal_responses_and_audit(self):
        outcomes = [
            FakeProvider().outcome,
            {"action": "SELL", "confidence": "medium",
             "scenario": "Candidate.", "model_id": "test/decision"},
            {"action": "NO_SIGNAL", "confidence": "low",
             "scenario": "Sem sinal.", "model_id": "test/decision"},
        ]
        for index, outcome in enumerate(outcomes):
            with self.subTest(action=outcome["action"]):
                request = market_request()
                self.assertNotIn("max_loss_per_trade", request["preferences"])
                self.assertNotIn("daily_loss_limit", request["preferences"])
                request["request_id"] = f"123e4567-e89b-42d3-a456-4266141740{index:02d}"
                provider = FakeProvider(outcome)
                response = self.send(request, provider)
                self.assertEqual(response.status_code, 200)
                body = response.json()
                validate_response(body, now=datetime.now(timezone.utc),
                                  expected_request_id=request["request_id"],
                                  expected_instrument=request["instrument"],
                                  tick_size=request["symbol_properties"]["tick_size"])
                self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])
                self.assertEqual(provider.calls[1][1]["active_subagents"], ["technical_interpretation"])
                self.assertFalse(provider.calls[1][1]["macro_context"]["available"])
                self.assertEqual([source["type"] for source in body["sources"]], ["technical"])
                self.assertEqual(body["sources"][0]["data"]["model_interpretation"]["summary"], "Current indicators.")
                if outcome["action"] == "NO_SIGNAL":
                    self.assertEqual(body["reason_code"], "model_no_signal")
                    self.assertIsNone(body["decision"])
                else:
                    self.assertEqual(body["decision"]["direction"], outcome["action"])
                    # The reference price comes from the snapshot quote (ask for BUY, bid for SELL)
                    self.assertEqual(body["decision"]["reference_price"],
                                     5422.5 if outcome["action"] == "BUY" else 5422.0)
                    self.assertEqual(body["decision"]["risk_reward"], "1:2")
                    self.assertNotIn("stop_loss", body["decision"])
                    self.assertNotIn("take_profit", body["decision"])
                    expiry = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
                    sent = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))
                    self.assertLessEqual(expiry, sent + timedelta(seconds=30))
                audit = self.repository.get(request["request_id"])
                self.assertEqual(audit["state"], body["status"])
                self.assertIsNone(audit["macro_execution_id"])
                self.assertEqual(audit["evidence"][0]["data"], body["sources"][0]["data"])

    def test_invalid_stale_and_provider_error(self):
        for case in ("invalid", "stale", "provider"):
            with self.subTest(case=case):
                request = market_request(age_seconds=35 if case == "stale" else 0)
                if case == "invalid":
                    request.pop("preferences")
                provider = FakeProvider(OpenAIApiError("provider_timeout", "Timed out.", retryable=True)) if case == "provider" else FakeProvider()
                response = self.send(request, provider)
                body = response.json()
                self.assertEqual(body["schema_version"], "1.5")
                self.assertEqual(body["request_id"], request["request_id"])
                if case == "stale":
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(body["reason_code"], "stale_market_snapshot")
                    self.assertIsNone(body["decision"])
                    self.assertEqual(self.repository.get(request["request_id"])["reason_code"], body["reason_code"])
                else:
                    self.assertEqual(response.status_code, 422 if case == "invalid" else 503)
                    self.assertEqual(body["message_type"], "error")
                    self.assertEqual(body["error"]["code"], "invalid_request" if case == "invalid" else "provider_timeout")
                    if case == "provider":
                        self.assertEqual(self.repository.get(request["request_id"])["reason_code"], "provider_timeout")
                if case != "provider":
                    self.assertEqual(provider.calls, [])

    def test_snapshot_or_quote_expires_during_each_model_call(self):
        for stage in ("technical", "decision"):
            for expired in ("snapshot", "quote"):
                with self.subTest(stage=stage, expired=expired):
                    request = market_request()
                    base = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))
                    if expired == "quote":
                        request["current_quote"]["timestamp"] = (base - timedelta(seconds=10)).isoformat()

                    class Clock(datetime):
                        current = base + timedelta(seconds=1)

                        @classmethod
                        def now(cls, tz=None):
                            return cls.current

                    class DelayedProvider(FakeProvider):
                        async def interpret_technical(self, context):
                            result = await super().interpret_technical(context)
                            if stage == "technical":
                                Clock.current = base + timedelta(seconds=31 if expired == "snapshot" else 21)
                            return result

                        async def decide(self, context):
                            result = await super().decide(context)
                            if stage == "decision":
                                Clock.current = base + timedelta(seconds=31 if expired == "snapshot" else 21)
                            return result

                    provider = DelayedProvider()
                    with patch("backend.main.datetime", Clock):
                        response = self.send(request, provider)
                    body = response.json()
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(body["reason_code"], "stale_market_snapshot")
                    self.assertIsNone(body["decision"])
                    self.assertEqual([name for name, _ in provider.calls],
                                     ["technical"] if stage == "technical" else ["technical", "decision"])
                    audit = self.repository.get(request["request_id"])
                    self.assertEqual(audit["reason_code"], "stale_market_snapshot")
                    self.assertEqual(audit["reason"], body["reason"])
                    self.assertIsNone(audit["decision"])
