import asyncio
import copy
import json
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.config import openai_api_model
from backend.database import Base
from backend.main import analyze, app
from backend.openai_api import (
    OpenAIApiClient,
    OpenAIApiError,
    validate_position_feedback_candidate,
)
from backend.position_feedback import build_position_metrics
from backend.repository import AnalysisRepository
from scripts.backend_contract import ContractError, validate_request, validate_response
from tests.test_analysis_api import market_request, stamp


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "contracts/examples"
TICK = 0.5


def fixture(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def feedback_request(*, candles=30, direction="BUY", age_seconds=0, window_minutes=24 * 60):
    request = market_request(candles=candles, age_seconds=age_seconds, window_minutes=window_minutes)
    request["request_id"] = str(uuid.uuid4())
    end = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))
    request["current_quote"]["bid"] = 128.0
    request["current_quote"]["ask"] = 128.5
    request["current_quote"]["last"] = 128.5
    entry = 120.0 if direction == "BUY" else 140.0
    request["position_feedback"] = {
        "position_id": "582134967",
        "direction": direction,
        "volume": 1.0,
        "entry_price": entry,
        "stop_loss": 112.0 if direction == "BUY" else 150.0,
        "take_profit": 136.0 if direction == "BUY" else 116.0,
        "opened_at": stamp(end - timedelta(minutes=60)),
        "unrealized_profit": 40.0 if direction == "BUY" else 57.5,
        "daily_realized_points": -15.0,
    }
    validate_request(request)
    return request


class FakeFeedbackProvider:
    model = "test/decision"
    technical_model = "test/technical"
    position_feedback_model = "test/feedback"

    def __init__(self, outcome=None):
        self.outcome = outcome if outcome is not None else {
            "action": "HOLD", "confidence": "medium",
            "scenario": "Estrutura ainda favorece a posição.", "model_id": "test/feedback",
        }
        self.calls = []

    async def interpret_technical(self, context):
        self.calls.append(("technical", context))
        return {
            "trend": "bullish", "momentum": "positive",
            "saturation": "none", "structure": "pullback",
            "support": 115.0, "resistance": 135.0,
            "entry_timing": "favorable", "summary": "Leitura técnica.",
            "rationale": "Estrutura preservada nos candles enviados.",
            "model_id": "test/technical",
        }

    async def review_position(self, context):
        self.calls.append(("review", context))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    async def decide(self, context):
        self.calls.append(("decision", context))
        raise AssertionError("decide must not run during position feedback")


class PositionFeedbackContractTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.request = feedback_request()

    def validate_response(self, response, *, expected_feedback="request"):
        feedback = self.request["position_feedback"] if expected_feedback == "request" else expected_feedback
        validate_response(
            response,
            now=self.now,
            expected_request_id=self.request["request_id"],
            expected_instrument=self.request["instrument"],
            tick_size=self.request["symbol_properties"]["tick_size"],
            expected_position_feedback=feedback,
        )

    def test_position_feedback_examples_pass_validators(self):
        req = fixture("request-position-feedback.json")
        validate_request(req)
        for name in ("response-position-feedback-hold.json", "response-position-feedback-close.json"):
            with self.subTest(example=name):
                resp = fixture(name)
                validate_response(
                    resp,
                    now=datetime(2026, 11, 25, 14, 5, 30, tzinfo=timezone.utc),
                    expected_request_id=req["request_id"],
                    expected_instrument=req["instrument"],
                    tick_size=req["symbol_properties"]["tick_size"],
                    expected_position_feedback=req["position_feedback"],
                )

    def test_request_accepts_negative_results_and_null_protection_levels(self):
        req = copy.deepcopy(self.request)
        req["position_feedback"]["unrealized_profit"] = -250.75
        req["position_feedback"]["daily_realized_points"] = -90.5
        req["position_feedback"]["stop_loss"] = None
        req["position_feedback"]["take_profit"] = None
        validate_request(req)
        # Entry-only request has no position_feedback key.
        plain = market_request()
        self.assertNotIn("position_feedback", plain)
        validate_request(plain)

    def test_request_rejects_invalid_position_feedback(self):
        base_pf = self.request["position_feedback"]
        mutations = {
            "not_object": lambda pf: pf.update({}),
            "missing_position_id": None,
            "bad_position_id_alpha": lambda pf: pf.update({"position_id": "abc-12"}),
            "bad_position_id_zero": lambda pf: pf.update({"position_id": "0"}),
            "bad_position_id_int": lambda pf: pf.update({"position_id": 582134967}),
            "bad_direction": lambda pf: pf.update({"direction": "CLOSE"}),
            "zero_volume": lambda pf: pf.update({"volume": 0}),
            "bool_volume": lambda pf: pf.update({"volume": True}),
            "negative_entry": lambda pf: pf.update({"entry_price": -1}),
            "negative_sl": lambda pf: pf.update({"stop_loss": -5}),
            "bool_tp": lambda pf: pf.update({"take_profit": False}),
            "opened_without_tz": lambda pf: pf.update({"opened_at": "2026-12-23T12:00:00"}),
            "opened_after_sent": lambda pf: pf.update({"opened_at": stamp(datetime.fromisoformat(self.request["sent_at"].replace("Z", "+00:00")) + timedelta(minutes=1))}),
            "nan_profit": lambda pf: pf.update({"unrealized_profit": float("nan")}),
            "bool_daily": lambda pf: pf.update({"daily_realized_points": True}),
        }
        for label, mutate in mutations.items():
            with self.subTest(case=label):
                req = copy.deepcopy(self.request)
                if label == "not_object":
                    req["position_feedback"] = []
                elif label == "missing_position_id":
                    del req["position_feedback"]["position_id"]
                else:
                    mutate(req["position_feedback"])
                with self.assertRaises(ContractError):
                    validate_request(req)

        req = copy.deepcopy(self.request)
        req["position_feedback"] = None
        with self.assertRaises(ContractError):
            validate_request(req)

    def test_response_validation_modes_are_strictly_separated(self):
        hold = {
            "schema_version": "1.5",
            "message_type": "analysis_response",
            "request_id": self.request["request_id"],
            "created_at": stamp(self.now - timedelta(seconds=1)),
            "expires_at": stamp(self.now + timedelta(seconds=30)),
            "instrument": self.request["instrument"],
            "status": "position_feedback",
            "decision": None,
            "reason_code": None,
            "reason": None,
            "position_feedback": {
                "action": "HOLD",
                "position_id": self.request["position_feedback"]["position_id"],
                "direction": "BUY",
                "reference_price": 128.0,
                "confidence": "medium",
                "scenario": "Tese continua válida.",
            },
            "sources": [],
        }
        self.validate_response(hold)
        close = copy.deepcopy(hold)
        close["position_feedback"]["action"] = "CLOSE"
        self.validate_response(close)

        # Position feedback status never accepted for an entry request.
        with self.assertRaises(ContractError):
            self.validate_response(hold, expected_feedback=None)

        # Actionable entry decision never accepted for a position feedback request.
        entry_like = copy.deepcopy(hold)
        entry_like["status"] = "actionable"
        entry_like["position_feedback"] = None
        entry_like["decision"] = {
            "direction": "BUY", "entry_type": "MARKET", "entry_price": 128.5, "reference_price": 128.5,
            "risk_reward": "1:2", "scenario": "Entrada", "confidence": "medium",
            "estimated_loss": 10.0, "net_expected_reward": 20.0,
        }
        with self.assertRaises(ContractError):
            self.validate_response(entry_like)

        for field, bad in (
            ("action", "BUY"),
            ("position_id", "999999"),
            ("direction", "SELL"),
            ("confidence", "certain"),
            ("reference_price", 128.3),
            ("reference_price", 0),
            ("scenario", ""),
            ("scenario", "x" * 241),
        ):
            with self.subTest(field=field, bad=bad):
                broken = copy.deepcopy(hold)
                broken["position_feedback"][field] = bad
                with self.assertRaises(ContractError):
                    self.validate_response(broken)

        non_null_decision = copy.deepcopy(hold)
        non_null_decision["decision"] = {}
        with self.assertRaises(ContractError):
            self.validate_response(non_null_decision)

    def test_candidate_validator_is_fail_closed_and_hides_model_text(self):
        valid = {"action": "CLOSE", "confidence": "high", "scenario": "Rompimento de suporte contra compra."}
        self.assertEqual(validate_position_feedback_candidate(dict(valid)), valid)
        for bad in (
            {**valid, "action": "BUY"},
            {**valid, "action": "SELL"},
            {**valid, "action": "NO_SIGNAL"},
            {**valid, "confidence": "very_high"},
            {**valid, "scenario": "private " + "x" * 240},
            {**valid, "scenario": "   "},
            {**valid, "scenario": None},
            {**valid, "stop_loss": 120.0},
        ):
            with self.subTest(bad=bad), self.assertRaises(OpenAIApiError) as caught:
                validate_position_feedback_candidate(bad)
            self.assertEqual(caught.exception.code, "invalid_model_output")
            self.assertNotIn("private", caught.exception.message)


