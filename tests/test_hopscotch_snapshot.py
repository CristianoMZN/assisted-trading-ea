import unittest
import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.macro_repository import MacroRepository
from backend.main import analyze
from scripts.backend_contract import validate_request, validate_response
from scripts.hopscotch_snapshot import make_snapshot
from tests.test_analysis_api import FakeProvider


class HopscotchSnapshotTests(unittest.TestCase):
    def test_both_instruments_generate_current_contract_14_requests(self):
        for instrument, symbol, bid, ask in (("WDO", "WDOZ26", 5422.0, 5422.5), ("WIN", "WINZ26", 130000, 130005)):
            with self.subTest(instrument=instrument):
                body = make_snapshot(instrument, symbol, bid, ask)
                validate_request(body)
                sent = datetime.fromisoformat(body["sent_at"].replace("Z", "+00:00"))
                self.assertLess((datetime.now(timezone.utc) - sent).total_seconds(), 2)
                self.assertEqual(len(body["candles"]), 288)
                self.assertEqual(body["window"]["to"], body["sent_at"])
                self.assertNotIn("max_loss_per_trade", body["preferences"])
                self.assertNotIn("daily_loss_limit", body["preferences"])

    def test_window_minutes_can_reach_seven_days_in_five_minute_steps(self):
        for minutes, count in ((1440, 288), (1445, 289), (10080, 2016)):
            with self.subTest(minutes=minutes):
                body = make_snapshot("WDO", "WDOZ26", 5422.0, 5422.5, minutes)
                validate_request(body)
                self.assertEqual(body["timeframe"], "M5")
                self.assertEqual(len(body["candles"]), count)

    def test_window_minutes_rejects_out_of_range_or_off_step_values(self):
        for minutes in (1435, 1441, 10085):
            with self.subTest(minutes=minutes):
                with self.assertRaisesRegex(ValueError, "between 24 hours and 7 days"):
                    make_snapshot("WDO", "WDOZ26", 5422.0, 5422.5, minutes)

    def test_generated_post_keeps_contract_14_for_both_instruments(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        factory = sessionmaker(engine, expire_on_commit=False)
        try:
            for instrument, symbol, bid, ask in (("WDO", "WDOZ26", 5422.0, 5422.5), ("WIN", "WINZ26", 130000, 130005)):
                with self.subTest(instrument=instrument):
                    now = datetime.now(timezone.utc)
                    MacroRepository(factory).save_success(instrument, {
                        "status": "no_relevant_news", "summary": "Nada relevante.",
                        "assessment": {
                            "bias": "unclear", "confidence": "low", "horizon": "intraday", "attention": "low",
                            "rationale": "Sem fato material.", "invalidators": "Dado surpresa.",
                        },
                        "drivers": [], "events": [], "sources": [], "model_id": "test/macro",
                    }, as_of=now, completed_at=now,
                        prompt_version=f"macroeconomic-analysis-{instrument.lower()}-v1",
                        research={"searches": 2, "fetches": 1, "turns": 1, "executed": True})
                    body = make_snapshot(instrument, symbol, bid, ask)
                    provider = FakeProvider({"action": "NO_SIGNAL", "confidence": "low",
                                             "scenario": "Sem sinal.", "model_id": "test/decision"})
                    with patch.dict("os.environ", {"AGENT_MACRO_CONTEXT_ENABLED": "true"}), \
                         patch("backend.main.get_session_factory", return_value=factory), \
                         patch("backend.main.OpenAIApiClient", return_value=provider):
                        response = asyncio.run(analyze(body))
                    result = json.loads(response.body)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("macroeconomic_news", [source["type"] for source in result["sources"]])
                    validate_response(result, now=datetime.now(timezone.utc), expected_request_id=body["request_id"],
                                      expected_instrument=body["instrument"], tick_size=body["symbol_properties"]["tick_size"])
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
