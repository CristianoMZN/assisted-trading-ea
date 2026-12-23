import asyncio
import copy
import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.main import app
from backend.openai_api import (
    DECISION_SCHEMA,
    OpenAIApiClient,
    OpenAIApiError,
    validate_candidate,
    validate_technical_interpretation,
)
from backend.risk import RiskValidationError, validate_operational_candidate
from backend.repository import AnalysisRepository
from scripts.backend_contract import ContractError, validate_request, validate_response
from scripts.hopscotch_snapshot import make_snapshot, parse_entry_types
from tests.test_analysis_api import market_request, stamp


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "contracts/examples"
NOW = datetime(2026, 11, 25, 14, 5, 30, tzinfo=timezone.utc)


def fixture(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def technical_levels(support=5420.0, resistance=5426.0):
    return {
        "trend": "bullish", "momentum": "positive", "saturation": "none",
        "structure": "pullback", "support": support, "resistance": resistance,
        "entry_timing": "wait_pullback", "summary": "Viés em recuo para nível observado.",
        "rationale": "Níveis observados nos candles recentes sem exaustão extrema.",
        "model_id": "test/technical",
    }


class PendingRiskTests(unittest.TestCase):
    def setUp(self):
        self.request = fixture("request-entry-types.json")
        self.ti = technical_levels()

    def candidate(self, action="BUY", entry_type="LIMIT"):
        return {"action": action, "entry_type": entry_type, "confidence": "medium",
                "scenario": "Cenário operacional curto."}

    def test_four_pending_types_exact_trigger_prices_and_estimates(self):
        expected = {
            ("BUY", "LIMIT"): 5420.0,
            ("SELL", "LIMIT"): 5426.0,
            ("BUY", "STOP"): 5426.5,
            ("SELL", "STOP"): 5418.5,
        }
        for (action, entry_type), price in expected.items():
            with self.subTest(action=action, entry_type=entry_type):
                result = validate_operational_candidate(
                    self.candidate(action, entry_type), self.request, self.ti
                )
                self.assertEqual(result["direction"], action)
                self.assertEqual(result["entry_type"], entry_type)
                self.assertEqual(result["entry_price"], price)
                self.assertEqual(result["reference_price"], 5422.5 if action == "BUY" else 5422.0)
                self.assertNotIn("stop_loss", result)
                self.assertNotIn("take_profit", result)
                self.assertAlmostEqual(result["estimated_loss"], 11.5)
                self.assertAlmostEqual(result["net_expected_reward"], 18.5)

    def test_limit_anchors_support_and_resistance_alignment_to_tick(self):
        # Non-tick support 5420.3 floors to 5420.0 for Buy Limit (never above anchor).
        ti = technical_levels(support=5420.3, resistance=5426.2)
        buy = validate_operational_candidate(self.candidate("BUY", "LIMIT"), self.request, ti)
        self.assertEqual(buy["entry_price"], 5420.0)
        sell = validate_operational_candidate(self.candidate("SELL", "LIMIT"), self.request, ti)
        # ceil to tick keeps Sell Limit at or above resistance anchor 5426.2 -> 5426.5.
        self.assertEqual(sell["entry_price"], 5426.5)

    def test_limit_fallback_to_swing_when_support_resistance_missing_or_wrong_side(self):
        for ti in (None, technical_levels(support=None, resistance=None),
                   technical_levels(support=9999.0, resistance=1.0)):
            with self.subTest(ti=ti):
                buy = validate_operational_candidate(self.candidate("BUY", "LIMIT"), self.request, ti)
                sell = validate_operational_candidate(self.candidate("SELL", "LIMIT"), self.request, ti)
                # swing low of last 12 candles = 5419.0; swing high = 5426.0.
                self.assertEqual(buy["entry_price"], 5419.0)
                self.assertEqual(sell["entry_price"], 5426.0)

    def test_swing_lookback_uses_at_most_last_12_candles(self):
        request = copy.deepcopy(self.request)
        recent = request["candles"]
        # 18 older candles (positions 1..18 from start) carry extreme prices outside the last 12.
        older = [
            {"timestamp": f"2026-11-25T{11 + (15 + i) // 60:02d}:{(15 + i) % 60:02d}:00Z",
             "open": 5422.0, "high": 5500.0, "low": 5300.0, "close": 5422.0,
             "tick_volume": 10, "real_volume": None, "buy_volume": None, "sell_volume": None}
            for i in range(18)
        ]
        # Add 8 normal filler candles so only the last 12 remain inside the lookback window.
        filler = [
            {"timestamp": f"2026-11-25T{13 + (45 + i * 5) // 60:02d}:{(45 + i * 5) % 60:02d}:00Z",
             "open": 5422.0, "high": 5423.0, "low": 5421.0, "close": 5422.0,
             "tick_volume": 10, "real_volume": None, "buy_volume": None, "sell_volume": None}
            for i in range(8)
        ]
        request["candles"] = older + filler + recent
        buy = validate_operational_candidate(self.candidate("BUY", "LIMIT"), request, None)
        sell = validate_operational_candidate(self.candidate("SELL", "STOP"), request, None)
        self.assertEqual(buy["entry_price"], 5419.0)
        self.assertEqual(sell["entry_price"], 5418.5)

    def test_broker_minimum_distance_applies_to_trigger_price(self):
        request = copy.deepcopy(self.request)
        request["symbol_properties"]["point"] = 0.01
        request["symbol_properties"]["stops_level_points"] = 1000  # min_dist = 10.0 price units
        for action, entry_type in (("BUY", "LIMIT"), ("SELL", "LIMIT"), ("BUY", "STOP"), ("SELL", "STOP")):
            with self.subTest(action=action, entry_type=entry_type):
                result = validate_operational_candidate(
                    self.candidate(action, entry_type), request, self.ti
                )
                entry = result["entry_price"]
                self.assertAlmostEqual(entry / 0.5, round(entry / 0.5))
                reference = 5422.5 if action == "BUY" else 5422.0
                self.assertGreaterEqual(abs(entry - reference), 10.0 - 1e-9)
                if entry_type == "LIMIT" and action == "BUY":
                    self.assertLess(entry, 5422.5)
                elif entry_type == "LIMIT" and action == "SELL":
                    self.assertGreater(entry, 5422.0)
                elif entry_type == "STOP" and action == "BUY":
                    self.assertGreater(entry, 5422.5)
                else:
                    self.assertLess(entry, 5422.0)

    def test_pending_rejects_disallowed_entry_type_and_invalid_preferences(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["allowed_entry_types"] = ["LIMIT"]
        with self.assertRaises(RiskValidationError) as caught:
            validate_operational_candidate(self.candidate("BUY", "MARKET"), request, self.ti)
        self.assertEqual(caught.exception.reason_code, "invalid_direction")
        with self.assertRaises(RiskValidationError) as caught:
            validate_operational_candidate(self.candidate("BUY", "STOP"), request, self.ti)
        self.assertEqual(caught.exception.reason_code, "invalid_direction")

        request["preferences"]["allowed_entry_types"] = ["STOP_LIMIT"]
        with self.assertRaises(RiskValidationError) as caught:
            validate_operational_candidate(self.candidate("BUY", "LIMIT"), request, self.ti)
        self.assertEqual(caught.exception.reason_code, "risk_limit_unconfigured")

    def test_market_entry_price_matches_reference_price(self):
        for action in ("BUY", "SELL"):
            result = validate_operational_candidate(self.candidate(action, "MARKET"), self.request)
            self.assertEqual(result["entry_type"], "MARKET")
            self.assertEqual(result["entry_price"], result["reference_price"])

    def test_pending_still_enforces_sl_tp_distance_and_net_reward(self):
        request = copy.deepcopy(self.request)
        request["symbol_properties"]["stops_level_points"] = 2000  # min_dist = 20 > stop 10
        with self.assertRaises(RiskValidationError) as caught:
            validate_operational_candidate(self.candidate("BUY", "LIMIT"), request, self.ti)
        self.assertEqual(caught.exception.reason_code, "stop_level_violation")

        request = copy.deepcopy(self.request)
        request["preferences"]["round_trip_cost_per_contract"] = 100.0
        with self.assertRaises(RiskValidationError) as caught:
            validate_operational_candidate(self.candidate("BUY", "STOP"), request, self.ti)
        self.assertEqual(caught.exception.reason_code, "net_return_non_positive")


class EntryTypesContractTests(unittest.TestCase):
    def setUp(self):
        self.request = fixture("request-entry-types.json")

    def validate_response(self, response, expected_types=None):
        validate_response(
            response,
            now=NOW,
            expected_request_id=self.request["request_id"],
            expected_instrument=self.request["instrument"],
            tick_size=self.request["symbol_properties"]["tick_size"],
            expected_entry_types=expected_types,
        )

    def test_request_accepts_all_seven_non_empty_subsets(self):
        subsets = [
            ["MARKET"], ["LIMIT"], ["STOP"],
            ["MARKET", "LIMIT"], ["MARKET", "STOP"], ["LIMIT", "STOP"],
            ["LIMIT", "STOP", "MARKET"],
        ]
        for subset in subsets:
            with self.subTest(subset=subset):
                req = copy.deepcopy(self.request)
                req["preferences"]["allowed_entry_types"] = subset
                validate_request(req)
        req = copy.deepcopy(self.request)
        req["preferences"].pop("allowed_entry_types")
        validate_request(req)

    def test_request_rejects_invalid_allowed_entry_types(self):
        for bad in ([], ["LIMIT", "LIMIT"], ["BUY_LIMIT"], ["STOP_LIMIT"], ["market"], None, "LIMIT", 1, True, ["LIMIT", None]):
            with self.subTest(bad=bad):
                req = copy.deepcopy(self.request)
                req["preferences"]["allowed_entry_types"] = bad
                with self.assertRaises(ContractError):
                    validate_request(req)

    def test_examples_pass_validators_and_match_candidate_engine(self):
        req = fixture("request-entry-types.json")
        validate_request(req)
        self.assertEqual(validate_request(req), None)
        ti = fixture("response-buy-limit.json")["sources"][0]["data"]["model_interpretation"]
        validate_technical_interpretation({k: v for k, v in ti.items() if k != "model_id"})
        for name in ("response-buy-limit.json", "response-sell-limit.json",
                     "response-buy-stop.json", "response-sell-stop.json"):
            with self.subTest(name=name):
                resp = fixture(name)
                self.validate_response(resp, expected_types=["MARKET", "LIMIT", "STOP"])
                # Example entry_price matches the deterministic backend computation.
                recomputed = validate_operational_candidate(
                    {"action": resp["decision"]["direction"], "entry_type": resp["decision"]["entry_type"],
                     "confidence": resp["decision"]["confidence"], "scenario": resp["decision"]["scenario"]},
                    req, ti,
                )
                self.assertEqual(resp["decision"], recomputed)

    def test_response_rejects_bad_entry_type_or_entry_price(self):
        base = fixture("response-buy-limit.json")
        for mutate in (
            lambda d: d.pop("entry_price"),
            lambda d: d.update(entry_price=0),
            lambda d: d.update(entry_price=5420.3),
            lambda d: d.update(entry_type="BUY_LIMIT"),
            lambda d: d.update(entry_type="STOP_LIMIT"),
        ):
            resp = copy.deepcopy(base)
            mutate(resp["decision"])
            with self.subTest(decision=resp["decision"]):
                with self.assertRaises(ContractError):
                    self.validate_response(resp)

        with self.assertRaises(ContractError):
            self.validate_response(base, expected_types=["MARKET"])


class DecisionModelRetryAndSchemaTests(unittest.TestCase):
    def run_async(self, awaitable):
        return asyncio.run(awaitable)

    def test_validate_candidate_enforces_entry_type_and_no_price_keys(self):
        good = {"action": "BUY", "entry_type": "LIMIT", "confidence": "medium", "scenario": "Recuo em suporte."}
        self.assertEqual(validate_candidate(good, ["MARKET", "LIMIT"]), good)
        for bad in (
            {k: v for k, v in good.items() if k != "entry_type"},
            {**good, "entry_type": "MARKET"},  # checked against allowed below
            {**good, "entry_price": 5420.0},
            {**good, "entry_type": "BUY_LIMIT"},
        ):
            allowed = ["LIMIT"] if bad.get("entry_type") == "MARKET" else None
            with self.subTest(bad=bad), self.assertRaises(OpenAIApiError) as caught:
                validate_candidate(bad, allowed)
            self.assertEqual(caught.exception.code, "invalid_model_output")

    def test_decide_narrows_schema_and_retries_once_on_disallowed_entry_type(self):
        calls = []

        def respond(request):
            body = json.loads(request.content)
            calls.append(body)
            if len(calls) == 1:
                return httpx.Response(200, json={
                    "model": "test/model",
                    "choices": [{"message": {"content": json.dumps(
                        {"action": "BUY", "entry_type": "MARKET", "confidence": "medium", "scenario": "Entrada."}
                    )}}],
                })
            return httpx.Response(200, json={
                "model": "test/model",
                "choices": [{"message": {"content": json.dumps(
                    {"action": "BUY", "entry_type": "LIMIT", "confidence": "medium", "scenario": "Compra no recuo."}
                )}}],
            })

        client = OpenAIApiClient(lambda: "key", model="test/model", transport=httpx.MockTransport(respond))
        context = {"market": "snapshot", "allowed_entry_types": ["LIMIT", "STOP"]}
        result = self.run_async(client.decide(context))
        self.assertEqual(result["entry_type"], "LIMIT")
        self.assertEqual(len(calls), 2)
        first_schema = calls[0]["response_format"]["json_schema"]["schema"]
        self.assertEqual(first_schema["properties"]["entry_type"]["enum"], ["LIMIT", "STOP"])
        self.assertIn("allowed_entry_types", json.dumps(calls[0]["messages"][1]["content"]))
        self.assertIn("LIMIT", calls[1]["messages"][0]["content"])
        self.assertNotEqual(calls[0]["messages"][0]["content"], calls[1]["messages"][0]["content"])

    def test_decide_persistent_invalid_output_fails_after_two_calls_and_http_error_not_retried_as_format(self):
        calls = []

        def always_bad(request):
            calls.append(request)
            return httpx.Response(200, json={
                "model": "test/model",
                "choices": [{"message": {"content": json.dumps(
                    {"action": "BUY", "entry_type": "STOP", "confidence": "medium", "scenario": "x"}
                )}}],
            })

        client = OpenAIApiClient(lambda: "key", model="test/model", transport=httpx.MockTransport(always_bad))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"allowed_entry_types": ["MARKET"]}))
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertEqual(len(calls), 2)

        http_calls = []

        def fail_500(request):
            http_calls.append(request)
            return httpx.Response(500, text="boom")

        failing = OpenAIApiClient(lambda: "key", model="test/model", transport=httpx.MockTransport(fail_500))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(failing.decide({"allowed_entry_types": ["MARKET"]}))
        self.assertEqual(caught.exception.code, "provider_unavailable")
        self.assertEqual(len(http_calls), 1)
        self.assertEqual(DECISION_SCHEMA["properties"]["entry_type"]["enum"], ["MARKET", "LIMIT", "STOP"])