class PositionFeedbackModelAndConfigTests(unittest.TestCase):
    def test_prompt_files_and_versions(self):
        from backend.prompts import PROMPT_VERSIONS, load_prompt

        self.assertEqual(PROMPT_VERSIONS["position_feedback"], "position-feedback-v1")
        self.assertEqual(PROMPT_VERSIONS["technical_interpretation"], "technical-interpretation-v9")
        self.assertEqual(PROMPT_VERSIONS["decision"], "market-decision-v13")
        prompt = load_prompt("position_feedback")
        self.assertTrue(prompt.startswith("VERSION: position-feedback-v1\n"))
        for marker in ("Postura cética", "CLOSE", "HOLD", "position_metrics", "giveback_from_mfe_points",
                       "voltar ao preço de entrada", "daily_realized_points", "1 a 240 caracteres", "macro_context"):
            self.assertIn(marker, prompt)
        tech = load_prompt("technical_interpretation")
        self.assertTrue(tech.startswith("VERSION: technical-interpretation-v9\n"))
        self.assertIn("snapshot.position_feedback", tech)
        self.assertIn("snapshot.forming_candle", tech)
        self.assertIn("snapshot.current_quote", tech)
        self.assertIn("mercado está fechado", tech)
        self.assertTrue((ROOT / "backend/prompts/technical_interpretation_v5.txt").exists())
        self.assertTrue((ROOT / "backend/prompts/technical_interpretation_v6.txt").exists())
        self.assertTrue((ROOT / "backend/prompts/technical_interpretation_v7.txt").exists())

    def test_model_fallback_chain(self):
        with patch.dict("os.environ", {
            "OPENAI_MODEL_POSITION_FEEDBACK": "vendor/review-model",
            "OPENAI_MODEL_DECISION": "vendor/decision-model",
            "OPENAI_MODEL": "vendor/fallback-model",
        }, clear=False):
            self.assertEqual(openai_api_model("position_feedback"), "vendor/review-model")
        with patch.dict("os.environ", {
            "OPENAI_MODEL_POSITION_FEEDBACK": "",
            "OPENAI_MODEL_DECISION": "vendor/decision-model",
            "OPENAI_MODEL": "vendor/fallback-model",
        }, clear=False):
            self.assertEqual(openai_api_model("position_feedback"), "vendor/decision-model")
        with patch.dict("os.environ", {
            "OPENAI_MODEL_POSITION_FEEDBACK": "",
            "OPENAI_MODEL_DECISION": "",
            "OPENAI_MODEL": "vendor/fallback-model",
        }, clear=False):
            self.assertEqual(openai_api_model("position_feedback"), "vendor/fallback-model")

    def test_review_position_http_call_and_single_format_retry(self):
        requests = []

        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            self.assertEqual(body["response_format"]["json_schema"]["name"], "position_feedback_review")
            self.assertIn("position-feedback-v1", body["messages"][0]["content"])
            scenario = "x" * 241 if len(requests) == 1 else "Rompimento contra a posição; risco elevado."
            payload = {"action": "CLOSE", "confidence": "high", "scenario": scenario}
            return httpx.Response(200, json={
                "model": "test/feedback",
                "choices": [{"message": {"content": json.dumps(payload)}}],
            })

        client = OpenAIApiClient(
            lambda: "secret-key", model="test/decision", position_feedback_model="test/feedback",
            transport=httpx.MockTransport(respond),
        )
        result = asyncio.run(client.review_position({"position_metrics": {"unrealized_points": -5}}))
        self.assertEqual(result["action"], "CLOSE")
        self.assertEqual(len(requests), 2)
        self.assertIn("exceeds 240 characters", requests[1]["messages"][0]["content"])

        # Persistent format error stops after two calls and raises OpenAIApiError.
        calls = []

        def always_invalid(request):
            calls.append(1)
            payload = {"action": "NO_SIGNAL", "confidence": "low", "scenario": "não suportado"}
            return httpx.Response(200, json={
                "choices": [{"message": {"content": json.dumps(payload)}}],
            })

        client2 = OpenAIApiClient(lambda: "secret-key", transport=httpx.MockTransport(always_invalid))
        with self.assertRaises(OpenAIApiError) as caught:
            asyncio.run(client2.review_position({}))
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertEqual(len(calls), 2)


