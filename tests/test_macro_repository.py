import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from backend.database import Base, make_engine
from backend.macro_repository import MacroRepository


NOW = datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc)


def result(status="available"):
    return {
        "status": status, "summary": "Pesquisa concluída.",
        "items": [{"title": "Fato", "url": "https://www.bcb.gov.br/fato", "published_at": None,
                   "confirmation": "official_confirmation", "relevance": "high",
                   "instrument_effect": "unclear", "fact_summary": "Fato confirmado.",
                   "transmission_channel": "Expectativas de juros."}] if status == "available" else [],
        "model_id": "test/model",
    }


def report_result(status="available"):
    """Return a valid structured macroeconomic report (v8)."""
    available = status == "available"
    return {
        "status": status, "summary": "Relatório macro concluído.",
        "assessment": {
            "bias": "supports_upside" if available else "unclear",
            "confidence": "medium" if available else "low",
            "horizon": "intraday", "attention": "medium" if available else "low",
            "rationale": "Juros externos sustentam o lado comprador." if available else "Sem fato material.",
            "invalidators": "Copia de juros divergente.",
        },
        "drivers": [{"factor": "fed_policy", "direction": "supports_upside",
                     "detail": "Corte de juros estrutural.", "channel": "Juros dos EUA pressionam o dólar.",
                     "relevance": "high"}] if available else [],
        "events": [{"name": "Payroll", "time_brl": "2026-11-26T10:00:00-03:00", "state": "upcoming",
                    "impact": "mixed", "expectation_vs_result": ""}] if available else [],
        "sources": [{"title": "Comunicado do Federal Reserve", "url": "https://www.federalreserve.gov/fato",
                     "published_at": None, "confirmation": "official_confirmation",
                     "relevance": "high", "direction": "supports_upside", "impact": "high",
                     "channel": "Juros dos EUA sustentam o dólar global."}] if available else [],
        "model_id": "test/model",
    }


class MacroRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.engine = make_engine(f"sqlite:///{self.tempdir.name}/macro.db")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        self.repo = MacroRepository(self.factory)

    def tearDown(self):
        self.engine.dispose()
        self.tempdir.cleanup()

    def save(self, instrument="WDO", status="available", completed=NOW):
        return self.repo.save_success(
            instrument, result(status), rss_evidence=[{"status": "empty", "source": "example.org"}],
            as_of=completed - timedelta(seconds=3), completed_at=completed,
            prompt_version="macro-v1",
        )

    def save_report(self, instrument="WDO", status="available", completed=NOW, research="default"):
        return self.repo.save_success(
            instrument, report_result(status), rss_evidence=[], as_of=completed,
            completed_at=completed, prompt_version="macro-v8",
            research={"searches": 2, "fetches": 1, "executed": True} if research == "default" else research,
        )

    def test_success_no_news_failure_expiry_and_instrument_isolation(self):
        first = self.save()
        self.assertEqual(self.repo.latest_usable("WDO", now=NOW)["id"], first)
        self.assertIsNone(self.repo.latest_usable("WIN", now=NOW))
        self.repo.save_failure("WDO", as_of=NOW, completed_at=NOW + timedelta(minutes=1), error_code="provider_timeout")
        self.assertEqual(self.repo.latest_usable("WDO", now=NOW + timedelta(minutes=2))["id"], first)
        second = self.save(status="no_relevant_news", completed=NOW + timedelta(minutes=3))
        self.assertEqual(self.repo.latest_usable("WDO", now=NOW + timedelta(minutes=4))["id"], second)
        self.assertEqual(self.repo.latest_usable("WDO", now=NOW + timedelta(minutes=4))["items"], [])
        self.assertIsNone(self.repo.latest_usable("WDO", now=NOW + timedelta(minutes=94)))

    def test_invalid_result_does_not_write_partial_context(self):
        with self.assertRaises(ValueError):
            self.repo.save_success("WIN", {**result(), "items": []}, rss_evidence=[], as_of=NOW, completed_at=NOW, prompt_version="macro-v1")
        self.assertIsNone(self.repo.latest_usable("WIN", now=NOW))

    def test_context_exceeding_page_fetch_budget_is_not_usable(self):
        record_id = self.save()
        with self.factory() as session:
            from backend.models import MacroExecution
            record = session.get(MacroExecution, record_id)
            record.items = record.items * 5
            session.commit()
        self.assertIsNone(self.repo.latest_usable("WDO", now=NOW))

    def test_structured_report_is_stored_and_read_back(self):
        record_id = self.save_report("WDO")
        cached = self.repo.latest_report("WDO", now=NOW)
        self.assertEqual(cached["id"], record_id)
        self.assertEqual(cached["status"], "available")
        self.assertEqual(cached["report"]["assessment"]["bias"], "supports_upside")
        self.assertEqual(cached["report_version"] if "report_version" in cached else cached["prompt_version"], "macro-v8")
        self.assertFalse(cached["stale"])
        self.assertEqual(cached["age_minutes"], 0)
        self.assertEqual(cached["model_id"], "test/model")
        self.assertEqual(cached["prompt_version"], "macro-v8")

    def test_stored_timestamps_use_the_utc_suffix_the_terminal_parses(self):
        self.save_report("WDO")
        cached = self.repo.latest_report("WDO", now=NOW)
        for field in ("as_of", "completed_at", "valid_until"):
            with self.subTest(field=field):
                self.assertTrue(cached[field].endswith("Z"), cached[field])

    def test_expired_report_is_still_returned_and_marked_as_stale(self):
        self.save_report("WDO", completed=NOW)
        cached = self.repo.latest_report("WDO", now=NOW + timedelta(minutes=120))
        self.assertIsNotNone(cached)
        self.assertTrue(cached["stale"])
        self.assertEqual(cached["age_minutes"], 120)
        self.assertIsNone(self.repo.latest_usable("WDO", now=NOW + timedelta(minutes=120)))

    def test_report_of_another_instrument_and_legacy_record_are_not_reused(self):
        self.save_report("WIN")
        self.save("WDO")  # legacy record without a structured report
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))
        cached = self.repo.latest_report("WIN", now=NOW)
        self.assertIsNotNone(cached)
        self.assertEqual(cached["instrument"], "WIN")
        self.assertIsNotNone(cached["report"])

    def test_report_without_executed_research_is_not_reused(self):
        self.save_report("WDO", research={"searches": 0, "fetches": 0, "executed": False})
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))
        self.save_report("WIN", research=None)
        self.assertIsNone(self.repo.latest_report("WIN", now=NOW))

    def test_corrupted_report_is_skipped(self):
        from backend.models import MacroExecution
        record_id = self.save_report("WDO")
        with self.factory() as session:
            session.get(MacroExecution, record_id).report = {"status": "available"}
            session.commit()
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))

    def test_concurrent_writers_keep_independent_immutable_records(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            ids = list(executor.map(lambda instrument: self.save(instrument), ("WIN", "WDO")))
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(self.repo.latest_usable("WIN", now=NOW)["id"], ids[0])
        self.assertEqual(self.repo.latest_usable("WDO", now=NOW)["id"], ids[1])


class MacroMigrationTests(unittest.TestCase):
    def test_upgrade_preserves_previous_analysis_and_exposes_macro_fields(self):
        with tempfile.TemporaryDirectory() as tempdir:
            database = Path(tempdir) / "migration.db"
            config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            with patch.dict("os.environ", {"DATABASE_URL": f"sqlite:///{database}"}):
                command.upgrade(config, "0003_analysis_snapshot")
                engine = create_engine(f"sqlite:///{database}")
                with engine.begin() as connection:
                    connection.execute(text("INSERT INTO analyses (request_id, logical_symbol, broker_symbol, state, created_at) VALUES ('old-request', 'WDO', 'WDOX26', 'no_signal', '2026-11-26 15:00:00')"))
                engine.dispose()
                command.upgrade(config, "head")
                engine = create_engine(f"sqlite:///{database}")
                with engine.connect() as connection:
                    self.assertEqual(connection.scalar(text("SELECT request_id FROM analyses")), "old-request")
                    columns = {item["name"] for item in inspect(connection).get_columns("macro_executions")}
                    self.assertTrue({"logical_symbol", "state", "items", "rss_evidence", "as_of", "completed_at", "valid_until", "model_id", "prompt_version", "error_code"} <= columns)
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
