import asyncio
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx

from backend.openai_api import (
    OpenAIApiClient,
    OpenAIApiError,
    validate_candidate,
    validate_macro_report,
    validate_technical_interpretation,
)


def candidate(action="BUY", entry_type="MARKET"):
    if action == "NO_SIGNAL":
        return {
            "action": action,
            "entry_type": entry_type,
            "confidence": "low",
            "scenario": "Evidence is insufficient.",
        }
    return {
        "action": action,
        "entry_type": entry_type,
        "confidence": "medium",
        "scenario": "Candidate for deterministic validation.",
    }


def macro_report(status="no_relevant_news"):
    """Return a valid structured macroeconomic report (v8) payload."""
    return {
        "status": status,
        "summary": "No relevant macro fact.",
        "assessment": {
            "bias": "unclear", "confidence": "low", "horizon": "intraday", "attention": "low",
            "rationale": "Sem fato macro material confirmado.",
            "invalidators": "Divergência inesperada de juros ou dados.",
        },
        "drivers": [],
        "events": [],
        "sources": [],
    }


def technical_payload(**overrides):
    base = {
        "trend": "bullish",
        "momentum": "positive",
        "saturation": "none",
        "structure": "pullback",
        "support": 5410.0,
        "resistance": 5450.0,
        "entry_timing": "favorable",
        "summary": "Viés comprador em pullback sem saturação.",
        "rationale": "Preço recuou até suporte com perda de pressão vendedora e RSI recuperando.",
    }
    base.update(overrides)
    return base


def provider_response(value):
    return httpx.Response(200, json={
        "model": "test/provider-model",
        "choices": [{"message": {"content": json.dumps(value)}}],
    })


def split_user_prompt(content: str):
    """Return (execution header, decoded context) from a user message."""
    from backend.prompts import USER_PROMPT_JSON_MARKER
    header, separator, payload = content.partition(USER_PROMPT_JSON_MARKER + "\n")
    if not separator:
        raise AssertionError("user prompt is missing the JSON payload marker")
    return header, json.loads(payload)