class PositionMetricsTests(unittest.TestCase):
    def test_buy_metrics_include_mfe_mae_giveback_and_remaining_rr(self):
        req = feedback_request(direction="BUY", candles=30)
        sent = datetime.fromisoformat(req["sent_at"].replace("Z", "+00:00"))
        # Position opened 17 minutes ago: last 3 full candles (15 min) + current forming overlap.
        # Candles from market_request: last candle index 29 close = 129, high = 130, low = 128.
        req["position_feedback"]["opened_at"] = stamp(sent - timedelta(minutes=16))
        req["position_feedback"]["entry_price"] = 120.0
        req["position_feedback"]["stop_loss"] = 112.0
        req["position_feedback"]["take_profit"] = 140.0
        req["current_quote"]["bid"] = 128.0
        metrics = build_position_metrics(req)
        self.assertEqual(metrics["direction"], "BUY")
        self.assertEqual(metrics["reference_exit_price"], 128.0)
        self.assertEqual(metrics["unrealized_points"], 8.0)
        # Last three candle highs are 127? index 27 -> close 127 high 128; index 28 high 129; index 29 high 130.
        self.assertEqual(metrics["mfe_points"], 10.0)
        self.assertGreaterEqual(metrics["mae_points"], 0.0)
        self.assertEqual(metrics["giveback_from_mfe_points"], 2.0)
        self.assertEqual(metrics["stop_buffer_points"], 16.0)  # 128 - 112
        self.assertEqual(metrics["take_profit_remaining_points"], 12.0)  # 140 - 128
        self.assertAlmostEqual(metrics["remaining_reward_risk_ratio"], 0.75, places=4)
        self.assertEqual(metrics["minutes_open"], 16.0)
        self.assertEqual(metrics["daily_realized_points"], -15.0)

    def test_forming_candle_extremes_contribute_to_mfe_and_mae(self):
        req = feedback_request(direction="BUY", candles=30)
        sent = datetime.fromisoformat(req["sent_at"].replace("Z", "+00:00"))
        req["position_feedback"]["opened_at"] = stamp(sent - timedelta(minutes=16))
        req["position_feedback"]["entry_price"] = 120.0
        baseline = build_position_metrics(req)
        req["forming_candle"]["high"] = 135.0
        req["forming_candle"]["low"] = 111.0
        updated = build_position_metrics(req)
        self.assertEqual(updated["mfe_points"], 15.0)  # 135 - 120
        self.assertEqual(updated["mae_points"], 9.0)  # 120 - 111
        self.assertEqual(updated["candles_since_open"], baseline["candles_since_open"])

        # Forming bar opened after sent_at is ignored defensively by metrics.
        req["forming_candle"]["timestamp"] = stamp(sent + timedelta(minutes=5))
        ignored = build_position_metrics(req)
        self.assertEqual(ignored["mfe_points"], baseline["mfe_points"])

    def test_sell_metrics_and_null_levels(self):
        req = feedback_request(direction="SELL", candles=30)
        req["position_feedback"]["opened_at"] = stamp(
            datetime.fromisoformat(req["sent_at"].replace("Z", "+00:00")) - timedelta(minutes=10)
        )
        req["position_feedback"]["stop_loss"] = None
        req["position_feedback"]["take_profit"] = None
        metrics = build_position_metrics(req)
        self.assertEqual(metrics["reference_exit_price"], 128.5)
        self.assertEqual(metrics["unrealized_points"], 11.5)  # 140 - 128.5
        self.assertIsNone(metrics["stop_buffer_points"])
        self.assertIsNone(metrics["take_profit_remaining_points"])
        self.assertIsNone(metrics["remaining_reward_risk_ratio"])


class PositionFeedbackRouteTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)

    def tearDown(self):
        self.engine.dispose()

    def run_request(self, request, provider=None, env=None):
        provider = provider or FakeFeedbackProvider()
        env_patch = {"AGENT_MACRO_CONTEXT_ENABLED": "false", "MARKET_SNAPSHOT_MAX_AGE_SECONDS": "30"}
        if env:
            env_patch.update(env)
        async def call():
            return await analyze(request)
        with patch.dict("os.environ", env_patch), \
             patch("backend.main.get_session_factory", return_value=self.factory), \
             patch("backend.main.OpenAIApiClient", return_value=provider):
            response = asyncio.run(call())
        return response, json.loads(response.body), provider

    def assert_valid_feedback_response(self, request, body):
        validate_response(
            body,
            now=datetime.now(timezone.utc),
            expected_request_id=request["request_id"],
            expected_instrument=request["instrument"],
            tick_size=request["symbol_properties"]["tick_size"],
            expected_position_feedback=request["position_feedback"],
        )

    def test_position_feedback_without_current_quote_runs_technical_and_preserves_position(self):
        request = feedback_request(direction="BUY")
        del request["current_quote"]
        provider = FakeFeedbackProvider()
        response, body, provider = self.run_request(request, provider, env={
            "AGENT_DECISION_ENABLED": "true", "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "quote_unavailable")
        self.assertIsNone(body["decision"])
        self.assertNotIn("position_feedback", body)
        self.assertIn("Sem BID/ASK", body["reason"])
        self.assertEqual([name for name, _ in provider.calls], ["technical"])
        self.assertIn("model_interpretation", body["sources"][0]["data"])
        self.assert_valid_feedback_response(request, body)

    def test_hold_and_close_run_review_agent_not_entry_decision(self):
        for action, direction, ref_price in (("HOLD", "BUY", 128.0), ("CLOSE", "BUY", 128.0), ("CLOSE", "SELL", 128.5)):
            with self.subTest(action=action, direction=direction):
                request = feedback_request(direction=direction)
                outcome = {
                    "action": action, "confidence": "high",
                    "scenario": "Motivo técnico concreto da revisão.", "model_id": "test/feedback-model",
                }
                response, body, provider = self.run_request(request, FakeFeedbackProvider(outcome))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(body["status"], "position_feedback")
                self.assertIsNone(body["decision"])
                self.assertIsNone(body["reason_code"])
                self.assertIsNone(body["reason"])
                review = body["position_feedback"]
                self.assertEqual(review["action"], action)
                self.assertEqual(review["position_id"], request["position_feedback"]["position_id"])
                self.assertEqual(review["direction"], direction)
                self.assertEqual(review["reference_price"], ref_price)
                self.assertEqual(review["scenario"], outcome["scenario"])
                self.assertIn("technical", [s["type"] for s in body["sources"]])
                self.assert_valid_feedback_response(request, body)

                names = [name for name, _ in provider.calls]
                self.assertEqual(names, ["technical", "review"])
                review_context = provider.calls[1][1]
                self.assertEqual(review_context["mode"], "position_feedback")
                self.assertIn("position_metrics", review_context)
                self.assertIn("position_metrics", provider.calls[0][1])
                self.assertIn("technical_interpretation", review_context["subagent_outputs"])
                self.assertFalse(review_context["macro_context"]["available"])

                record = AnalysisRepository(self.factory).get(request["request_id"])
                self.assertEqual(record["state"], "position_feedback")
                self.assertEqual(record["decision"]["action"], action)
                self.assertEqual(record["request_snapshot"]["position_feedback"]["position_id"],
                                 request["position_feedback"]["position_id"])
                components = {v["component"]: v["version"] for v in record["versions"]}
                self.assertEqual(components.get("position_feedback"), "position-feedback-v1")
                self.assertEqual(components.get("position_feedback_model"), "test/feedback-model")
                self.assertNotIn("decision", components)
                self.assertNotIn("decision_model", components)

    def test_entry_mode_still_uses_decide_and_omits_position_feedback(self):
        class EntryProvider(FakeFeedbackProvider):
            async def decide(self, context):
                self.calls.append(("decision", context))
                return {"action": "BUY", "confidence": "medium", "scenario": "Entrada válida.", "model_id": "test/decision"}

        request = market_request(candles=30, window_minutes=24 * 60)
        request["request_id"] = str(uuid.uuid4())
        request["current_quote"]["bid"] = 128.0
        request["current_quote"]["ask"] = 128.5
        # Make levels on tick with tick_size 0.5: defaults stop 10 -> effective 10, entry 128.5.
        response, body, provider = self.run_request(request, EntryProvider())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "actionable")
        self.assertNotIn("position_feedback", body)
        self.assertEqual([name for name, _ in provider.calls], ["technical", "decision"])

    def test_decision_agent_disabled_returns_no_signal_without_models(self):
        request = feedback_request()
        response, body, provider = self.run_request(request, env={"AGENT_DECISION_ENABLED": "false"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "decision_agent_disabled")
        self.assertNotIn("position_feedback", body)
        self.assertEqual(provider.calls, [])

    def test_technical_agent_disabled_still_reviews_with_deterministic_indicators(self):
        request = feedback_request()
        response, body, provider = self.run_request(
            request, env={"AGENT_TECHNICAL_INTERPRETATION_ENABLED": "false"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "position_feedback")
        self.assertEqual([name for name, _ in provider.calls], ["review"])
        self.assertEqual(provider.calls[0][1]["subagent_outputs"], {})
        self.assertNotIn("model_interpretation", body["sources"][0]["data"])

    def test_insufficient_partial_and_stale_never_return_close(self):
        # Fewer than 5 candles: no models called.
        few = feedback_request(candles=4)
        response, body, provider = self.run_request(few, FakeFeedbackProvider({
            "action": "CLOSE", "confidence": "high", "scenario": "Sair.", "model_id": "m",
        }))
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "insufficient_market_data")
        self.assertEqual(provider.calls, [])

        # Partial 5..19 candles: even a CLOSE candidate from the model becomes no_signal.
        partial = feedback_request(candles=10)
        response, body, provider = self.run_request(partial, FakeFeedbackProvider({
            "action": "CLOSE", "confidence": "high", "scenario": "Sair.", "model_id": "m",
        }))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "insufficient_market_data")
        self.assertNotIn("position_feedback", body)
        self.assertIsNone(body["decision"])

        # Stale on arrival: no models called.
        stale = feedback_request(age_seconds=60)
        response, body, provider = self.run_request(stale)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "stale_market_snapshot")
        self.assertEqual(provider.calls, [])

    def test_snapshot_becoming_stale_during_review_is_not_actionable(self):
        request = feedback_request()
        base = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))

        class Clock(datetime):
            current = base + timedelta(seconds=1)

            @classmethod
            def now(cls, tz=None):
                return cls.current

        class DelayedProvider(FakeFeedbackProvider):
            async def review_position(self, context):
                result = await super().review_position(context)
                Clock.current = base + timedelta(seconds=31)
                return result

        with patch("backend.main.datetime", Clock):
            response, body, _ = self.run_request(request, DelayedProvider({
                "action": "CLOSE", "confidence": "high", "scenario": "Sair.", "model_id": "m",
            }))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "stale_market_snapshot")
        self.assertNotIn("position_feedback", body)

    def test_provider_error_returns_503_envelope_and_never_closes(self):
        request = feedback_request()
        provider = FakeFeedbackProvider(OpenAIApiError("provider_timeout", "Model timed out.", retryable=True))
        response, body, _ = self.run_request(request, provider)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(body["message_type"], "error")
        self.assertEqual(body["error"]["code"], "provider_timeout")
        self.assertNotIn("position_feedback", body)
        self.assertNotIn("decision", body)
        self.assertEqual(AnalysisRepository(self.factory).get(request["request_id"])["state"], "failed")

    def test_off_tick_quote_in_feedback_returns_no_signal_off_tick_without_models(self):
        request = feedback_request()
        request["current_quote"]["bid"] = 128.3  # off tick_size 0.5
        validate_request(request)
        response, body, provider = self.run_request(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "off_tick")
        self.assertEqual(provider.calls, [])

    def test_invalid_position_feedback_returns_422_envelope_via_http_route(self):
        request = feedback_request()
        request["position_feedback"]["direction"] = "EXIT"

        async def post():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                return await client.post("/v1/analyze", json=request)

        response = asyncio.run(post())
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["message_type"], "error")
        self.assertEqual(response.json()["error"]["code"], "invalid_request")

    def test_end_to_end_real_openai_client_with_mocked_provider_http(self):
        from backend.prompts import build_user_prompt, USER_PROMPT_JSON_MARKER

        http_bodies = []

        def provider_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            http_bodies.append(body)
            self.assertNotIn("tools", body)
            schema_name = body["response_format"]["json_schema"]["name"]
            if schema_name == "technical_interpretation":
                content = {
                    "trend": "bearish", "momentum": "negative", "saturation": "none",
                    "structure": "breakdown", "support": 110.0, "resistance": 125.0,
                    "entry_timing": "avoid", "summary": "Perda de estrutura contra compra.",
                    "rationale": "Candles recentes perdem suporte com momentum vendedor contra posição comprada.",
                }
            else:
                self.assertEqual(schema_name, "position_feedback_review")
                content = {
                    "action": "CLOSE", "confidence": "high",
                    "scenario": "Estrutura perdeu suporte contra a compra; sair protege o capital.",
                }
            return httpx.Response(200, json={
                "model": body["model"],
                "choices": [{"message": {"content": json.dumps(content)}}],
            })

        real_client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/decision-model",
            technical_model="test/tech-model",
            position_feedback_model="test/review-model",
            transport=httpx.MockTransport(provider_handler),
        )
        request = feedback_request()
        with patch.dict("os.environ", {
            "AGENT_MACRO_CONTEXT_ENABLED": "false",
            "AGENT_DECISION_ENABLED": "true",
            "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
            "MARKET_SNAPSHOT_MAX_AGE_SECONDS": "30",
        }), patch("backend.main.get_session_factory", return_value=self.factory), \
             patch("backend.main.OpenAIApiClient", return_value=real_client):
            response = asyncio.run(analyze(request))

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "position_feedback")
        self.assertEqual(body["position_feedback"]["action"], "CLOSE")
        self.assertEqual(body["position_feedback"]["position_id"], request["position_feedback"]["position_id"])
        self.assert_valid_feedback_response(request, body)

        # Two HTTP calls to the provider: technical interpretation then position review.
        self.assertEqual(len(http_bodies), 2)
        self.assertEqual(http_bodies[0]["model"], "test/tech-model")
        self.assertIn("technical-interpretation-v9", http_bodies[0]["messages"][0]["content"])
        self.assertEqual(http_bodies[1]["model"], "test/review-model")
        self.assertIn("position-feedback-v1", http_bodies[1]["messages"][0]["content"])

        tech_user_json = json.loads(
            http_bodies[0]["messages"][1]["content"].split(USER_PROMPT_JSON_MARKER, 1)[1].strip()
        )
        self.assertIn("position_metrics", tech_user_json)
        self.assertIn("position_feedback", tech_user_json["snapshot"])
        review_user_json = json.loads(
            http_bodies[1]["messages"][1]["content"].split(USER_PROMPT_JSON_MARKER, 1)[1].strip()
        )
        self.assertEqual(review_user_json["mode"], "position_feedback")
        self.assertEqual(review_user_json["position_metrics"]["unrealized_points"],
                         tech_user_json["position_metrics"]["unrealized_points"])
        self.assertEqual(review_user_json["subagent_outputs"]["technical_interpretation"]["structure"], "breakdown")

    def test_http_surface_remains_two_routes(self):
        paths = sorted({route.path for route in app.routes if route.path != "/" and not route.path.startswith("/openapi")})
        # Only explicit routes exist (docs/openapi are disabled).
        self.assertEqual(paths, ["/health", "/v1/analyze"])


if __name__ == "__main__":
    unittest.main()
