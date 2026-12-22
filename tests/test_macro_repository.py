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
from backend.models import MacroExecution


NOW = datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc)


def report_result(status="available"):
    """Return a valid structured macroeconomic report (schema v9)."""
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

    def save(self, instrument="WDO", status="available", completed=NOW, research="default", prompt_version="macroeconomic-analysis-wdo-v1"):
        return self.repo.save_success(
            instrument, report_result(status), as_of=completed,
            completed_at=completed, prompt_version=prompt_version,
            research={"searches": 2, "fetches": 1, "turns": 1, "executed": True} if research == "default" else research,
        )

    def insert_legacy_row(self, instrument="WDO", completed=NOW):
        with self.factory() as session:
            record = MacroExecution(
                logical_symbol=instrument, state="available", summary="Legado.",
                items=[{"title": "Legado"}], report=None,
                research={"executed": True}, rss_evidence=None,
                as_of=completed, completed_at=completed,
                model_id="test/legacy", prompt_version="macroeconomic-news-v6",
            )
            session.add(record)
            session.commit()
            return record.id

    def test_success_failure_and_instrument_isolation(self):
        first = self.save()
        self.assertEqual(self.repo.latest_report("WDO", now=NOW)["id"], first)
        self.assertIsNone(self.repo.latest_report("WIN", now=NOW))
        self.repo.save_failure("WDO", as_of=NOW, completed_at=NOW + timedelta(minutes=1), error_code="provider_timeout")
        self.assertEqual(self.repo.latest_report("WDO", now=NOW + timedelta(minutes=2))["id"], first)
        second = self.save(status="no_relevant_news", completed=NOW + timedelta(minutes=3))
        cached = self.repo.latest_report("WDO", now=NOW + timedelta(minutes=4))
        self.assertEqual(cached["id"], second)
        self.assertNotIn("items", cached)

    def test_invalid_result_does_not_write_partial_context(self):
        with self.assertRaises(ValueError):
            self.repo.save_success(
                "WIN", {"status": "available", "summary": "Sem schema.", "items": [], "model_id": "test"},
                as_of=NOW, completed_at=NOW, prompt_version="macroeconomic-analysis-win-v1",
            )
        with self.assertRaises(ValueError):
            self.repo.save_success(
                "WDO", {**report_result(), "assessment": {**report_result()["assessment"], "bias": "buy_now"}},
                as_of=NOW, completed_at=NOW, prompt_version="v1",
            )
        self.assertIsNone(self.repo.latest_report("WIN", now=NOW))
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))

    def test_legacy_items_only_records_are_ignored_without_migration(self):
        self.insert_legacy_row("WDO")
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))

    def test_structured_report_is_stored_and_read_back_for_wdo_and_win(self):
        for instrument in ("WDO", "WIN"):
            record_id = self.save(instrument)
            cached = self.repo.latest_report(instrument, now=NOW)
            self.assertEqual(cached["id"], record_id)
            self.assertEqual(cached["status"], "available")
            self.assertEqual(cached["report"]["assessment"]["bias"], "supports_upside")
            self.assertFalse(cached["stale"])
            self.assertEqual(cached["age_minutes"], 0)
            self.assertEqual(cached["model_id"], "test/model")
            self.assertNotIn("rss_evidence", cached)

    def test_stored_timestamps_use_the_utc_suffix_the_terminal_parses(self):
        self.save("WDO")
        cached = self.repo.latest_report("WDO", now=NOW)
        for field in ("as_of", "completed_at", "valid_until"):
            with self.subTest(field=field):
                self.assertTrue(cached[field].endswith("Z"), cached[field])

    def test_expired_report_is_still_returned_and_marked_as_stale(self):
        self.save("WDO", completed=NOW)
        cached = self.repo.latest_report("WDO", now=NOW + timedelta(minutes=120))
        self.assertIsNotNone(cached)
        self.assertTrue(cached["stale"])
        self.assertEqual(cached["age_minutes"], 120)

    def test_report_of_another_instrument_and_legacy_record_are_not_reused(self):
        self.save("WIN")
        self.insert_legacy_row("WDO")
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))
        cached = self.repo.latest_report("WIN", now=NOW)
        self.assertIsNotNone(cached)
        self.assertEqual(cached["instrument"], "WIN")

    def test_report_without_executed_research_is_not_reused(self):
        self.save("WDO", research={"searches": 0, "fetches": 0, "executed": False})
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))
        self.save("WIN", research=None)
        self.assertIsNone(self.repo.latest_report("WIN", now=NOW))

    def test_corrupted_report_is_skipped(self):
        record_id = self.save("WDO")
        with self.factory() as session:
            session.get(MacroExecution, record_id).report = {"status": "available"}
            session.commit()
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))

    def test_save_failure_persists_research_evidence(self):
        self.repo.save_failure(
            "WDO", as_of=NOW, completed_at=NOW, error_code="research_unavailable",
            error_detail="Sem resultados no SearXNG.",
            research={"searches": 3, "searched": 0, "executed": False, "calls": []},
        )
        with self.factory() as session:
            from sqlalchemy import select
            record = session.scalars(select(MacroExecution)).one()
        self.assertEqual(record.state, "unavailable")
        self.assertEqual(record.error_code, "research_unavailable")
        self.assertEqual(record.research["searches"], 3)
        self.assertIsNone(record.rss_evidence)
        self.assertIsNone(self.repo.latest_report("WDO", now=NOW))

    def test_concurrent_writers_keep_independent_immutable_records(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            ids = list(executor.map(lambda instrument: self.save(instrument), ("WIN", "WDO")))
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(self.repo.latest_report("WIN", now=NOW)["id"], ids[0])
        self.assertEqual(self.repo.latest_report("WDO", now=NOW)["id"], ids[1])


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
