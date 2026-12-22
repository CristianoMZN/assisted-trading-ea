import unittest
from unittest.mock import patch

from backend.preflight import check_macro_research, run_check_macro_research


class PreflightTests(unittest.TestCase):
    def test_ready_when_the_search_source_and_the_model_answer(self):
        with patch("backend.preflight.SearXNGSearchSource") as source, \
             patch("backend.preflight.OpenAIApiClient") as client:
            source.return_value.search = _async_value([object()])
            client.return_value.probe_research_tools = _async_value({"supported": True, "detail": "ok"})
            ok, checks = _run()
        self.assertTrue(ok)
        self.assertEqual([item["check"] for item in checks], ["search_source", "model_tools", "analyst_model"])

    def test_not_ready_when_the_search_source_fails(self):
        with patch("backend.preflight.SearXNGSearchSource") as source, \
             patch("backend.preflight.OpenAIApiClient") as client:
            from backend.research import SearchError
            source.return_value.search = _async_error(SearchError("A busca web não pôde ser executada."))
            client.return_value.probe_research_tools = _async_value({"supported": True, "detail": "ok"})
            ok, checks = _run()
        self.assertFalse(ok)
        self.assertFalse(checks[0]["ok"])
        self.assertIn("busca web", checks[0]["detail"])

    def test_not_ready_when_the_model_does_not_emit_tool_calls(self):
        with patch("backend.preflight.SearXNGSearchSource") as source, \
             patch("backend.preflight.OpenAIApiClient") as client:
            source.return_value.search = _async_value([object()])
            client.return_value.probe_research_tools = _async_value({
                "supported": False, "detail": "O modelo não emitiu chamadas de ferramenta."})
            ok, checks = _run()
        self.assertFalse(ok)
        self.assertFalse(checks[1]["ok"])
        self.assertIn("ferramenta", checks[1]["detail"])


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