class OpenAIApiClientTests(unittest.TestCase):
    def setUp(self):
        # The unit suite must not inherit the developer's provider settings from
        # .env: these tests exercise the default (OpenRouter) base URL.
        self._env_patcher = patch.dict(os.environ)
        self._env_patcher.start()
        os.environ.pop("OPENAI_API_BASE_URL", None)
        for name in (
            "OPENAI_API_SESSION_HEADER",
            "OPENAI_API_SESSION_ID_PREFIX",
            "OPENAI_API_REASONING_EFFORT",
            "OPENAI_API_MAX_TOKENS",
        ):
            os.environ.pop(name, None)

    def tearDown(self):
        self._env_patcher.stop()

    def run_async(self, awaitable):
        return asyncio.run(awaitable)

    def test_missing_key_fails_before_http_request(self):
        client = OpenAIApiClient(lambda: None, model="test/model", transport=httpx.MockTransport(lambda _request: self.fail("request must not be sent")))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(caught.exception.code, "provider_key_missing")

    def test_structured_candidate_is_validated_and_model_id_returned(self):
        def respond(request):
            from backend.openai_api import DECISION_SCHEMA, chat_completions_url
            self.assertEqual(str(request.url), chat_completions_url(client.base_url))
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.headers["authorization"], "Bearer secret-test-key")
            self.assertEqual(request.headers["content-type"], "application/json")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "test/model")
            self.assertEqual(body["provider"], {"require_parameters": True})
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            schema = body["response_format"]["json_schema"]["schema"]
            self.assertEqual(set(schema["properties"]), set(DECISION_SCHEMA["properties"]))
            self.assertEqual(schema["required"], DECISION_SCHEMA["required"])
            self.assertEqual(schema["properties"]["entry_type"]["enum"], ["MARKET"])
            header, user_context = split_user_prompt(body["messages"][1]["content"])
            self.assertIn("Dados da execução desta análise:", header)
            self.assertEqual(user_context, {"market": "snapshot"})
            self.assertNotIn("tools", body)
            return provider_response(candidate())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            transport=httpx.MockTransport(respond),
        )
        result = self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(result["action"], "BUY")
        self.assertEqual(result["model_id"], "test/provider-model")

    def test_technical_request_uses_its_own_model_and_schema(self):
        def respond(request):
            from backend.openai_api import TECHNICAL_INTERPRETATION_SCHEMA
            body = json.loads(request.content)
            self.assertEqual(body["model"], "test/technical")
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            self.assertEqual(body["response_format"]["json_schema"]["schema"], TECHNICAL_INTERPRETATION_SCHEMA)
            self.assertIn("Dados da execução desta análise:", body["messages"][1]["content"])
            self.assertEqual(split_user_prompt(body["messages"][1]["content"])[1], {"snapshot": {}})
            self.assertNotIn("tools", body)
            return provider_response(technical_payload(trend="sideways", momentum="mixed", summary="Contexto misto."))

        client = OpenAIApiClient(lambda: "secret-test-key", model="test/decision", technical_model="test/technical", transport=httpx.MockTransport(respond))
        result = self.run_async(client.interpret_technical({"snapshot": {}}))
        self.assertEqual(result["model_id"], "test/provider-model")

    def test_decision_output_boundaries_and_safe_http_errors(self):
        self.assertEqual(validate_candidate({**candidate(), "scenario": "x" * 240})["scenario"], "x" * 240)
        for status, retryable in ((400, False), (429, True), (500, True)):
            with self.subTest(status=status):
                client = OpenAIApiClient(lambda: "secret-test-key", model="test/model", transport=httpx.MockTransport(
                    lambda _request: httpx.Response(status, text="secret-test-key private body")))
                with self.assertRaises(OpenAIApiError) as caught:
                    self.run_async(client.decide({"market": "snapshot"}))
                self.assertEqual(caught.exception.code, "provider_unavailable")
                self.assertEqual(caught.exception.retryable, retryable)
                self.assertNotIn("secret-test-key", caught.exception.message)
                self.assertNotIn("private body", caught.exception.message)

    def test_timeout_is_non_actionable_and_redacted(self):
        def timeout(_request):
            raise httpx.ReadTimeout("provider timeout")

        client = OpenAIApiClient(lambda: "secret-test-key", model="test/model", transport=httpx.MockTransport(timeout))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(caught.exception.code, "provider_timeout")
        self.assertNotIn("secret-test-key", str(caught.exception))

    def test_output_outside_schema_is_rejected(self):
        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            transport=httpx.MockTransport(lambda _request: provider_response({"action": "BUY"})),
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(caught.exception.code, "invalid_model_output")

    def test_no_signal_uses_the_same_priceless_shape(self):
        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            transport=httpx.MockTransport(lambda _request: provider_response(candidate("NO_SIGNAL"))),
        )
        result = self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertEqual(set(result), {"action", "entry_type", "confidence", "scenario", "model_id"})

    def test_decision_schema_requires_direction_entry_type_confidence_and_scenario(self):
        from backend.openai_api import DECISION_SCHEMA
        self.assertEqual(set(DECISION_SCHEMA["properties"]), {"action", "entry_type", "confidence", "scenario"})
        self.assertEqual(set(DECISION_SCHEMA["required"]), {"action", "entry_type", "confidence", "scenario"})

    def test_decision_scenario_reports_safe_validation_reason(self):
        for scenario, diagnostic in (
            (None, "must be a string"),
            ("   ", "must be non-empty"),
            ("private " + "x" * 241, "exceeds 240 characters"),
        ):
            with self.subTest(diagnostic=diagnostic), self.assertRaises(OpenAIApiError) as caught:
                validate_candidate({**candidate(), "scenario": scenario})
            self.assertEqual(caught.exception.code, "invalid_model_output")
            self.assertIn(diagnostic, caught.exception.message)
            self.assertNotIn("private", caught.exception.message)

    def test_decision_prompt_requires_brief_scenario(self):
        from backend.prompts import PROMPT_VERSIONS, load_prompt
        self.assertEqual(PROMPT_VERSIONS["decision"], "market-decision-v13")
        prompt = load_prompt("decision")
        self.assertIn("at most 240 characters", prompt)
        self.assertIn("`entry_strictness`", prompt)
        self.assertIn("market-decision-v13", prompt)
        self.assertIn("`allowed_entry_types`", prompt)
        self.assertIn("Buy Limit", prompt)
        self.assertIn("Sell Limit", prompt)
        self.assertIn("Buy Stop", prompt)
        self.assertIn("Sell Stop", prompt)
        self.assertIn("Brazilian Portuguese", prompt)
        self.assertIn("do not return NO_SIGNAL merely because", prompt)
        self.assertIn("indicators actually supplied", prompt)
        self.assertIn("Do not propose or return prices", prompt)
        self.assertIn("configured stop distance", prompt)
        self.assertIn("MACROECONOMIC CONTEXT", prompt)
        self.assertIn("`macro_context`", prompt)
        self.assertIn("age_minutes", prompt)
        self.assertIn("never defines the operation", prompt)
        self.assertIn("entry_timing", prompt)
        self.assertIn("stop_distance_points", prompt)
        self.assertIn("risk_reward", prompt)
        self.assertIn("`take_profit_distance_points`", prompt)
        self.assertIn("LIMIT AGAINST ACCELERATION IS FORBIDDEN", prompt)
        self.assertIn("TARGET (TAKE PROFIT) AND STOP FIT CHECK", prompt)
        self.assertIn("stop_distance_points", prompt)

    def test_technical_summary_diagnostic_does_not_expose_model_text(self):
        base = technical_payload(trend="sideways", momentum="mixed", summary="Resumo curto.")
        for summary, diagnostic in (
            (None, "must be a string"),
            ("   ", "must be non-empty"),
            ("private " + "x" * 241, "exceeds 240 characters"),
        ):
            with self.subTest(diagnostic=diagnostic), self.assertRaises(OpenAIApiError) as caught:
                validate_technical_interpretation({**base, "summary": summary})
            self.assertIn(diagnostic, caught.exception.message)
            self.assertNotIn("private", caught.exception.message)

    def test_technical_interpretation_retries_one_invalid_summary(self):
        from backend.prompts import PROMPT_VERSIONS, load_prompt
        self.assertEqual(PROMPT_VERSIONS["technical_interpretation"], "technical-interpretation-v9")
        technical_prompt = load_prompt("technical_interpretation")
        self.assertIn("1 a 240 caracteres", technical_prompt)
        self.assertIn("agnóstico aos indicadores", technical_prompt)
        self.assertIn("campos efetivamente fornecidos", technical_prompt)
        self.assertIn("RSI em queda livre não é sinal de compra", technical_prompt)
        self.assertIn("Volume alto em deslocamento confirma a direção, não exaustão", technical_prompt)
        self.assertIn("Afastamento das médias/VWAP não implica retorno imediato", technical_prompt)
        prompts = []

        def respond(request):
            body = json.loads(request.content)
            prompts.append(body["messages"][0]["content"])
            summary = "x" * 241 if len(prompts) == 1 else "Viés indefinido; sinais técnicos mistos."
            return provider_response(technical_payload(trend="unclear", momentum="mixed", summary=summary))

        client = OpenAIApiClient(lambda: "secret-test-key", technical_model="test/technical", transport=httpx.MockTransport(respond))
        result = self.run_async(client.interpret_technical({"snapshot": {"candles": []}}))
        self.assertEqual(result["summary"], "Viés indefinido; sinais técnicos mistos.")
        self.assertEqual(len(prompts), 2)
        self.assertIn("exceeds 240 characters", prompts[1])

    def test_technical_interpretation_stops_after_two_invalid_summaries(self):
        calls = []

        def respond(_request):
            calls.append(1)
            return provider_response(technical_payload(trend="unclear", momentum="mixed", summary="private " + "x" * 241))

        client = OpenAIApiClient(lambda: "secret-test-key", technical_model="test/technical", transport=httpx.MockTransport(respond))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.interpret_technical({"snapshot": {"candles": []}}))
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("private", caught.exception.message)

    def test_technical_interpretation_does_not_retry_provider_failure(self):
        calls = []

        def timeout(_request):
            calls.append(1)
            raise httpx.ReadTimeout("provider timeout")

        client = OpenAIApiClient(lambda: "secret-test-key", technical_model="test/technical", transport=httpx.MockTransport(timeout))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.interpret_technical({"snapshot": {"candles": []}}))
        self.assertEqual(caught.exception.code, "provider_timeout")
        self.assertEqual(len(calls), 1)

    def available_macro_report(self, url="https://www.federalreserve.gov/fato"):
        report = {
            "status": "available",
            "summary": "Juros externos sustentam o dólar.",
            "assessment": {
                "bias": "supports_upside", "confidence": "medium", "horizon": "intraday", "attention": "medium",
                "rationale": "Fed mantém juros altos.", "invalidators": "Surpresa dovish do Fed.",
            },
            "drivers": [{"factor": "fed_policy", "direction": "supports_upside",
                         "detail": "Juros altos nos EUA.", "channel": "Diferencial de juros favorece o dólar.",
                         "relevance": "high"}],
            "events": [],
            "sources": [{"title": "Fed", "url": url, "published_at": None,
                         "confirmation": "official_confirmation", "relevance": "high",
                         "direction": "supports_upside", "impact": "high", "channel": "Juros americanos."}],
        }
        return report

    def test_macro_analysis_sends_no_tools_on_any_openai_compatible_provider(self):
        from backend.openai_api import MACRO_REPORT_SCHEMA

        def respond(request):
            body = json.loads(request.content)
            self.assertEqual(body["model"], "test/macro-model")
            self.assertNotIn("tools", body)
            self.assertNotIn("tool_choice", body)
            self.assertNotIn("provider", body)
            self.assertEqual(body["response_format"]["type"], "json_schema")
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            self.assertEqual(body["response_format"]["json_schema"]["schema"], MACRO_REPORT_SCHEMA)
            system_prompt = body["messages"][0]["content"]
            self.assertIn("macroeconomic-analysis-wdo-v1", system_prompt)
            self.assertNotIn("FASE DE COLETA", system_prompt)
            _header, user_context = split_user_prompt(body["messages"][1]["content"])
            self.assertIn("search_results", user_context)
            self.assertIn("pages", user_context)
            return provider_response(self.available_macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            macro_model="test/macro-model",
            base_url="https://llm.example.com/v1",
            transport=httpx.MockTransport(respond),
        )
        report, calls = self.run_async(client.analyze_macro(
            {"instrument": {"logical_symbol": "WDO"}, "search_results": [],
             "pages": [{"url": "https://www.federalreserve.gov/fato", "status": "ok", "text": "t", "detail": ""}]},
            allowed_source_urls={"https://www.federalreserve.gov/fato"},
        ))
        self.assertEqual(report["status"], "available")
        self.assertEqual(calls, 1)

    def test_macro_model_uses_only_new_env_name_with_openai_model_fallback(self):
        from backend.config import openai_api_model

        keys = (
            "OPENAI_MODEL_MACRO_ANALYSIS", "OPENAI_MODEL_NEWS_ANALYSIS",
            "OPENAI_MODEL_MACRO_ANALYST", "OPENAI_MODEL_TECHNICAL_INTERPRETATION", "OPENAI_MODEL",
        )
        with patch.dict(os.environ, {key: "" for key in keys}):
            for key in keys:
                os.environ.pop(key, None)
            os.environ["OPENAI_MODEL_MACRO_ANALYSIS"] = "vendor/macro"
            os.environ["OPENAI_MODEL_NEWS_ANALYSIS"] = "legacy/news"
            os.environ["OPENAI_MODEL_MACRO_ANALYST"] = "legacy/analyst"
            os.environ["OPENAI_MODEL_TECHNICAL_INTERPRETATION"] = "vendor/tech"
            self.assertEqual(openai_api_model("macro_analysis"), "vendor/macro")
            client = OpenAIApiClient(lambda: "secret")
            self.assertEqual(client.macro_model, "vendor/macro")

        with patch.dict(os.environ, {key: "" for key in keys}):
            for key in keys:
                os.environ.pop(key, None)
            os.environ["OPENAI_MODEL_NEWS_ANALYSIS"] = "legacy/news"
            os.environ["OPENAI_MODEL_MACRO_ANALYST"] = "legacy/analyst"
            os.environ["OPENAI_MODEL_TECHNICAL_INTERPRETATION"] = "vendor/tech"
            self.assertEqual(openai_api_model("macro_analysis"), "")

            client = OpenAIApiClient(
                lambda: "secret-test-key",
                transport=httpx.MockTransport(lambda _r: self.fail("no HTTP request may run without model")),
            )
            self.assertEqual(client.macro_model, "")
            with self.assertRaises(OpenAIApiError) as caught:
                self.run_async(client.analyze_macro({"instrument": {"logical_symbol": "WDO"}}))
            self.assertEqual(caught.exception.code, "model_not_configured")
            self.assertIn("OPENAI_MODEL_MACRO_ANALYSIS", caught.exception.message)

            os.environ["OPENAI_MODEL"] = "vendor/fallback"
            self.assertEqual(openai_api_model("macro_analysis"), "vendor/fallback")

    def test_macro_analysis_rejects_urls_not_read_and_social_urls(self):
        from backend.openai_api import validate_macro_report as validate

        report = self.available_macro_report("https://www.federalreserve.gov/not-read")
        with self.assertRaises(OpenAIApiError) as caught:
            validate(report, "WDO", allowed_source_urls={"https://www.federalreserve.gov/read-page"})
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertIn("not opened and read", caught.exception.message)

        self.assertEqual(
            validate(self.available_macro_report(), "WDO",
                     allowed_source_urls={"https://www.federalreserve.gov/fato"})["status"],
            "available",
        )
        # Database reread mode (allowed_source_urls=None) validates domain without run URLs.
        self.assertEqual(validate(report, "WDO")["status"], "available")

    def test_macro_analysis_retries_once_on_invalid_output_and_counts_calls(self):
        bodies = []

        def respond(request):
            body = json.loads(request.content)
            bodies.append(body)
            self.assertNotIn("tools", body)
            if len(bodies) == 1:
                return provider_response({"status": "available", "private": "not logged"})
            return provider_response(self.available_macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key", macro_model="test/macro-model",
            base_url="https://llm.example.com/v1", transport=httpx.MockTransport(respond),
        )
        report, calls = self.run_async(client.analyze_macro(
            {"instrument": {"logical_symbol": "WDO"}},
            allowed_source_urls={"https://www.federalreserve.gov/fato"},
        ))
        self.assertEqual(calls, 2)
        self.assertEqual(len(bodies), 2)
        self.assertEqual(bodies[0]["model"], bodies[1]["model"])
        self.assertIn("rejeitada pelo validador", bodies[1]["messages"][0]["content"])
        self.assertIn("missing fields", bodies[1]["messages"][0]["content"])
        self.assertNotIn("private", report["status"])

    def test_macro_analysis_stops_after_two_invalid_outputs_and_does_not_retry_provider_errors(self):
        calls = []

        def always_bad(request):
            calls.append(json.loads(request.content))
            return provider_response({"status": "broken"})

        client = OpenAIApiClient(
            lambda: "secret-test-key", macro_model="test/macro-model",
            transport=httpx.MockTransport(always_bad),
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.analyze_macro({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertEqual(len(calls), 2)

        def timeout(_request):
            raise httpx.ReadTimeout("timeout")

        timeout_client = OpenAIApiClient(
            lambda: "secret-test-key", macro_model="test/macro-model", transport=httpx.MockTransport(timeout)
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(timeout_client.analyze_macro({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(caught.exception.code, "provider_timeout")

    def test_macro_analysis_retries_when_first_answer_cites_unread_url(self):
        answers = [
            self.available_macro_report("https://www.federalreserve.gov/unread"),
            self.available_macro_report("https://www.federalreserve.gov/read"),
        ]

        def respond(_request):
            return provider_response(answers.pop(0))

        client = OpenAIApiClient(
            lambda: "secret-test-key", macro_model="test/macro-model", transport=httpx.MockTransport(respond)
        )
        report, calls = self.run_async(client.analyze_macro(
            {"instrument": {"logical_symbol": "WDO"}},
            allowed_source_urls={"https://www.federalreserve.gov/read"},
        ))
        self.assertEqual(calls, 2)
        self.assertEqual(report["sources"][0]["url"], "https://www.federalreserve.gov/read")

    def test_probe_macro_model_checks_structured_output_without_tools(self):
        def respond(request):
            body = json.loads(request.content)
            self.assertNotIn("tools", body)
            self.assertNotIn("tool_choice", body)
            self.assertEqual(body["response_format"]["json_schema"]["name"], "macroeconomic_report")
            return provider_response(macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key", macro_model="test/macro-model", transport=httpx.MockTransport(respond)
        )
        probe = self.run_async(client.probe_macro_model())
        self.assertTrue(probe["supported"])
        self.assertEqual(probe["model"], "test/provider-model")

    def test_technical_v5_fields_are_validated_fail_closed(self):
        valid = validate_technical_interpretation(technical_payload(support=None, resistance=None))
        self.assertIsNone(valid["support"])
        self.assertEqual(
            validate_technical_interpretation(technical_payload(support=100, resistance=100))["support"],
            100,
        )
        for changes in (
            {"saturation": "very_high"},
            {"structure": "triangle"},
            {"entry_timing": "hold"},
            {"support": 0},
            {"support": -10},
            {"support": True},
            {"support": float("nan")},
            {"resistance": float("inf")},
            {"support": 200, "resistance": 100},
            {"rationale": ""},
            {"rationale": None},
            {"rationale": "x" * 301},
            {"unexpected": "field"},
        ):
            with self.subTest(changes=changes), self.assertRaises(OpenAIApiError) as caught:
                validate_technical_interpretation({**technical_payload(), **changes})
            self.assertEqual(caught.exception.code, "invalid_model_output")

    def test_any_openai_compatible_base_url_is_used_verbatim(self):
        seen = {}

        def respond(request):
            seen["url"] = str(request.url)
            body = json.loads(request.content)
            # OpenRouter-only routing hints must not reach other providers.
            self.assertNotIn("provider", body)
            self.assertNotIn("tools", body)
            # The session header is a Go dialect requirement, not a default.
            self.assertNotIn("x-opencode-session", request.headers)
            self.assertNotIn("reasoning_effort", body)
            self.assertEqual(body["response_format"]["type"], "json_schema")
            return provider_response(candidate())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            base_url="https://llm.example.com/v1/",
            transport=httpx.MockTransport(respond),
        )
        self.assertFalse(client.openrouter_dialect)
        result = self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(seen["url"], "https://llm.example.com/v1/chat/completions")
        self.assertEqual(result["action"], "BUY")

    def test_opencode_go_sends_session_header_and_go_dialect_body_for_macro(self):
        seen = {}

        def respond(request):
            seen["session"] = request.headers.get("x-opencode-session")
            body = json.loads(request.content)
            seen["body"] = body
            self.assertNotIn("provider", body)
            self.assertNotIn("max_tool_calls", body)
            self.assertNotIn("tools", body)
            self.assertNotIn("tool_choice", body)
            self.assertEqual(body["reasoning_effort"], "low")
            self.assertNotIn("max_tokens", body)
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            return provider_response(macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            macro_model="test/macro-model",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(respond),
        )
        self.assertTrue(client.opencode_go)
        self.assertFalse(client.openrouter_dialect)
        self.assertEqual(client.session_header_name, "x-opencode-session")
        result, calls = self.run_async(client.analyze_macro({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(result["status"], "no_relevant_news")
        self.assertEqual(calls, 1)
        self.assertRegex(seen["session"], r"^ses_[a-z0-9]{14}$")

    def test_opencode_go_strips_rejected_reasoning_effort_and_retries(self):
        bodies = []

        def respond(request):
            body = json.loads(request.content)
            bodies.append(body)
            if len(bodies) == 1:
                return httpx.Response(400, json={"error": {"message": "Unknown parameter: reasoning_effort"}})
            return provider_response(candidate())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(respond),
        )
        result = self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(result["action"], "BUY")
        self.assertEqual(len(bodies), 2)
        self.assertIn("reasoning_effort", bodies[0])
        self.assertNotIn("reasoning_effort", bodies[1])
        self.assertIn("response_format", bodies[1])

    def test_opencode_go_retries_without_response_format_when_rejected(self):
        bodies = []

        def respond(request):
            body = json.loads(request.content)
            bodies.append(body)
            if len(bodies) == 1:
                return httpx.Response(400, json={"error": {
                    "message": "response_format.json_schema is not supported by this model",
                }})
            return provider_response(candidate())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(respond),
        )
        result = self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(result["action"], "BUY")
        self.assertEqual(len(bodies), 2)
        self.assertIn("response_format", bodies[0])
        self.assertNotIn("response_format", bodies[1])

    def test_optional_generation_settings_reach_the_go_body(self):
        with patch.dict(os.environ, {"OPENAI_API_MAX_TOKENS": "4096", "OPENAI_API_REASONING_EFFORT": "high"}):
            seen = {}

            def respond(request):
                body = json.loads(request.content)
                seen["body"] = body
                return provider_response(candidate())

            client = OpenAIApiClient(
                lambda: "secret-test-key",
                model="test/model",
                base_url="https://opencode.ai/inference/go/openai/v1",
                transport=httpx.MockTransport(respond),
            )
            self.run_async(client.decide({"market": "snapshot"}))
            self.assertEqual(seen["body"]["max_tokens"], 4096)
            self.assertEqual(seen["body"]["reasoning_effort"], "high")

    def test_session_header_and_reasoning_defaults_follow_dialect(self):
        from backend.config import openai_api_reasoning_effort, openai_api_session_header

        with patch.dict(os.environ):
            os.environ.pop("OPENAI_API_SESSION_HEADER", None)
            os.environ.pop("OPENAI_API_REASONING_EFFORT", None)
            self.assertEqual(openai_api_session_header(go_dialect=True), "x-opencode-session")
            self.assertEqual(openai_api_session_header(go_dialect=False), "")
            self.assertEqual(openai_api_reasoning_effort(go_dialect=True), "low")
            self.assertEqual(openai_api_reasoning_effort(go_dialect=False), "")
            os.environ["OPENAI_API_SESSION_HEADER"] = ""
            self.assertEqual(openai_api_session_header(go_dialect=True), "")
            os.environ["OPENAI_API_SESSION_HEADER"] = "x-custom-session"
            self.assertEqual(openai_api_session_header(go_dialect=False), "x-custom-session")
            os.environ["OPENAI_API_REASONING_EFFORT"] = " "
            self.assertEqual(openai_api_reasoning_effort(go_dialect=True), "")
            os.environ["OPENAI_API_REASONING_EFFORT"] = "high"
            self.assertEqual(openai_api_reasoning_effort(go_dialect=True), "high")

    def test_session_token_is_random_alphanumeric_and_new_for_every_request(self):
        seen = []

        def respond(request):
            seen.append(request.headers.get("x-opencode-session"))
            return provider_response(candidate())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            model="test/model",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(respond),
        )
        self.run_async(client.decide({"market": "snapshot"}))
        self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(len(seen), 2)
        for value in seen:
            self.assertRegex(value, r"^ses_[a-z0-9]{14}$")
        self.assertNotEqual(seen[0], seen[1])

    def test_session_header_name_and_prefix_come_from_the_environment(self):
        seen = {}

        def respond(request):
            seen["header"] = request.headers.get("x-custom-session")
            return provider_response(candidate())

        with patch.dict(os.environ, {"OPENAI_API_SESSION_HEADER": "x-custom-session", "OPENAI_API_SESSION_ID_PREFIX": "custom_"}):
            client = OpenAIApiClient(
                lambda: "secret-test-key",
                model="test/model",
                base_url="https://llm.example.com/v1",
                transport=httpx.MockTransport(respond),
            )
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertRegex(seen["header"], r"^custom_[a-z0-9]{14}$")

    def test_session_id_prefix_setting_is_trimmed(self):
        from backend.config import openai_api_session_id_prefix

        with patch.dict(os.environ):
            os.environ.pop("OPENAI_API_SESSION_ID_PREFIX", None)
            self.assertEqual(openai_api_session_id_prefix(), "ses_")
            os.environ["OPENAI_API_SESSION_ID_PREFIX"] = "custom_"
            self.assertEqual(openai_api_session_id_prefix(), "custom_")
            os.environ["OPENAI_API_SESSION_ID_PREFIX"] = " custom_ "
            self.assertEqual(openai_api_session_id_prefix(), "custom_")

    def test_max_tokens_setting_is_validated(self):
        from backend.config import openai_api_max_tokens

        with patch.dict(os.environ):
            os.environ.pop("OPENAI_API_MAX_TOKENS", None)
            self.assertIsNone(openai_api_max_tokens())
            os.environ["OPENAI_API_MAX_TOKENS"] = " "
            self.assertIsNone(openai_api_max_tokens())
            os.environ["OPENAI_API_MAX_TOKENS"] = "4096"
            self.assertEqual(openai_api_max_tokens(), 4096)
            for invalid in ("abc", "0", "-5"):
                with self.subTest(value=invalid):
                    os.environ["OPENAI_API_MAX_TOKENS"] = invalid
                    with self.assertRaises(ValueError):
                        openai_api_max_tokens()

    def test_provider_rejection_of_response_format_is_classified(self):
        def unsupported(_request):
            return httpx.Response(400, json={"error": {
                "message": "Invalid parameter: response_format.json_schema is not supported",
                "private": "secret provider detail",
            }})

        client = OpenAIApiClient(lambda: "secret-test-key", model="test/model", transport=httpx.MockTransport(unsupported))
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(caught.exception.code, "model_parameters_unsupported")
        self.assertFalse(caught.exception.retryable)
        self.assertNotIn("secret provider detail", caught.exception.message)

    def test_openai_api_base_url_setting_is_validated(self):
        from backend.config import DEFAULT_OPENAI_API_BASE_URL, openai_api_base_url

        with patch.dict(os.environ):
            os.environ.pop("OPENAI_API_BASE_URL", None)
            self.assertEqual(openai_api_base_url(), DEFAULT_OPENAI_API_BASE_URL)
            os.environ["OPENAI_API_BASE_URL"] = "https://llm.example.com/v1/"
            self.assertEqual(openai_api_base_url(), "https://llm.example.com/v1")
            os.environ["OPENAI_API_BASE_URL"] = "llm.example.com"
            with self.assertRaises(ValueError):
                openai_api_base_url()

    def test_model_settings_use_openai_api_names_and_ignore_openrouter(self):
        from backend.config import openai_api_model

        with patch.dict(os.environ):
            for name in ("OPENAI_MODEL", "OPENAI_MODEL_DECISION", "OPENAI_MODEL_TECHNICAL_INTERPRETATION"):
                os.environ.pop(name, None)
            os.environ["OPENAI_MODEL_DECISION"] = "vendor/decision"
            os.environ["OPENAI_MODEL"] = "vendor/fallback"
            self.assertEqual(openai_api_model("decision"), "vendor/decision")
            self.assertEqual(openai_api_model("technical_interpretation"), "vendor/fallback")
            os.environ.pop("OPENAI_MODEL", None)
            os.environ.pop("OPENAI_MODEL_DECISION", None)
            os.environ["OPENROUTER_MODEL_DECISION"] = "legacy/model"
            self.assertEqual(openai_api_model("decision"), "")

    def test_provider_http_failure_reports_safe_status_only(self):
        client = OpenAIApiClient(
            lambda: "secret-test-key", model="test/model",
            transport=httpx.MockTransport(lambda _request: httpx.Response(429, text="private provider body")),
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertEqual(caught.exception.code, "provider_unavailable")
        self.assertEqual(caught.exception.message, "LLM provider returned HTTP 429.")
        self.assertNotIn("private provider body", caught.exception.message)

    def test_rate_limit_reports_safe_origin_without_provider_body(self):
        response = httpx.Response(429, json={"error": {
            "message": "private provider body",
            "metadata": {"limit_source": "upstream_provider_shared_pool", "raw": "private upstream response"},
        }})
        client = OpenAIApiClient(
            lambda: "secret-test-key", model="test/model",
            transport=httpx.MockTransport(lambda _request: response),
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.decide({"market": "snapshot"}))
        self.assertIn("limit_source=upstream_provider_shared_pool", caught.exception.message)
        self.assertNotIn("private", caught.exception.message)

    def test_macro_report_schema_error_reports_shape_without_content(self):
        with self.assertRaises(OpenAIApiError) as caught:
            validate_macro_report({"status": "available", "private_value": "do not log"}, "WDO")
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertIn("missing fields:", caught.exception.message)
        self.assertNotIn("private_value", caught.exception.message)
        self.assertNotIn("do not log", caught.exception.message)

    def test_macro_prompts_are_instrument_specific_and_tool_free(self):
        from backend.prompts import load_prompt, prompt_version

        win_prompt = load_prompt("macro_analysis", instrument="WIN")
        wdo_prompt = load_prompt("macro_analysis", instrument="WDO")
        self.assertIn("PREÇO DO WIN", win_prompt)
        self.assertIn("PREÇO DO WDO", wdo_prompt)
        self.assertIn("macroeconomic-analysis-win-v1", win_prompt)
        self.assertIn("macroeconomic-analysis-wdo-v1", wdo_prompt)
        self.assertEqual(prompt_version("macro_analysis", instrument="WIN"), "macroeconomic-analysis-win-v1")
        self.assertEqual(prompt_version("macro_analysis", instrument="WDO"), "macroeconomic-analysis-wdo-v1")
        for prompt in (win_prompt, wdo_prompt):
            self.assertIn("NÃO FAZ PESQUISA", prompt)
            self.assertIn("`assessment`", prompt)
            self.assertIn("`drivers`", prompt)
            self.assertIn("`events`", prompt)
            self.assertIn("`invalidators`", prompt)
            self.assertIn("`supports_upside`", prompt)
            self.assertIn("`fed_policy`", prompt)
            self.assertIn("`bcb_policy`", prompt)
            self.assertIn("Redes sociais", prompt)
            self.assertIn("unverified_rumor", prompt)
            self.assertNotIn("web_search", prompt)
            self.assertNotIn("web_fetch", prompt)
            self.assertNotIn("FASE DE COLETA", prompt)
            self.assertNotIn("research_feedback", prompt)
            self.assertNotIn("Horário de início", prompt)

        with self.assertRaises(ValueError):
            prompt_version("macro_analysis")
        with self.assertRaises(ValueError):
            load_prompt("macro_analysis", instrument="INVALID")


class UserPromptAssemblyTests(unittest.TestCase):
    def test_user_prompt_has_execution_header_and_intact_json(self):
        from backend.prompts import USER_PROMPT_JSON_MARKER, build_user_prompt

        context = {
            "snapshot": {"request_id": "123e4567-e89b-42d3-a456-426614174000", "candles": [{"close": 5422.5}]},
            "indicators": {"rsi_14": 51.2},
        }
        moment = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
        prompt = build_user_prompt(context, now=moment)
        header, payload = split_user_prompt(prompt)
        self.assertIn("Dados da execução desta análise:", header)
        self.assertIn("2026-12-16T12:00:00+00:00", header)
        self.assertIn("2026-12-16T09:00:00-03:00", header)
        self.assertIn("America/Sao_Paulo", header)
        self.assertIn("123e4567-e89b-42d3-a456-426614174000", header)
        self.assertEqual(payload, context)
        self.assertEqual(
            prompt.split(USER_PROMPT_JSON_MARKER + "\n", 1)[1],
            json.dumps(context, ensure_ascii=False, allow_nan=False),
        )

    def test_user_prompt_without_request_id_keeps_only_the_execution_data(self):
        from backend.prompts import build_user_prompt

        prompt = build_user_prompt({"snapshot": {}}, now=datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc))
        self.assertNotIn("- request_id:", prompt)
        self.assertIn("- fuso: America/Sao_Paulo", prompt)
        self.assertEqual(split_user_prompt(prompt)[1], {"snapshot": {}})

    def test_system_prompt_still_comes_from_the_versioned_file(self):
        from backend.prompts import PROMPT_VERSIONS, load_prompt

        decision = load_prompt("decision")
        self.assertEqual(PROMPT_VERSIONS["decision"], "market-decision-v13")
        self.assertTrue(decision.startswith("VERSION: market-decision-v13"))


if __name__ == "__main__":
    unittest.main()
