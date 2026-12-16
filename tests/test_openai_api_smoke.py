"""Opt in: OPENAI_API_SMOKE=1 OPENAI_MODEL_TECHNICAL_INTERPRETATION=<free model>
with OPENAI_API_KEY set locally, then run this module with unittest.
This sends synthetic market data to the configured OpenAI-compatible provider
and may fail if the provider is unavailable.
"""

import asyncio
import os
import unittest

from backend.openai_api import OpenAIApiClient
from backend.technical import calculate_indicators
from tests.test_analysis_api import market_request


@unittest.skipUnless(os.environ.get("OPENAI_API_SMOKE") == "1", "Provider smoke test is opt-in")
class OpenAIApiSmokeTests(unittest.TestCase):
    def test_technical_interpretation_structured_output(self):
        key = os.environ.get("OPENAI_API_KEY")
        model = os.environ.get("OPENAI_MODEL_TECHNICAL_INTERPRETATION")
        self.assertTrue(key and model, "Set the local API key and the configured free technical model")
        request = market_request()
        client = OpenAIApiClient(lambda: key, technical_model=model)
        result = None
        try:
            result = asyncio.run(client.interpret_technical({
                "snapshot": request, "indicators": calculate_indicators(request), "evidence": [],
            }))
        except Exception:
            pass
        self.assertIsNotNone(result, "Provider smoke inference failed; provider details suppressed to protect credentials")
        self.assertIn(result.get("trend"), ("bullish", "bearish", "sideways", "unclear"))
        self.assertIn(result.get("momentum"), ("positive", "negative", "mixed", "unclear"))
        self.assertTrue(isinstance(result.get("summary"), str) and result["summary"].strip())
        self.assertEqual(result.get("model_id"), model)
