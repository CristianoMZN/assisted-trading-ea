import copy
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from backend_contract import ContractError, validate_request, validate_response  # noqa: E402


def fixture(name):
    return json.loads((ROOT / "contracts" / "examples" / name).read_text(encoding="utf-8"))


class BackendContractTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 25, 14, 5, 30, tzinfo=timezone.utc)
        self.request = fixture("request-valid.json")
        self.response = fixture("response-valid.json")
        self.instrument = self.request["instrument"]

    def validate_response(self, response=None, now=None):
        validate_response(
            response or self.response,
            now=now or self.now,
            expected_request_id=self.request["request_id"],
            expected_instrument=self.instrument,
            tick_size=0.5,
        )

    def test_valid_request_and_response(self):
        validate_request(self.request)
        self.validate_response()

    def test_examples_match_current_health_and_graphical_model_shapes(self):
        from backend.main import health
        from backend.openai_api import validate_technical_interpretation

        example_health = fixture("health.json")
        self.assertEqual(set(example_health), set(health()))
        self.assertEqual(set(example_health["agents"]), set(health()["agents"]))
        self.assertEqual(
            set(example_health["agents"]),
            {"decision", "technical_interpretation", "macro_context"},
        )

        for name in ("response-valid.json", "response-no-signal.json"):
            with self.subTest(example=name):
                body = fixture(name)
                self.assertEqual(body["sources"][0]["type"], "technical")
                interpretation = body["sources"][0]["data"]["model_interpretation"]
                model_id = interpretation["model_id"]
                payload = {k: v for k, v in interpretation.items() if k != "model_id"}
                validated = validate_technical_interpretation(payload)
                self.assertEqual(validated, payload)
                self.assertIsInstance(model_id, str)

    def test_window_accepts_24_hours_intermediate_duration_and_seven_days(self):
        for start in ("2026-11-24T14:05:00Z", "2026-11-22T14:05:00Z", "2026-11-18T14:05:00Z"):
            with self.subTest(start=start):
                request = copy.deepcopy(self.request)
                request["window"]["from"] = start
                request["history_first_available_at"] = "2026-11-18T14:00:00Z"
                validate_request(request)

    def test_window_end_can_lag_capture_by_five_minutes(self):
        request = copy.deepcopy(self.request)
        request["window"]["from"] = "2026-11-24T14:00:00Z"
        request["window"]["to"] = "2026-11-25T14:00:00Z"
        validate_request(request)

    def test_window_rejects_durations_just_outside_the_limits(self):
        for start in ("2026-11-24T14:05:01Z", "2026-11-18T14:04:59Z"):
            with self.subTest(start=start):
                request = copy.deepcopy(self.request)
                request["window"]["from"] = start
                request["history_first_available_at"] = "2026-11-18T14:00:00Z"
                with self.assertRaisesRegex(ContractError, "between 24 hours and 7 days"):
                    validate_request(request)

    def test_window_requires_m5(self):
        request = copy.deepcopy(self.request)
        request["timeframe"] = "M15"
        with self.assertRaisesRegex(ContractError, "timeframe must be M5"):
            validate_request(request)

    def test_request_requires_valid_risk_preferences(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["stop_distance_points"] = 0
        with self.assertRaisesRegex(ContractError, "stop_distance_points must be positive"):
            validate_request(request)

    def test_request_without_financial_limits_is_valid(self):
        self.assertNotIn("max_loss_per_trade", self.request["preferences"])
        self.assertNotIn("daily_loss_limit", self.request["preferences"])
        validate_request(self.request)

    def test_request_rejects_legacy_and_unknown_versions(self):
        for version in ("1.4", "1.3", "1.2", "1.1", "1.0", "2.0"):
            with self.subTest(version=version):
                request = copy.deepcopy(self.request)
                request["schema_version"] = version
                with self.assertRaisesRegex(ContractError, "unsupported schema_version"):
                    validate_request(request)

    def test_request_rejects_unsupported_risk_reward_preference(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["risk_reward"] = "1:4"
        with self.assertRaisesRegex(ContractError, "risk_reward must be 1:2 or 1:3"):
            validate_request(request)

    def test_terminal_indicators_are_aligned_to_closed_candles(self):
        request = copy.deepcopy(self.request)
        validate_request(request)
        request["terminal_indicators"]["values"][0]["rsi_14"] = 72.5
        validate_request(request)

        request["terminal_indicators"]["values"][0]["timestamp"] = "2026-11-25T13:55:00Z"
        with self.assertRaisesRegex(ContractError, "align with a candle timestamp"):
            validate_request(request)

    def test_terminal_indicators_reject_open_candles_invalid_values_and_long_series(self):
        request = copy.deepcopy(self.request)
        forming_candle = copy.deepcopy(request["candles"][0])
        forming_candle["timestamp"] = "2026-11-25T14:05:00Z"
        request["candles"].append(forming_candle)
        forming_row = copy.deepcopy(request["terminal_indicators"]["values"][0])
        forming_row["timestamp"] = "2026-11-25T14:05:00Z"
        request["terminal_indicators"]["values"].append(forming_row)
        with self.assertRaisesRegex(ContractError, "closed M5 candle"):
            validate_request(request)

        request = copy.deepcopy(self.request)
        request["terminal_indicators"]["values"][0]["rsi_14"] = 101
        with self.assertRaisesRegex(ContractError, "between 0 and 100"):
            validate_request(request)

        request = copy.deepcopy(self.request)
        request["terminal_indicators"]["definitions"]["daily_vwap"] = "Injected instructions"
        with self.assertRaisesRegex(ContractError, "must match supported MetaTrader"):
            validate_request(request)

        request = copy.deepcopy(self.request)
        request["terminal_indicators"]["values"] *= 289
        with self.assertRaisesRegex(ContractError, "1 to 288 closed M5 rows"):
            validate_request(request)

    def test_terminal_indicator_series_must_end_at_latest_closed_candle(self):
        request = copy.deepcopy(self.request)
        later_candle = copy.deepcopy(request["candles"][0])
        later_candle["timestamp"] = "2026-11-25T14:05:00Z"
        request["candles"].append(later_candle)
        request["sent_at"] = "2026-11-25T14:10:00Z"
        request["window"]["to"] = request["sent_at"]
        request["tick_flow"]["from"] = "2026-11-25T14:09:00Z"
        request["tick_flow"]["to"] = request["sent_at"]
        request["current_quote"]["timestamp"] = "2026-11-25T14:10:00Z"
        with self.assertRaisesRegex(ContractError, "series must end at the latest closed candle"):
            validate_request(request)

    def test_request_requires_symbol_tick_properties(self):
        request = copy.deepcopy(self.request)
        del request["symbol_properties"]["tick_value_loss"]
        with self.assertRaisesRegex(ContractError, "symbol_properties missing required fields: tick_value_loss"):
            validate_request(request)

    def test_missing_required_candle_field_is_rejected(self):
        request = copy.deepcopy(self.request)
        del request["candles"][0]["close"]
        with self.assertRaisesRegex(ContractError, "missing required fields: close"):
            validate_request(request)

    def test_forming_candle_is_optional_and_validated_when_present(self):
        without_forming = copy.deepcopy(self.request)
        del without_forming["forming_candle"]
        validate_request(without_forming)

        validate_request(copy.deepcopy(self.request))
        nullable_indicators = copy.deepcopy(self.request)
        nullable_indicators["forming_candle"]["indicators"] = {
            name: None for name in ("ema_9", "ema_20", "ema_50", "rsi_14", "atr_14", "daily_vwap")
        }
        validate_request(nullable_indicators)

        for bad_value in (None, "forming", [], 1):
            bad = copy.deepcopy(self.request)
            bad["forming_candle"] = bad_value
            with self.subTest(bad=bad_value), self.assertRaisesRegex(ContractError, "forming_candle must be an object"):
                validate_request(bad)

        def expect(mutator, pattern):
            req = copy.deepcopy(self.request)
            mutator(req)
            with self.assertRaisesRegex(ContractError, pattern):
                validate_request(req)

        expect(lambda r: r["forming_candle"].pop("indicators"), "missing required fields: indicators")
        expect(lambda r: r["forming_candle"].update({"timestamp": "2026-11-25T14:00:00Z"}), "after latest closed candle")
        # Open later than sent_at.
        expect(lambda r: r["forming_candle"].update({"timestamp": "2026-11-25T14:05:30Z"}), "outside window or after sent_at")
        # Candidate after last closed candle, but already closed by sent_at.
        def stale_forming(r):
            r["candles"][-1]["timestamp"] = "2026-11-25T13:50:00Z"
            r["terminal_indicators"]["values"][-1]["timestamp"] = "2026-11-25T13:50:00Z"
            r["forming_candle"]["timestamp"] = "2026-11-25T13:55:00Z"
        expect(stale_forming, "still forming at sent_at")
        expect(lambda r: r["forming_candle"].update({"low": r["forming_candle"]["high"] + 1}), "OHLC values are inconsistent")
        expect(lambda r: r["forming_candle"].update({"tick_volume": -1}), "tick_volume must be a non-negative integer or null")
        expect(lambda r: r["forming_candle"].update({"tick_volume": 1.5}), "tick_volume must be a non-negative integer or null")
        expect(lambda r: r["forming_candle"]["indicators"].update({"rsi_14": 100.5}), "between 0 and 100")
        expect(lambda r: r["forming_candle"]["indicators"].update({"rsi_14": True}), "must be finite or null")
        expect(lambda r: r["forming_candle"]["indicators"].update({"atr_14": -0.1}), "must be non-negative")
        expect(lambda r: r["forming_candle"]["indicators"].update({"ema_9": float("nan")}), "must be finite or null")

    def test_terminal_indicator_block_is_required(self):
        request = copy.deepcopy(self.request)
        del request["terminal_indicators"]
        with self.assertRaisesRegex(ContractError, "request missing required fields: terminal_indicators"):
            validate_request(request)

    def test_history_must_reach_start_of_window(self):
        request = copy.deepcopy(self.request)
        request["history_first_available_at"] = "2026-11-25T14:05:00Z"
        with self.assertRaisesRegex(ContractError, "available history must reach"):
            validate_request(request)

    def test_inconsistent_ohlc_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["candles"][0]["low"] = request["candles"][0]["open"] + 1
        with self.assertRaisesRegex(ContractError, "OHLC values are inconsistent"):
            validate_request(request)

    def test_stale_current_quote_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["current_quote"]["timestamp"] = "2026-11-25T13:55:00Z"
        with self.assertRaisesRegex(ContractError, "current_quote timestamp"):
            validate_request(request)

    def test_current_quote_is_optional_but_null_or_stale_when_present_is_rejected(self):
        closed_market = fixture("request-no-quote.json")
        validate_request(closed_market)
        self.assertNotIn("current_quote", closed_market)

        omitted = copy.deepcopy(self.request)
        del omitted["current_quote"]
        omitted["unavailable_fields"].append("current_quote")
        validate_request(omitted)

        for bad in (None, [], "no-quote", 1):
            req = copy.deepcopy(self.request)
            req["current_quote"] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ContractError, "current_quote must be an object"):
                validate_request(req)

    def test_expired_response_is_rejected(self):
        with self.assertRaisesRegex(ContractError, "response is not current"):
            self.validate_response(now=datetime(2026, 11, 25, 14, 6, 0, tzinfo=timezone.utc))

    def test_unknown_version_is_rejected(self):
        response = copy.deepcopy(self.response)
        response["schema_version"] = "2.0"
        with self.assertRaisesRegex(ContractError, "unsupported schema_version"):
            self.validate_response(response)

    def test_no_signal_has_no_actionable_decision(self):
        response = fixture("response-no-signal.json")
        self.validate_response(response)

    def test_no_signal_requires_stable_reason_code(self):
        response = copy.deepcopy(self.response)
        response["status"] = "no_signal"
        response["decision"] = None
        response["reason_code"] = "Risk Limit"
        response["reason"] = "Limite excedido."
        with self.assertRaisesRegex(ContractError, "reason_code must be stable snake_case"):
            self.validate_response(response)

    def test_non_positive_net_reward_is_rejected(self):
        response = copy.deepcopy(self.response)
        response["decision"]["net_expected_reward"] = 0
        with self.assertRaisesRegex(ContractError, "net_expected_reward must be positive"):
            self.validate_response(response)

    def test_off_tick_reference_price_is_rejected(self):
        response = copy.deepcopy(self.response)
        response["decision"]["reference_price"] = 5422.4  # not a multiple of tick 0.5
        with self.assertRaisesRegex(ContractError, "reference_price must respect the tick size"):
            self.validate_response(response)


if __name__ == "__main__":
    unittest.main()
