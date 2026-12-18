import asyncio
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx

from backend.openai_api import OpenAIApiClient, OpenAIApiError, validate_candidate, validate_news_analysis, validate_technical_interpretation


def candidate(action="BUY"):
    if action == "NO_SIGNAL":
        return {
            "action": action,
            "confidence": "low",
            "scenario": "Evidence is insufficient.",
        }
    return {
        "action": action,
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
            self.assertEqual(body["response_format"]["json_schema"]["schema"], DECISION_SCHEMA)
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
            return provider_response({"trend": "sideways", "momentum": "mixed", "summary": "Contexto misto."})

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
        self.assertEqual(set(result), {"action", "confidence", "scenario", "model_id"})

    def test_decision_schema_requires_only_direction_confidence_and_scenario(self):
        from backend.openai_api import DECISION_SCHEMA
        self.assertEqual(set(DECISION_SCHEMA["properties"]), {"action", "confidence", "scenario"})
        self.assertEqual(set(DECISION_SCHEMA["required"]), {"action", "confidence", "scenario"})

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
        self.assertEqual(PROMPT_VERSIONS["decision"], "market-decision-v10")
        prompt = load_prompt("decision")
        self.assertIn("at most 240 characters", prompt)
        self.assertIn("`entry_strictness`", prompt)
        self.assertIn("market-decision-v10", prompt)
        self.assertIn("Brazilian Portuguese", prompt)
        self.assertIn("do not return NO_SIGNAL merely because", prompt)
        self.assertIn("indicators actually supplied", prompt)
        self.assertIn("Do not propose or return prices", prompt)
        self.assertIn("configured stop distance", prompt)
        self.assertIn("MACROECONOMIC CONTEXT", prompt)
        self.assertIn("`macro_context`", prompt)
        self.assertIn("age_minutes", prompt)
        self.assertIn("it never defines the operation", prompt)

    def test_technical_summary_diagnostic_does_not_expose_model_text(self):
        base = {"trend": "sideways", "momentum": "mixed", "summary": "Resumo curto."}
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
        self.assertEqual(PROMPT_VERSIONS["technical_interpretation"], "technical-interpretation-v4")
        technical_prompt = load_prompt("technical_interpretation")
        self.assertIn("no máximo 180 caracteres", technical_prompt)
        self.assertIn("agnóstico aos indicadores", technical_prompt)
        self.assertIn("campos efetivamente fornecidos", technical_prompt)
        prompts = []

        def respond(request):
            body = json.loads(request.content)
            prompts.append(body["messages"][0]["content"])
            summary = "x" * 241 if len(prompts) == 1 else "Viés indefinido; sinais técnicos mistos."
            return provider_response({"trend": "unclear", "momentum": "mixed", "summary": summary})

        client = OpenAIApiClient(lambda: "secret-test-key", technical_model="test/technical", transport=httpx.MockTransport(respond))
        result = self.run_async(client.interpret_technical({"snapshot": {"candles": []}}))
        self.assertEqual(result["summary"], "Viés indefinido; sinais técnicos mistos.")
        self.assertEqual(len(prompts), 2)
        self.assertIn("exceeds 240 characters", prompts[1])

    def test_technical_interpretation_stops_after_two_invalid_summaries(self):
        calls = []

        def respond(_request):
            calls.append(1)
            return provider_response({"trend": "unclear", "momentum": "mixed", "summary": "private " + "x" * 241})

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

    def test_news_request_requires_schema_capable_provider(self):
        def respond(request):
            body = json.loads(request.content)
            self.assertEqual(body["provider"], {"require_parameters": True})
            self.assertEqual(body["response_format"]["type"], "json_schema")
            self.assertIn("Dados da execução desta análise:", body["messages"][1]["content"])
            self.assertEqual(len(body["tools"]), 2)
            self.assertEqual(body["tool_choice"], "required")
            return provider_response(macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            news_model="test/news-model",
            transport=httpx.MockTransport(respond),
        )
        result = self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}, "as_of": "2026-11-26T12:00:00Z"}))
        self.assertEqual(result["status"], "no_relevant_news")

    def test_news_returns_only_safe_server_tool_counts(self):
        response = httpx.Response(200, json={
            "model": "test/news", "choices": [{"message": {"content": json.dumps(
                macro_report("unavailable")
            )}}],
            "usage": {"server_tool_use": {"web_search_requests": 2, "web_fetch_requests": 0, "raw": "private tool output"}},
        })
        client = OpenAIApiClient(lambda: "secret", news_model="test/news", transport=httpx.MockTransport(lambda _request: response))
        result = self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(result["tool_use"], {"web_search_requests": 2, "web_fetch_requests": 0})
        self.assertNotIn("private", json.dumps(result))

    def test_news_reads_current_openrouter_tool_usage_shape(self):
        response = httpx.Response(200, json={
            "model": "test/news", "choices": [{"message": {"content": json.dumps(
                macro_report("unavailable")
            )}}],
            "usage": {"server_tool_use_details": {
                "web_search_requests": 1, "tool_calls_requested": 1,
                "tool_calls_executed": 1, "raw": "private tool output",
            }},
        })
        client = OpenAIApiClient(lambda: "secret", news_model="test/news", transport=httpx.MockTransport(lambda _request: response))
        result = self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(result["tool_use"], {"web_search_requests": 1})
        self.assertNotIn("private", json.dumps(result))

    def test_news_model_without_required_parameters_has_explicit_error(self):
        def unsupported(_request):
            return httpx.Response(404, json={
                "error": {"message": "No endpoints found that can handle the requested parameters"},
            })

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            news_model="test/news-model",
            transport=httpx.MockTransport(unsupported),
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(caught.exception.code, "model_parameters_unsupported")
        self.assertFalse(caught.exception.retryable)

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

    def test_news_agent_fails_closed_without_web_tools(self):
        client = OpenAIApiClient(
            lambda: "secret-test-key",
            news_model="test/news-model",
            base_url="https://llm.example.com/v1",
            transport=httpx.MockTransport(lambda _request: self.fail("request must not be sent")),
        )
        with self.assertRaises(OpenAIApiError) as caught:
            self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(caught.exception.code, "model_parameters_unsupported")
        self.assertFalse(caught.exception.retryable)

    def test_opencode_go_sends_session_header_and_go_dialect_body(self):
        from backend.openai_api import OPENCODE_GO_NEWS_TOOLS
        seen = {}

        def respond(request):
            seen["session"] = request.headers.get("x-opencode-session")
            body = json.loads(request.content)
            seen["body"] = body
            self.assertNotIn("provider", body)
            self.assertNotIn("max_tool_calls", body)
            self.assertEqual(body["tools"], OPENCODE_GO_NEWS_TOOLS)
            self.assertEqual(body["tool_choice"], "required")
            self.assertEqual(body["reasoning_effort"], "low")
            self.assertNotIn("max_tokens", body)
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            return provider_response(macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            news_model="test/news-model",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(respond),
        )
        self.assertTrue(client.opencode_go)
        self.assertFalse(client.openrouter_dialect)
        self.assertEqual(client.session_header_name, "x-opencode-session")
        result = self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(result["status"], "no_relevant_news")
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

    def test_opencode_go_retries_without_web_tools_when_search_rejected(self):
        bodies = []

        def respond(request):
            body = json.loads(request.content)
            bodies.append(body)
            if len(bodies) == 1:
                return httpx.Response(400, json={"error": {
                    "message": "web_search tool is not supported by this model",
                }})
            return provider_response(macro_report())

        client = OpenAIApiClient(
            lambda: "secret-test-key",
            news_model="test/news-model",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(respond),
        )
        result = self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(result["status"], "no_relevant_news")
        self.assertEqual(len(bodies), 2)
        self.assertIn("tools", bodies[0])
        self.assertNotIn("tools", bodies[1])
        self.assertNotIn("tool_choice", bodies[1])

    def test_opencode_go_reads_hosted_web_search_usage_counts(self):
        response = httpx.Response(200, json={
            "model": "test/news",
            "choices": [{"message": {"content": json.dumps(
                macro_report("unavailable")
            )}}],
            "usage": {"tool_usage": {"web_search": {"num_requests": 3, "raw": "private search payload"}}},
        })
        client = OpenAIApiClient(
            lambda: "secret",
            news_model="test/news",
            base_url="https://opencode.ai/inference/go/openai/v1",
            transport=httpx.MockTransport(lambda _request: response),
        )
        result = self.run_async(client.analyze_news({"instrument": {"logical_symbol": "WDO"}}))
        self.assertEqual(result["tool_use"], {"web_search_requests": 3})
        self.assertNotIn("private", json.dumps(result))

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

    def test_news_schema_error_reports_shape_without_content(self):
        with self.assertRaises(OpenAIApiError) as caught:
            validate_news_analysis({"status": "available", "private_value": "do not log"}, "WDO")
        self.assertEqual(caught.exception.code, "invalid_model_output")
        self.assertIn("missing fields: items, summary", caught.exception.message)
        self.assertNotIn("private_value", caught.exception.message)
        self.assertNotIn("do not log", caught.exception.message)

    def test_invalid_news_summary_is_rejected_without_fabrication(self):
        for summary in ("", None, "x" * 601):
            with self.subTest(summary_type=type(summary).__name__):
                with self.assertRaises(OpenAIApiError) as caught:
                    validate_news_analysis({"status": "no_relevant_news", "summary": summary, "items": []}, "WDO")
                self.assertEqual(caught.exception.code, "invalid_model_output")
                self.assertIn("summary", caught.exception.message)

    def test_news_item_requires_exact_fields_and_allowed_https_url(self):
        item = {
            "title": "Comunicado do Banco Central",
            "url": "https://www.bcb.gov.br/comunicados/teste",
            "published_at": None,
            "confirmation": "official_confirmation",
            "relevance": "high",
            "instrument_effect": "unclear",
            "fact_summary": "Comunicado oficial consultado.",
            "transmission_channel": "Pode afetar expectativas de juros.",
        }
        value = {"status": "available", "summary": "Resumo curto.", "items": [item]}
        result = validate_news_analysis(value, "WDO")
        self.assertEqual(result["items"][0]["source_name"], "www.bcb.gov.br")
        self.assertEqual(result["items"][0]["instrument"], "WDO")
        self.assertIsNone(validate_news_analysis({**value, "items": [{**item, "published_at": "2026-11-26"}]}, "WDO")["items"][0]["published_at"])
        for changed, diagnostic in (
            ({k: v for k, v in item.items() if k != "fact_summary"}, "fact_summary"),
            ({**item, "extra_comment": "private"}, "unexpected field count: 1"),
            ({**item, "url": "http://evil.example/fato"}, "allowed source"),
            ({**item, "title": ""}, "title"),
            ({**item, "instrument_effect": "pressure_up"}, "instrument effect"),
            ({**item, "transmission_channel": None}, "transmission_channel text (must be a string)"),
            ({**item, "transmission_channel": "  "}, "transmission_channel text (must be non-empty)"),
            ({**item, "transmission_channel": "x" * 301}, "transmission_channel text (exceeds 300 characters)"),
        ):
            with self.subTest(diagnostic=diagnostic), self.assertRaises(OpenAIApiError) as caught:
                validate_news_analysis({**value, "items": [changed]}, "WDO")
            self.assertIn(diagnostic, caught.exception.message)
            self.assertNotIn("private", caught.exception.message)

    def test_win_prompt_and_effect_are_instrument_specific(self):
        from backend.prompts import load_prompt
        self.assertIn("PREÇO DO WIN", load_prompt("news_analysis", instrument="WIN"))
        self.assertIn("PREÇO DO WDO", load_prompt("news_analysis", instrument="WDO"))
        self.assertIn("`transmission_channel`, 1–300", load_prompt("news_analysis", instrument="WIN"))
        self.assertNotIn("pressão sobre USD/BRL", load_prompt("news_analysis", instrument="WDO"))
        self.assertIn("páginas de especificação do contrato", load_prompt("news_analysis", instrument="WDO"))
        self.assertEqual(validate_news_analysis({"status": "no_relevant_news", "summary": "Nada relevante.", "items": []}, "WIN")["items"], [])

    def test_wdo_prompt_describes_the_structured_macro_report(self):
        from backend.prompts import load_prompt
        prompt = load_prompt("news_analysis", instrument="WDO")
        self.assertIn("macroeconomic-news-v10", prompt)
        self.assertIn("`assessment`", prompt)
        self.assertIn("`drivers`", prompt)
        self.assertIn("`events`", prompt)
        self.assertIn("`invalidators`", prompt)
        self.assertIn("`supports_upside`", prompt)
        self.assertIn("`fed_policy`", prompt)
        self.assertIn("`bcb_policy`", prompt)
        # The backend executes the search: the prompt describes its tools.
        self.assertIn("web_search", prompt)
        self.assertIn("web_fetch", prompt)
        self.assertIn("x_timeline", prompt)
        # The tiers of the monitored accounts and the surprise rule.
        self.assertIn("`wire`", prompt)
        self.assertIn("`rumor`", prompt)
        self.assertIn("REGRA DE OURO", prompt)
        self.assertIn("research_feedback", prompt)
        # The schedule belongs to the operator, not to the prompt.
        self.assertNotIn("Horário de início", prompt)
        # Social networks are searchable, but only as unverified rumours.
        self.assertIn("unverified_rumor", prompt)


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
        self.assertEqual(PROMPT_VERSIONS["decision"], "market-decision-v10")
        self.assertTrue(decision.startswith("VERSION: market-decision-v10"))


if __name__ == "__main__":
    unittest.main()
