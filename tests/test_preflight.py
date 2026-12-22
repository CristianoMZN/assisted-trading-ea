import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from backend.openai_api import OpenAIApiError
from backend.preflight import check_macro_research, run_check_macro_research
from backend.research import SearchError


class PreflightTests(unittest.TestCase):
    def test_ready_when_the_search_source_and_the_macro_model_answer(self):
        with patch("backend.preflight.SearXNGSearchSource") as source, \
             patch("backend.preflight.OpenAIApiClient") as client:
            source.return_value.search = _async_value([object()])
            client.return_value.probe_macro_model = _async_value({"supported": True, "detail": "JSON ok"})
            ok, checks = _run()
        self.assertTrue(ok)
        self.assertEqual([item["check"] for item in checks], ["search_source", "macro_model"])
        self.assertTrue(all(item["ok"] for item in checks))

    def test_not_ready_when_the_search_source_fails(self):
        with patch("backend.preflight.SearXNGSearchSource") as source, \
             patch("backend.preflight.OpenAIApiClient") as client:
            source.return_value.search = _async_error(SearchError("A busca web não pôde ser executada."))
            client.return_value.probe_macro_model = _async_value({"supported": True, "detail": "ok"})
            ok, checks = _run()
        self.assertFalse(ok)
        self.assertFalse(checks[0]["ok"])
        self.assertIn("busca web", checks[0]["detail"])

    def test_not_ready_when_macro_model_cannot_produce_report_schema(self):
        with patch("backend.preflight.SearXNGSearchSource") as source, \
             patch("backend.preflight.OpenAIApiClient") as client:
            source.return_value.search = _async_value([object()])
            client.return_value.probe_macro_model = _async_error(
                OpenAIApiError("model_parameters_unsupported", "Structured output not supported.", retryable=False)
            )
            ok, checks = _run()
        self.assertFalse(ok)
        self.assertFalse(checks[1]["ok"])
        self.assertIn("Structured output", checks[1]["detail"])

    def test_cli_prints_macro_model_hint_on_failure_and_ready_on_success(self):
        output = io.StringIO()
        failing = (False, [{"check": "macro_model", "ok": False, "detail": "sem schema"}])
        with patch("backend.preflight.check_macro_research", new=_async_value(failing)), redirect_stdout(output):
            code = run_check_macro_research("WDO")
        self.assertEqual(code, 1)
        self.assertIn("OPENAI_MODEL_MACRO_ANALYSIS", output.getvalue())
        self.assertIn("macro research=not_ready", output.getvalue())

        output = io.StringIO()
        ready = (True, [{"check": "search_source", "ok": True, "detail": "ok"}, {"check": "macro_model", "ok": True, "detail": "ok"}])
        with patch("backend.preflight.check_macro_research", new=_async_value(ready)), redirect_stdout(output):
            code = run_check_macro_research("WDO")
        self.assertEqual(code, 0)
        self.assertIn("macro research=ready", output.getvalue())


def _run():
    import asyncio
    return asyncio.run(check_macro_research("WDO"))


def _async_value(value):
    async def call(*_args, **_kwargs):
        return value
    return call


def _async_error(error):
    async def call(*_args, **_kwargs):
        raise error
    return call


if __name__ == "__main__":
    unittest.main()
