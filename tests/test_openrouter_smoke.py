"""Opt in: OPENROUTER_SMOKE=1 OPENROUTER_MODEL_TECHNICAL_INTERPRETATION=<free model>
with OPENROUTER_API_KEY set locally, then run this module with unittest.
This sends synthetic market data to OpenRouter and may fail if the provider is unavailable.
"""

import asyncio
import os
import unittest

from backend.openrouter import OpenRouterClient
from backend.technical import calculate_indicators
from tests.test_analysis_api import market_request


@unittest.skipUnless(os.environ.get("OPENROUTER_SMOKE") == "1", "OpenRouter smoke test is opt-in")
class OpenRouterSmokeTests(unittest.TestCase):
    def test_technical_interpretation_structured_output(self):
        key = os.environ.get("OPENROUTER_API_KEY")
        model = os.environ.get("OPENROUTER_MODEL_TECHNICAL_INTERPRETATION")
        self.assertTrue(key and model, "Set the local API key and the configured free technical model")
        request = market_request()
        client = OpenRouterClient(lambda: key, technical_model=model)
        result = None
        try:
            result = asyncio.run(client.interpret_technical({
                "snapshot": request, "indicators": calculate_indicators(request), "evidence": [],
            }))
        except Exception:
            pass
        self.assertIsNotNone(result, "OpenRouter smoke inference failed; provider details suppressed to protect credentials")
        self.assertIn(result.get("trend"), ("bullish", "bearish", "sideways", "unclear"))
        self.assertIn(result.get("momentum"), ("positive", "negative", "mixed", "unclear"))
        self.assertTrue(isinstance(result.get("summary"), str) and result["summary"].strip())
        self.assertEqual(result.get("model_id"), model)
