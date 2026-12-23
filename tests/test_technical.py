import unittest

from backend.prompts import PROMPT_VERSIONS, load_prompt, version_records
from backend.technical import calculate_indicators


def candles(count=25, *, missing_close_at=None):
    rows = []
    for index in range(count):
        close = 100.0 + index
        row = {
            "timestamp": f"2026-11-25T{index % 24:02d}:00:00Z",
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
        }
        if index == missing_close_at:
            del row["close"]
        rows.append(row)
    return rows


class TechnicalAnalysisTests(unittest.TestCase):
    def test_indicators_are_deterministic_and_versioned(self):
        snapshot = {"candles": candles()}
        first = calculate_indicators(snapshot)
        second = calculate_indicators(snapshot)
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "ready")
        self.assertEqual(first["version"], "technical-indicators-v2")
        self.assertEqual(first["periods"], {"sma_fast": 5, "sma_slow": 20, "rsi": 14, "atr": 14})
        self.assertEqual(first["interpretation"]["trend"], "uptrend")

    def test_insufficient_candles_are_reported_without_inference(self):
        result = calculate_indicators({"candles": candles(4)})
        self.assertEqual(result["status"], "insufficient")
        self.assertIn("at_least_5_candles", result["missing"])

    def test_one_hour_of_m5_candles_provides_partial_indicators(self):
        result = calculate_indicators({"candles": candles(12)})
        self.assertEqual(result["status"], "partial")
        self.assertIsNotNone(result["values"]["sma_5"])
        self.assertIsNone(result["values"]["sma_20"])
        self.assertIsNone(result["values"]["rsi_14"])
        self.assertIsNone(result["values"]["atr_14"])
        self.assertEqual(result["missing"], ["sma_20", "rsi_14", "atr_14"])
        self.assertEqual(result["interpretation"], {"trend": "unclear", "momentum": "unclear"})

    def test_missing_ohlc_field_is_reported(self):
        result = calculate_indicators({"candles": candles(missing_close_at=3)})
        self.assertEqual(result["missing"], ["candles[3].close"])

    def test_indicator_period_boundaries(self):
        for count, status, has_rsi in ((5, "partial", False), (14, "partial", False),
                                       (15, "partial", True), (20, "ready", True)):
            with self.subTest(count=count):
                result = calculate_indicators({"candles": candles(count)})
                self.assertEqual(result["status"], status)
                self.assertEqual(result["values"]["rsi_14"] is not None, has_rsi)
                self.assertEqual(result["values"]["sma_20"] is not None, count >= 20)

    def test_invalid_numeric_and_ohlc_values_are_rejected(self):
        for value in (True, float("nan"), float("inf")):
            with self.subTest(value=value):
                rows = candles()
                rows[0]["close"] = value
                self.assertEqual(calculate_indicators({"candles": rows})["missing"], ["candles[0].close"])
        rows = candles()
        rows[0]["low"] = rows[0]["high"] + 1
        self.assertEqual(calculate_indicators({"candles": rows})["missing"], ["candles[0].consistent_ohlc"])

    def test_prompts_have_stable_versions(self):
        from backend.prompts import MACRO_ANALYSIS_PROMPT_VERSIONS, prompt_version
        for instrument in ("WIN", "WDO"):
            version = MACRO_ANALYSIS_PROMPT_VERSIONS[instrument]
            self.assertIn(version, load_prompt("macro_analysis", instrument=instrument))
            self.assertEqual(prompt_version("macro_analysis", instrument=instrument), version)
        self.assertEqual(MACRO_ANALYSIS_PROMPT_VERSIONS["WIN"], "macroeconomic-analysis-win-v1")
        self.assertEqual(MACRO_ANALYSIS_PROMPT_VERSIONS["WDO"], "macroeconomic-analysis-wdo-v1")
        self.assertIn(PROMPT_VERSIONS["decision"], load_prompt("decision"))
        self.assertIn(PROMPT_VERSIONS["technical_interpretation"], load_prompt("technical_interpretation"))
        self.assertEqual(PROMPT_VERSIONS["technical_interpretation"], "technical-interpretation-v7")
        self.assertEqual(PROMPT_VERSIONS["position_feedback"], "position-feedback-v1")
        self.assertEqual(prompt_version("position_feedback"), "position-feedback-v1")
        self.assertIn(PROMPT_VERSIONS["position_feedback"], load_prompt("position_feedback"))
        self.assertEqual(len(version_records()), 5)
        self.assertIn({"component": "technical_indicators", "version": "technical-indicators-v2"}, version_records())
        self.assertIn({"component": "position_feedback", "version": "position-feedback-v1"}, version_records())


if __name__ == "__main__":
    unittest.main()