class FakeEntryProvider:
    model = "test/decision"
    technical_model = "test/technical"
    position_feedback_model = "test/feedback"

    def __init__(self, outcome, review=None):
        self.outcome = outcome
        self.review = review or {
            "action": "HOLD", "confidence": "medium", "scenario": "Manter posição.", "model_id": "test/fb"
        }
        self.calls = []

    async def interpret_technical(self, context):
        self.calls.append(("technical", context))
        return technical_levels(support=5415.0, resistance=5435.0)

    async def decide(self, context):
        self.calls.append(("decision", context))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return {**self.outcome, "model_id": "test/decision"}

    async def review_position(self, context):
        self.calls.append(("review", context))
        return self.review


def coherent_request(allowed_types=None):
    request = market_request(candles=30)
    # Shift candle prices near the snapshot quote (bid 5422.0, ask 5422.5).
    last_close = request["candles"][-1]["close"]
    delta = 5422.0 - last_close
    for candle in request["candles"]:
        for field in ("open", "high", "low", "close"):
            candle[field] = round(candle[field] + delta, 2)
    request["symbol_properties"]["stops_level_points"] = 20
    if allowed_types is not None:
        request["preferences"]["allowed_entry_types"] = list(allowed_types)
    validate_request(request)
    return request


class EntryTypesApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        self.stack = [
            patch.dict("os.environ", {
                "AGENT_DECISION_ENABLED": "true",
                "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
                "AGENT_MACRO_CONTEXT_ENABLED": "false",
                "MARKET_SNAPSHOT_MAX_AGE_SECONDS": "30",
            }),
            patch("backend.main.get_session_factory", return_value=self.factory),
            patch("backend.macro_research.collect_macro_research",
                  side_effect=AssertionError("Macro collection must not run in POST /v1/analyze")),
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

    def test_only_two_http_routes_exist(self):
        paths = sorted({route.path for route in app.routes})
        self.assertEqual(paths, ["/health", "/v1/analyze"])

    def test_default_allowed_types_is_market_only_and_passed_to_decision(self):
        request = coherent_request()
        provider = FakeEntryProvider({"action": "BUY", "entry_type": "MARKET", "confidence": "medium",
                                      "scenario": "Gatilho fresco a mercado."})
        response = self.send(request, provider)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "actionable")
        self.assertEqual(body["decision"]["entry_type"], "MARKET")
        self.assertEqual(body["decision"]["entry_price"], body["decision"]["reference_price"])
        self.assertEqual(provider.calls[1][1]["allowed_entry_types"], ["MARKET"])
        self.assertEqual(provider.calls[1][1]["snapshot"]["preferences"].get("allowed_entry_types"), None)

    def test_actionable_limit_and_stop_for_all_four_types_over_http(self):
        for action, entry_type in (("BUY", "LIMIT"), ("SELL", "LIMIT"), ("BUY", "STOP"), ("SELL", "STOP")):
            with self.subTest(action=action, entry_type=entry_type):
                request = coherent_request(["MARKET", "LIMIT", "STOP"])
                provider = FakeEntryProvider({"action": action, "entry_type": entry_type, "confidence": "high",
                                              "scenario": f"{action} {entry_type} com setup técnico."})
                response = self.send(request, provider)
                self.assertEqual(response.status_code, 200)
                body = response.json()
                validate_response(body, now=datetime.now(timezone.utc),
                                  expected_request_id=request["request_id"],
                                  expected_instrument=request["instrument"],
                                  tick_size=request["symbol_properties"]["tick_size"],
                                  expected_entry_types=request["preferences"]["allowed_entry_types"])
                self.assertEqual(body["status"], "actionable")
                self.assertEqual(body["decision"]["entry_type"], entry_type)
                self.assertEqual(body["decision"]["direction"], action)
                self.assertEqual(body["decision"]["scenario"], f"{action} {entry_type} com setup técnico.")
                self.assertEqual(provider.calls[1][1]["allowed_entry_types"], ["MARKET", "LIMIT", "STOP"])
                record = AnalysisRepository(self.factory).get(request["request_id"])
                self.assertEqual(record["state"], "actionable")
                versions = {item["component"]: item["version"] for item in record["versions"]}
                self.assertEqual(versions.get("decision"), "market-decision-v12")

    def test_model_entry_type_outside_request_allowed_never_becomes_market_order(self):
        request = coherent_request(["LIMIT"])
        provider = FakeEntryProvider({"action": "BUY", "entry_type": "MARKET", "confidence": "high",
                                      "scenario": "Tentativa fora do permitido."})
        response = self.send(request, provider)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "invalid_direction")
        self.assertIsNone(body["decision"])

    def test_pending_trigger_violation_returns_no_signal_without_type_substitution(self):
        request = coherent_request(["LIMIT"])
        request["symbol_properties"]["stops_level_points"] = 2000  # SL/TP 10 points < min_dist 20
        validate_request(request)
        provider = FakeEntryProvider({"action": "BUY", "entry_type": "LIMIT", "confidence": "high",
                                      "scenario": "Compra limit."})
        response = self.send(request, provider)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "no_signal")
        self.assertEqual(body["reason_code"], "stop_level_violation")

    def test_http_422_for_invalid_allowed_entry_types_without_calling_models(self):
        for bad in ([], ["LIMIT", "LIMIT"], ["BUY_LIMIT"]):
            with self.subTest(bad=bad):
                request = coherent_request()
                request["preferences"]["allowed_entry_types"] = bad
                provider = FakeEntryProvider({"action": "BUY", "entry_type": "LIMIT", "confidence": "low", "scenario": "x"})
                response = self.send(request, provider)
                self.assertEqual(response.status_code, 422)
                body = response.json()
                self.assertEqual(body["message_type"], "error")
                self.assertEqual(body["error"]["code"], "invalid_request")
                self.assertEqual(provider.calls, [])

    def test_position_feedback_ignores_allowed_entry_types(self):
        request = market_request(candles=30)
        end = datetime.fromisoformat(request["sent_at"].replace("Z", "+00:00"))
        request["position_feedback"] = {
            "position_id": "582134967", "direction": "BUY", "volume": 1.0, "entry_price": 5400.0,
            "stop_loss": 5390.0, "take_profit": 5420.0, "opened_at": stamp(end - timedelta(minutes=10)),
            "unrealized_profit": 22.5, "daily_realized_points": 0.0,
        }
        request["preferences"]["allowed_entry_types"] = ["LIMIT"]
        validate_request(request)
        provider = FakeEntryProvider({"action": "BUY", "entry_type": "LIMIT", "confidence": "high", "scenario": "x"})
        response = self.send(request, provider)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "position_feedback")
        self.assertEqual(body["position_feedback"]["action"], "HOLD")
        self.assertIsNone(body["decision"])
        self.assertNotIn("decision", [name for name, _ in provider.calls])


