import copy
import json
import unittest
from pathlib import Path

from backend.risk import RiskValidationError, validate_operational_candidate


class DeterministicRiskTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.request = json.loads((root / "contracts/examples/request-valid.json").read_text())
        self.candidate = {
            "action": "BUY",
            "confidence": "medium",
            "scenario": "Test candidate.",
        }

    def assert_reason(self, expected, *, candidate=None, request=None):
        with self.assertRaises(RiskValidationError) as caught:
            validate_operational_candidate(candidate or self.candidate, request or self.request)
        self.assertEqual(caught.exception.reason_code, expected)

    def test_valid_candidate_returns_direction_and_estimates(self):
        result = validate_operational_candidate(self.candidate, self.request)
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["entry_type"], "MARKET")
        self.assertEqual(result["reference_price"], 5422.5)  # ask of the snapshot quote
        self.assertEqual(result["risk_reward"], "1:2")
        # stop_distance 10 points at tick 0.5 -> effective 10.0 points = 20 ticks;
        # gross loss 20 * 0.5 = 10 + cost 1.5 = 11.5
        self.assertAlmostEqual(result["estimated_loss"], 11.5)
        # reward 20 points = 40 ticks * 0.5 = 20 - cost 1.5 = 18.5
        self.assertAlmostEqual(result["net_expected_reward"], 18.5)
        self.assertNotIn("stop_loss", result)
        self.assertNotIn("take_profit", result)

    def test_invalid_direction_is_rejected(self):
        candidate = dict(self.candidate, action="HOLD")
        self.assert_reason("invalid_direction", candidate=candidate)

    def test_sell_uses_bid_as_reference(self):
        candidate = dict(self.candidate, action="SELL")
        result = validate_operational_candidate(candidate, self.request)
        self.assertEqual(result["reference_price"], 5422.0)  # bid of the snapshot quote

    def test_missing_stop_distance_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["preferences"].pop("stop_distance_points")
        self.assert_reason("risk_limit_unconfigured", request=request)

    def test_non_positive_stop_distance_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["stop_distance_points"] = 0
        self.assert_reason("risk_limit_unconfigured", request=request)

    def test_invalid_risk_reward_preference_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["risk_reward"] = "1:4"
        self.assert_reason("risk_limit_unconfigured", request=request)

    def test_off_tick_reference_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["current_quote"]["ask"] = 5422.4  # not a multiple of tick 0.5
        self.assert_reason("off_tick", request=request)

    def test_broker_stop_level_is_enforced(self):
        request = copy.deepcopy(self.request)
        # stops_level_points * point must exceed the effective distance of 10 points
        request["symbol_properties"]["stops_level_points"] = 1001  # 10.01 > 10.0
        self.assert_reason("stop_level_violation", request=request)

    def test_broker_stop_level_still_uses_symbol_point(self):
        request = copy.deepcopy(self.request)
        request["symbol_properties"]["point"] = 0.001
        request["symbol_properties"]["stops_level_points"] = 10001  # 10.001 > 10.0
        self.assert_reason("stop_level_violation", request=request)

    def test_stop_distance_is_in_market_points_independent_of_broker_point(self):
        request = copy.deepcopy(self.request)
        request["symbol_properties"]["point"] = 0.001
        result = validate_operational_candidate(self.candidate, request)
        # 10 market points at tick 0.5 -> 20 ticks of value 0.5 -> gross loss 10 + cost 1.5
        self.assertAlmostEqual(result["estimated_loss"], 11.5)

    def test_stop_distance_is_floored_to_whole_ticks(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["stop_distance_points"] = 10.3
        result = validate_operational_candidate(self.candidate, request)
        # 10.3 points at tick 0.5 -> 20 ticks -> effective 10.0 points (risk never exceeded)
        self.assertAlmostEqual(result["estimated_loss"], 11.5)

    def test_stop_distance_below_one_tick_uses_one_tick(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["stop_distance_points"] = 0.1  # below tick 0.5
        request["preferences"]["round_trip_cost_per_contract"] = 0.0
        result = validate_operational_candidate(self.candidate, request)
        # effective = 1 tick = 0.5 points -> gross loss 0.5 (cost 0 keeps the
        # net-reward rule from masking the flooring behaviour under test)
        self.assertAlmostEqual(result["estimated_loss"], 0.5)
        self.assertAlmostEqual(result["net_expected_reward"], 1.0)

    def test_reward_scales_with_configured_ratio(self):
        for ratio, multiple in (("1:2", 2), ("1:3", 3)):
            with self.subTest(ratio=ratio):
                request = copy.deepcopy(self.request)
                request["preferences"]["risk_reward"] = ratio
                result = validate_operational_candidate(self.candidate, request)
                expected = multiple * 10 / 0.5 * 0.5 * 1 - 1.5
                self.assertAlmostEqual(result["net_expected_reward"], expected)

    def test_non_positive_derived_target_is_rejected(self):
        request = copy.deepcopy(self.request)
        request["current_quote"]["bid"] = 1.0
        request["current_quote"]["ask"] = 1.0
        candidate = dict(self.candidate, action="SELL")
        self.assert_reason("invalid_prices", candidate=candidate, request=request)

    def test_net_return_must_remain_positive_after_cost(self):
        request = copy.deepcopy(self.request)
        request["preferences"]["round_trip_cost_per_contract"] = 20.0  # equals the gross reward
        self.assert_reason("net_return_non_positive", request=request)


if __name__ == "__main__":
    unittest.main()
