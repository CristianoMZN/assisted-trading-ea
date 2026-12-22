import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.prompts import version_records
from backend.repository import AnalysisRepository


class AnalysisVersionPersistenceTests(unittest.TestCase):
    def test_technical_evidence_round_trip_and_replacement(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        repository = AnalysisRepository(sessionmaker(engine, expire_on_commit=False), retention_days=30)
        request = {
            "request_id": "123e4567-e89b-42d3-a456-426614174099",
            "instrument": {"logical_symbol": "WDO", "broker_symbol": "WDOZ26"},
        }
        source = {
            "type": "technical", "status": "available", "source": "technical-indicators-v2",
            "observed_at": "2026-11-25T14:05:00Z", "valid_until": "2026-11-25T14:06:00Z",
            "summary": "Indicadores.", "data": {"sma_5": 100.5},
        }
        response = {"status": "no_signal", "reason_code": "model_no_signal",
                    "reason": "Sem sinal.", "sources": [source]}
        repository.save(request, response)
        recovered = repository.get(request["request_id"])
        self.assertEqual(recovered["evidence"][0]["data"], source["data"])
        self.assertEqual(recovered["evidence"][0]["type"], "technical")
        self.assertIsNone(recovered["macro_execution_id"])
        repository.save(request, dict(response, sources=[]))
        self.assertEqual(repository.get(request["request_id"])["evidence"], [])

    def test_analysis_versions_are_recovered_with_result(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        repository = AnalysisRepository(sessionmaker(engine, expire_on_commit=False), retention_days=30)
        request = {
            "request_id": "123e4567-e89b-42d3-a456-426614174099",
            "instrument": {"logical_symbol": "WDO", "broker_symbol": "WDOZ26"},
            "preferences": {"risk_reward": "1:2"},
        }
        response = {
            "schema_version": "1.1",
            "message_type": "error",
            "request_id": request["request_id"],
            "error": {"code": "analysis_unavailable", "message": "Analysis unavailable."},
        }
        repository.save(request, response, versions=version_records())
        recovered = repository.get(request["request_id"])
        self.assertEqual(recovered["state"], "failed")
        self.assertEqual(
            {item["component"]: item["version"] for item in recovered["versions"]},
            {item["component"]: item["version"] for item in version_records()},
        )
        engine.dispose()

    def test_resaving_request_updates_versions_without_unique_conflict(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        repository = AnalysisRepository(sessionmaker(engine, expire_on_commit=False), retention_days=30)
        request = {
            "request_id": "123e4567-e89b-42d3-a456-426614174099",
            "instrument": {"logical_symbol": "WDO", "broker_symbol": "WDOZ26"},
        }
        response = {
            "message_type": "error",
            "error": {"code": "provider_timeout", "message": "Timed out."},
        }
        initial_versions = [
            {"component": "technical_indicators", "version": "v1"},
            {"component": "macro_analysis", "version": "v1"},
        ]
        repository.save(request, response, versions=initial_versions)
        repository.save(request, response, versions=initial_versions)
        repository.save(request, response, versions=[
            {"component": "technical_indicators", "version": "v2"},
            {"component": "decision_model", "version": "model-v1", "model_id": "model-v1"},
        ])

        recovered = repository.get(request["request_id"])
        self.assertEqual(recovered["state"], "failed")
        self.assertEqual(recovered["reason_code"], "provider_timeout")
        self.assertEqual(
            {item["component"]: item["version"] for item in recovered["versions"]},
            {"technical_indicators": "v2", "decision_model": "model-v1"},
        )
        self.assertEqual(len(recovered["versions"]), 2)
        repository.save(request, response, versions=[])
        self.assertEqual(repository.get(request["request_id"])["versions"], [])
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