class GeneratorEntryTypesTests(unittest.TestCase):
    def test_make_snapshot_allowed_entry_types_and_default(self):
        default_body = make_snapshot("WDO", "WDOZ26", 5422.0, 5422.5)
        self.assertNotIn("allowed_entry_types", default_body["preferences"])
        body = make_snapshot("WDO", "WDOZ26", 5422.0, 5422.5, allowed_entry_types="limit,stop")
        self.assertEqual(body["preferences"]["allowed_entry_types"], ["LIMIT", "STOP"])
        validate_request(body)
        body2 = make_snapshot("WDO", "WDOZ26", 5422.0, 5422.5, allowed_entry_types=["MARKET", "LIMIT"])
        self.assertEqual(body2["preferences"]["allowed_entry_types"], ["MARKET", "LIMIT"])
        again_default = make_snapshot("WDO", "WDOZ26", 5422.0, 5422.5)
        self.assertNotIn("allowed_entry_types", again_default["preferences"])

    def test_parse_entry_types_rejects_invalid_values(self):
        for value in ("", "LIMIT,MARKET,LIMIT", "STOP_LIMIT", "BUY_LIMIT", "LIMIT,,STOP"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_entry_types(value)

    def test_generate_test_request_cli_with_entry_types(self):
        proc = subprocess.run(
            [sys.executable, "-m", "backend", "generate-test-request",
             "--instrument", "WDO", "--broker-symbol", "WDOZ26",
             "--bid", "5422.0", "--ask", "5422.5", "--entry-types", "LIMIT,STOP"],
            cwd=str(ROOT), capture_output=True, text=True, check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["preferences"]["allowed_entry_types"], ["LIMIT", "STOP"])
        self.assertEqual(payload["message_type"], "market_snapshot")
        validate_request(payload)


if __name__ == "__main__":
    unittest.main()
