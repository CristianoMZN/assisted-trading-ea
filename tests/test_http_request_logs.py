import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from alembic import command
from alembic.config import Config
import httpx
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from backend.config import http_request_log_enabled, http_request_log_retention_days
from backend.database import Base
from backend.http_logs import prune_http_request_logs
from backend.main import app
from backend.models import HttpRequestLog
from tests.test_analysis_api import FakeProvider, market_request


ROOT = Path(__file__).resolve().parents[1]


class HttpRequestLogMiddlewareTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        self.env_patch = patch.dict("os.environ", {
            "HTTP_REQUEST_LOG_ENABLED": "true",
            "HTTP_REQUEST_LOG_RETENTION_DAYS": "31",
            "AGENT_DECISION_ENABLED": "true",
            "AGENT_TECHNICAL_INTERPRETATION_ENABLED": "true",
            "AGENT_MACRO_CONTEXT_ENABLED": "false",
            "MARKET_SNAPSHOT_MAX_AGE_SECONDS": "60",
        })
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.factory_patch = patch("backend.main.get_session_factory", return_value=self.factory)
        self.factory_patch.start()
        self.addCleanup(self.factory_patch.stop)

    def send(self, method="POST", path="/v1/analyze", json_body=None, content=None, headers=None,
             raise_app_exceptions=False):
        async def run():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, path, json=json_body, content=content, headers=headers)
        return asyncio.run(run())

    def rows(self):
        with self.factory() as session:
            return list(session.scalars(select(HttpRequestLog).order_by(HttpRequestLog.id)).all())

    def test_successful_analysis_logs_request_and_response_bodies_and_headers(self):
        request = market_request()
        with patch.dict("os.environ", {"HTTP_REQUEST_LOG_ENABLED": "true"}), \
             patch("backend.main.OpenAIApiClient", return_value=FakeProvider()):
            response = self.send(json_body=request, headers={"X-Trace-Id": "abc-123"})
        self.assertEqual(response.status_code, 200)

        rows = self.rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertIsNotNone(row.received_at)
        self.assertIsNotNone(row.completed_at)
        self.assertIsInstance(row.duration_ms, int)
        self.assertGreaterEqual(row.duration_ms, 0)
        self.assertEqual(row.endpoint, "/v1/analyze")
        self.assertEqual(row.method, "POST")
        self.assertEqual(row.request_type, "market_snapshot")
        self.assertEqual(row.request_headers.get("content-type"), "application/json")
        self.assertEqual(row.request_headers.get("x-trace-id"), "abc-123")
        self.assertEqual(json.loads(row.request_body)["request_id"], request["request_id"])
        self.assertEqual(json.loads(row.request_body)["forming_candle"]["timestamp"],
                         request["forming_candle"]["timestamp"])
        self.assertEqual(row.response_status, 200)
        self.assertIn("application/json", row.response_headers.get("content-type", ""))
        self.assertEqual(json.loads(row.response_body), response.json())

    def test_contract_rejections_malformed_json_and_404_are_logged(self):
        bad_contract = market_request()
        del bad_contract["terminal_indicators"]
        r1 = self.send(json_body=bad_contract)
        self.assertEqual(r1.status_code, 422)
        self.assertEqual(r1.json()["error"]["code"], "invalid_request")

        bad_version = market_request()
        bad_version["schema_version"] = "1.4"
        r2 = self.send(json_body=bad_version)
        self.assertEqual(r2.status_code, 400)

        raw_broken = b'{"schema_version":'
        r3 = self.send(content=raw_broken, headers={"Content-Type": "application/json"})
        self.assertEqual(r3.status_code, 422)
        self.assertIn("detail", r3.json())

        r4 = self.send(method="POST", path="/v1/analyz", json_body={"a": 1})
        self.assertEqual(r4.status_code, 404)

        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertEqual([r.response_status for r in rows], [422, 400, 422, 404])
        self.assertEqual(json.loads(rows[0].response_body)["error"]["code"], "invalid_request")
        self.assertEqual(rows[2].request_body, raw_broken.decode("utf-8"))
        self.assertEqual(rows[3].endpoint, "/v1/analyz")
        # Rejected requests are not in analyses, but are all present here.

    def test_authentication_and_cookie_headers_are_omitted(self):
        secret = "super-secret-bearer-token"
        request = market_request()
        with patch("backend.main.OpenAIApiClient", return_value=FakeProvider()):
            response = self.send(json_body=request, headers={
                "Authorization": f"Bearer {secret}",
                "X-Api-Key": "key-123",
                "Cookie": "session=private",
            })
        self.assertEqual(response.status_code, 200)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertNotIn("authorization", row.request_headers)
        self.assertNotIn("x-api-key", row.request_headers)
        self.assertNotIn("cookie", row.request_headers)
        self.assertNotIn("set-cookie", row.response_headers)
        serialized = json.dumps({
            "rh": row.request_headers, "rb": row.request_body,
            "sh": row.response_headers, "sb": row.response_body,
        })
        self.assertNotIn(secret, serialized)

    def test_health_and_route_limit_unchanged(self):
        routes = {(r.path, tuple(sorted(getattr(r, "methods", []) or [])))
                  for r in app.routes if hasattr(r, "methods")}
        paths = {r.path for r in app.routes}
        self.assertNotIn("/docs", paths)
        self.assertNotIn("/redoc", paths)
        self.assertNotIn("/openapi.json", paths)
        http_methods_by_path = {}
        for path, methods in routes:
            http_methods_by_path.setdefault(path, set()).update(m for m in methods if m not in ("HEAD", "OPTIONS"))
        self.assertEqual(http_methods_by_path, {"/health": {"GET"}, "/v1/analyze": {"POST"}})

        response = self.send(method="GET", path="/health")
        self.assertEqual(response.status_code, 200)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].method, "GET")
        self.assertEqual(rows[0].endpoint, "/health")
        self.assertEqual(rows[0].request_body, "")
        self.assertEqual(json.loads(rows[0].response_body)["status"], "ok")

    def test_log_persistence_failure_is_fail_open(self):
        request = market_request()
        with patch("backend.main.OpenAIApiClient", return_value=FakeProvider()), \
             patch("backend.http_logs.save_http_request_log", side_effect=SQLAlchemyError("disk full")):
            response = self.send(json_body=request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "actionable")

    def test_unhandled_exception_is_logged_with_500_and_client_still_gets_500(self):
        request = market_request()
        with patch("backend.main.calculate_indicators", side_effect=RuntimeError("boom-metrics")):
            response = self.send(json_body=request, raise_app_exceptions=False)
        self.assertEqual(response.status_code, 500)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].response_status, 500)
        self.assertIn("RuntimeError", rows[0].response_body)
        self.assertIn("boom-metrics", rows[0].response_body)

    def test_disabled_flag_skips_logging(self):
        with patch.dict("os.environ", {"HTTP_REQUEST_LOG_ENABLED": "false"}):
            response = self.send(method="GET", path="/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.rows(), [])


class HttpRequestLogRetentionAndConfigTests(unittest.TestCase):
    def test_retention_defaults_to_31_days_and_accepts_larger_windows(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(http_request_log_retention_days(), 31)
            self.assertTrue(http_request_log_enabled())
        for days in ("31", "45", "60", "90", "3650"):
            with patch.dict("os.environ", {"HTTP_REQUEST_LOG_RETENTION_DAYS": days}, clear=True):
                self.assertEqual(http_request_log_retention_days(), int(days))
        for bad in ("0", "-1", "3651", "7.5", "abc"):
            with patch.dict("os.environ", {"HTTP_REQUEST_LOG_RETENTION_DAYS": bad}, clear=True):
                with self.assertRaises(ValueError):
                    http_request_log_retention_days()
        with patch.dict("os.environ", {"HTTP_REQUEST_LOG_ENABLED": "invalid"}, clear=True):
            with self.assertRaises(ValueError):
                http_request_log_enabled()

    def test_prune_keeps_31_day_window_and_removes_older_rows(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        factory = sessionmaker(engine, expire_on_commit=False)
        now = datetime.now(timezone.utc)
        with factory() as session:
            for age_days, marker in ((40, "old-40"), (32, "old-32"), (31, "edge-31"), (5, "fresh-5")):
                session.add(HttpRequestLog(
                    received_at=now - timedelta(days=age_days),
                    endpoint="/v1/analyze", method="POST", request_type="market_snapshot",
                    request_headers={}, request_body=marker, response_status=200,
                    response_headers={}, response_body="{}", completed_at=now, duration_ms=1,
                ))
            session.commit()
        deleted = prune_http_request_logs(factory, 31, now=now)
        self.assertEqual(deleted, 2)
        with factory() as session:
            bodies = set(session.scalars(select(HttpRequestLog.request_body)).all())
        self.assertEqual(bodies, {"edge-31", "fresh-5"})


class HttpRequestLogMigrationTests(unittest.TestCase):
    def test_migration_0008_upgrade_and_downgrade(self):
        with tempfile.TemporaryDirectory() as tempdir:
            database = Path(tempdir) / "http_logs_migration.db"
            config = Config(str(ROOT / "alembic.ini"))
            with patch.dict("os.environ", {"DATABASE_URL": f"sqlite:///{database}"}):
                command.upgrade(config, "0007_macro_research_evidence")
                command.upgrade(config, "head")

                engine = create_engine(f"sqlite:///{database}")
                with engine.connect() as connection:
                    inspector = inspect(connection)
                    self.assertIn("http_request_logs", inspector.get_table_names())
                    columns = {col["name"] for col in inspector.get_columns("http_request_logs")}
                    self.assertTrue({
                        "id", "received_at", "endpoint", "method", "request_type",
                        "request_headers", "request_body", "response_status",
                        "response_headers", "response_body", "completed_at", "duration_ms",
                    } <= columns)
                    index_names = {idx["name"] for idx in inspector.get_indexes("http_request_logs")}
                    self.assertTrue({"ix_http_request_logs_received_at", "ix_http_request_logs_endpoint"} <= index_names)
                    connection.execute(text(
                        "INSERT INTO analyses (request_id, logical_symbol, broker_symbol, state, created_at) "
                        "VALUES ('keep-me', 'WDO', 'WDOZ26', 'no_signal', '2026-12-01 12:00:00')"
                    ))
                    connection.commit()
                engine.dispose()

                command.downgrade(config, "0007_macro_research_evidence")
                engine = create_engine(f"sqlite:///{database}")
                with engine.connect() as connection:
                    inspector = inspect(connection)
                    self.assertNotIn("http_request_logs", inspector.get_table_names())
                    self.assertEqual(
                        connection.scalar(text("SELECT request_id FROM analyses")), "keep-me"
                    )
                    self.assertEqual(
                        connection.scalar(text("SELECT version_num FROM alembic_version")),
                        "0007_macro_research_evidence",
                    )
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
