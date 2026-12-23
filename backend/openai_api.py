"""OpenAI-compatible chat-completions client with fail-closed candidate validation.

The backend is provider agnostic: any service exposing an OpenAI-compatible
`POST {base}/chat/completions` endpoint can be used through `OPENAI_API_BASE_URL`.
OpenRouter is only the default base URL, not a code dependency.
"""

from __future__ import annotations

import json
import logging
import math
import re
import secrets
import string
from collections.abc import Collection
from datetime import datetime, timezone
from urllib.parse import urlsplit
from typing import Any, Callable

import httpx

from backend.config import (
    DEFAULT_OPENAI_API_BASE_URL,
    openai_api_base_url,
    openai_api_max_tokens,
    openai_api_model,
    openai_api_reasoning_effort,
    openai_api_session_header,
    openai_api_session_id_prefix,
    openai_api_timeout_seconds,
)
from backend.prompts import build_user_prompt, load_prompt
from backend.sources import (
    MACRO_CITABLE_DOMAINS,
    MACRO_NEWS_DOMAINS,
    MACRO_PRESS_DOMAINS,
    MACRO_PRIMARY_DOMAINS,
    MACRO_SOCIAL_DOMAINS,
)


logger = logging.getLogger(__name__)


# Server-side web research tools exist only in the OpenRouter dialect of the
# OpenAI API; other compatible providers do not understand these tool types.
OPENROUTER_HOSTS = ("openrouter.ai",)
# OpenCode Go speaks the same chat-completions API but with its own dialect:
# a mandatory session header, a hosted `web_search` tool and optional
# `reasoning_effort`/`max_tokens` generation parameters.
OPENCODE_GO_HOSTS = ("opencode.ai",)

# Session id sent in the custom session header: the configured prefix plus a
# random alphanumeric token (e.g. "ses_36a36w936asbgh"). A fresh token is
# generated for every provider request.
SESSION_TOKEN_LENGTH = 14
SESSION_TOKEN_ALPHABET = string.ascii_lowercase + string.digits


def chat_completions_url(base_url: str | None = None) -> str:
    base = (base_url or DEFAULT_OPENAI_API_BASE_URL).strip().rstrip("/")
    return base + "/chat/completions"


def _host_matches(base_url: str, names: tuple[str, ...]) -> bool:
    try:
        host = (urlsplit(base_url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == name or host.endswith("." + name) for name in names)


def supports_openrouter_extras(base_url: str) -> bool:
    """Return whether the configured base URL speaks the OpenRouter dialect."""
    return _host_matches(base_url, OPENROUTER_HOSTS)


def supports_opencode_go(base_url: str) -> bool:
    """Return whether the configured base URL speaks the OpenCode Go dialect."""
    return _host_matches(base_url, OPENCODE_GO_HOSTS)


def session_id() -> str:
    """Return the session id: the configured prefix plus a random token."""
    token = "".join(secrets.choice(SESSION_TOKEN_ALPHABET) for _ in range(SESSION_TOKEN_LENGTH))
    return f"{openai_api_session_id_prefix()}{token}"


DECISION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": ["BUY", "SELL", "NO_SIGNAL"]},
        "entry_type": {
            "type": "string",
            "enum": ["MARKET", "LIMIT", "STOP"],
            "description": "Execution tactic chosen from the request allowed_entry_types.",
        },
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "scenario": {"type": "string", "maxLength": 240},
    },
    "required": ["action", "entry_type", "confidence", "scenario"],
}
POSITION_FEEDBACK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": ["HOLD", "CLOSE"]},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "scenario": {"type": "string", "maxLength": 240},
    },
    "required": ["action", "confidence", "scenario"],
}
TECHNICAL_INTERPRETATION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "trend": {"type": "string", "enum": ["bullish", "bearish", "sideways", "unclear"]},
        "momentum": {"type": "string", "enum": ["positive", "negative", "mixed", "unclear"]},
        "saturation": {"type": "string", "enum": ["none", "overbought", "oversold", "exhaustion_up", "exhaustion_down"]},
        "structure": {"type": "string", "enum": ["top_formation", "bottom_formation", "breakout", "breakdown", "pullback", "range", "unclear"]},
        "support": {"type": ["number", "null"]},
        "resistance": {"type": ["number", "null"]},
        "entry_timing": {"type": "string", "enum": ["favorable", "wait_pullback", "extended", "avoid"]},
        "summary": {"type": "string", "maxLength": 240},
        "rationale": {"type": "string", "maxLength": 300},
    },
    "required": [
        "trend", "momentum", "saturation", "structure",
        "support", "resistance", "entry_timing", "summary", "rationale",
    ],
}

# The allowed source lists live in backend.sources; they are re-exported here
# so the historical import paths keep working.
__all__ = [
    "MACRO_NEWS_DOMAINS",
    "MACRO_PRESS_DOMAINS",
    "MACRO_CITABLE_DOMAINS",
    "MACRO_PRIMARY_DOMAINS",
    "MACRO_SOCIAL_DOMAINS",
    "OpenAIApiClient",
    "OpenAIApiError",
    "validate_macro_report",
]
# Structured macroeconomic report (v9). The report carries one aggregate
# assessment for the decision agent, the macro factors behind it, the
# economic calendar around it, and the verified sources — each with its own
# directional reading — it came from.
MACRO_REPORT_VERSION = "macroeconomic-report-v9"
MACRO_BIAS_VALUES = ("supports_upside", "supports_downside", "neutral", "unclear")
MACRO_EFFECT_VALUES = ("supports_upside", "supports_downside", "mixed", "unclear")
MACRO_FACTOR_VALUES = (
    "fed_policy", "bcb_policy", "inflation", "labor_us",
    "fiscal_br", "external_flows", "risk_sentiment", "other",
)
MACRO_HORIZON_VALUES = ("intraday", "session", "days")
MACRO_CONFIRMATION_VALUES = ("official_confirmation", "independently_reported", "single_report", "unverified_rumor")
MACRO_REPORT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "status": {"type": "string", "enum": ["available", "no_relevant_news", "unavailable"], "description": "Use exactly one enum value: available with drivers and sources, no_relevant_news after a completed research without a material fact, unavailable if the research failed."},
        "summary": {"type": "string", "maxLength": 600},
        "assessment": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "bias": {"type": "string", "enum": list(MACRO_BIAS_VALUES), "description": "Use exactly one enum value: supports_upside, supports_downside, neutral or unclear."},
                "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                "horizon": {"type": "string", "enum": list(MACRO_HORIZON_VALUES), "description": "Use exactly one enum value: intraday, session or days."},
                "attention": {"type": "string", "enum": ["low", "medium", "high"]},
                "rationale": {"type": "string", "maxLength": 300},
                "invalidators": {"type": "string", "maxLength": 200},
            },
            "required": ["bias", "confidence", "horizon", "attention", "rationale", "invalidators"],
        },
        "drivers": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "factor": {"type": "string", "enum": list(MACRO_FACTOR_VALUES)},
                    "direction": {"type": "string", "enum": list(MACRO_EFFECT_VALUES)},
                    "detail": {"type": "string", "maxLength": 300},
                    "channel": {"type": "string", "maxLength": 300},
                    "relevance": {"type": "string", "enum": ["high", "medium"]},
                },
                "required": ["factor", "direction", "detail", "channel", "relevance"],
            },
        },
        "events": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string", "maxLength": 120},
                    "time_brl": {"type": ["string", "null"]},
                    "state": {"type": "string", "enum": ["released", "upcoming"]},
                    "impact": {"type": "string", "enum": list(MACRO_EFFECT_VALUES)},
                    "expectation_vs_result": {"type": "string", "maxLength": 200},
                },
                "required": ["name", "time_brl", "state", "impact", "expectation_vs_result"],
            },
        },
        "sources": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string", "maxLength": 240},
                    "url": {"type": "string", "maxLength": 1000},
                    "published_at": {"type": ["string", "null"]},
                    "confirmation": {"type": "string", "enum": list(MACRO_CONFIRMATION_VALUES)},
                    "relevance": {"type": "string", "enum": ["high", "medium"]},
                    "direction": {"type": "string", "enum": list(MACRO_EFFECT_VALUES)},
                    "impact": {"type": "string", "enum": ["low", "medium", "high"]},
                    "channel": {"type": "string", "maxLength": 300},
                },
                "required": ["title", "url", "published_at", "confirmation", "relevance", "direction", "impact", "channel"],
            },
        },
    },
    "required": ["status", "summary", "assessment", "drivers", "events", "sources"],
}
# Keywords that identify a provider rejecting the requested parameters instead
# of a generic request failure. Only the classification is reported; the raw
# provider body is never echoed to logs or API responses.
_UNSUPPORTED_PARAMETER_MARKERS = (
    "response_format",
    "json_schema",
    "structured output",
    "no endpoints found that can handle the requested parameters",
    "tool_choice",
    "unsupported tool",
)


class OpenAIApiError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def resolve_allowed_entry_types(context: dict) -> list[str]:
    """Resolve the allowed entry types from decision context, defaulting to MARKET."""
    raw = None
    if isinstance(context, dict):
        raw = context.get("allowed_entry_types")
        snapshot = context.get("snapshot")
        if raw is None and isinstance(snapshot, dict) and isinstance(snapshot.get("preferences"), dict):
            raw = snapshot["preferences"].get("allowed_entry_types")
    if raw is None:
        return ["MARKET"]
    if (not isinstance(raw, list) or not raw or len(raw) > 3
            or any(not isinstance(item, str) or item not in ("MARKET", "LIMIT", "STOP") for item in raw)
            or len(set(raw)) != len(raw)):
        raise OpenAIApiError("invalid_model_output", "Decision context allowed_entry_types is invalid.", retryable=False)
    return list(raw)


def validate_candidate(value: Any, allowed_entry_types: list[str] | None = None) -> dict:
    if not isinstance(value, dict) or set(value) != set(DECISION_SCHEMA["properties"]):
        raise OpenAIApiError("invalid_model_output", "Model output does not match the required decision schema (action, entry_type, confidence, scenario).", retryable=False)
    action = value.get("action")
    if action not in ("BUY", "SELL", "NO_SIGNAL"):
        raise OpenAIApiError("invalid_model_output", "Model output contains an unsupported action.", retryable=False)
    entry_type = value.get("entry_type")
    if entry_type not in ("MARKET", "LIMIT", "STOP"):
        raise OpenAIApiError("invalid_model_output", "Decision entry_type must be MARKET, LIMIT or STOP.", retryable=False)
    if allowed_entry_types is not None and entry_type not in allowed_entry_types:
        raise OpenAIApiError(
            "invalid_model_output",
            "Decision entry_type is not in the allowed_entry_types configured for this request.",
            retryable=False,
        )
    if value.get("confidence") not in ("low", "medium", "high"):
        raise OpenAIApiError("invalid_model_output", "Model output contains an unsupported confidence value.", retryable=False)
    scenario = value.get("scenario")
    if not isinstance(scenario, str):
        raise OpenAIApiError("invalid_model_output", "Decision scenario must be a string.", retryable=False)
    if not scenario.strip():
        raise OpenAIApiError("invalid_model_output", "Decision scenario must be non-empty.", retryable=False)
    if len(scenario) > 240:
        raise OpenAIApiError("invalid_model_output", "Decision scenario exceeds 240 characters.", retryable=False)
    return value


def validate_position_feedback_candidate(value: Any) -> dict:
    if not isinstance(value, dict) or set(value) != set(POSITION_FEEDBACK_SCHEMA["properties"]):
        raise OpenAIApiError("invalid_model_output", "Position feedback output does not match the required schema.", retryable=False)
    action = value.get("action")
    if action not in ("HOLD", "CLOSE"):
        raise OpenAIApiError("invalid_model_output", "Position feedback action must be HOLD or CLOSE.", retryable=False)
    if value.get("confidence") not in ("low", "medium", "high"):
        raise OpenAIApiError("invalid_model_output", "Position feedback contains an unsupported confidence value.", retryable=False)
    scenario = value.get("scenario")
    if not isinstance(scenario, str):
        raise OpenAIApiError("invalid_model_output", "Position feedback scenario must be a string.", retryable=False)
    if not scenario.strip():
        raise OpenAIApiError("invalid_model_output", "Position feedback scenario must be non-empty.", retryable=False)
    if len(scenario) > 240:
        raise OpenAIApiError("invalid_model_output", "Position feedback scenario exceeds 240 characters.", retryable=False)
    return value


def _model_json(content: Any) -> Any:
    """Return the JSON object of a model answer, tolerating a code fence.

    Models often wrap the requested object in a markdown fence or add a short
    sentence around it; the contract is validated locally either way.
    """
    if not isinstance(content, str):
        return content
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*[ \t]*\r?\n?", "", text)
        text = re.sub(r"\r?\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    start = text.find("{")
    while start != -1:
        depth = 0
        for index in range(start, len(text)):
            character = text[index]
            if character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:index + 1])
                    except ValueError:
                        break
        start = text.find("{", start + 1)
    return None


# Sent once when a synthesized macro report fails the local validator: asks
# only for a corrected JSON answer from the same collected context.
MACRO_FORMAT_FEEDBACK = (
    "\n\nA resposta anterior foi rejeitada pelo validador do relatório: {diagnostic}. "
    "Corrija e retorne somente o objeto JSON exigido, respeitando todas as regras de "
    "consistência do schema e citando apenas URLs de páginas com status \"ok\"."
)

MACRO_PROBE_INSTRUCTION = (
    "Verificação de formato do agente macro. Não pesquise e não use ferramentas. "
    "Responda somente um JSON válido do relatório macro com status \"no_relevant_news\", "
    "summary curto em português, assessment com bias \"unclear\", confidence \"low\", "
    "horizon \"intraday\", attention \"low\" e rationale e invalidators não vazios, e "
    "drivers, events e sources como listas vazias []."
)


class OpenAIApiClient:
    def __init__(
        self,
        api_key_provider: Callable[[], str | None],
        *,
        model: str | None = None,
        macro_model: str | None = None,
        technical_model: str | None = None,
        position_feedback_model: str | None = None,
        timeout_seconds: float | None = None,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key_provider = api_key_provider
        self.model = model if model is not None else openai_api_model("decision")
        self.macro_model = macro_model if macro_model is not None else openai_api_model("macro_analysis")
        self.technical_model = (
            technical_model
            if technical_model is not None
            else (model if model is not None else openai_api_model("technical_interpretation"))
        )
        self.position_feedback_model = (
            position_feedback_model
            if position_feedback_model is not None
            else (model if model is not None else openai_api_model("position_feedback"))
        )
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else openai_api_timeout_seconds()
        self.base_url = (base_url if base_url is not None else openai_api_base_url()).strip().rstrip("/")
        self.transport = transport
        self.openrouter_dialect = supports_openrouter_extras(self.base_url)
        self.opencode_go = supports_opencode_go(self.base_url)
        self.session_header_name = openai_api_session_header(go_dialect=self.opencode_go)
        self.reasoning_effort = openai_api_reasoning_effort(go_dialect=self.opencode_go)
        self.max_tokens = openai_api_max_tokens()

    @staticmethod
    def _provider_error_message(response: httpx.Response) -> str:
        """Return the provider error text, or an empty string when unreadable."""
        try:
            message = response.json().get("error", {}).get("message", "")
        except (ValueError, TypeError, AttributeError):
            return ""
        return message if isinstance(message, str) else ""

    def _reject_unsupported_parameters(self, response: httpx.Response) -> None:
        if response.status_code not in (400, 404, 422):
            return
        provider_message = self._provider_error_message(response).lower()
        if not provider_message:
            return
        if any(marker in provider_message for marker in _UNSUPPORTED_PARAMETER_MARKERS):
            raise OpenAIApiError(
                "model_parameters_unsupported",
                "The configured model does not support the requested structured output or tools.",
                retryable=False,
            )

    async def _complete(self, context: dict, *, agent: str, model: str, schema: dict, prompt: str, schema_name: str,
                        validator: Callable[[Any], dict] | None = None) -> dict:
        api_key = self.api_key_provider()
        if not api_key:
            raise OpenAIApiError("provider_key_missing", "The provider API key is not configured.", retryable=False)
        if not model:
            setting_by_agent = {
                "macro_analysis": "OPENAI_MODEL_MACRO_ANALYSIS",
                "technical_interpretation": "OPENAI_MODEL_TECHNICAL_INTERPRETATION",
                "decision": "OPENAI_MODEL_DECISION",
                "position_feedback": "OPENAI_MODEL_POSITION_FEEDBACK",
            }
            setting_name = setting_by_agent[agent]
            raise OpenAIApiError("model_not_configured", f"{setting_name} is not configured.", retryable=False)
        body = {
            "model": model,
            "temperature": 0,
            "stream": False,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": build_user_prompt(context)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        }
        # Optional generation parameters: rejected providers get one retry
        # without them instead of failing the call (see _strip_rejected_parameters).
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        if self.max_tokens is not None:
            body["max_tokens"] = self.max_tokens
        if self.openrouter_dialect:
            # OpenRouter-only routing hint: refuse endpoints that cannot honour
            # the requested structured output parameters.
            body["provider"] = {"require_parameters": True}
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if self.session_header_name:
            headers[self.session_header_name] = session_id()
        response = await self._post(headers, body, agent=agent)
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, TypeError, KeyError, IndexError):
            raise OpenAIApiError("invalid_model_output", "The LLM provider response did not contain structured JSON.", retryable=False) from None
        candidate = _model_json(content)
        if agent == "decision":
            result = validate_candidate(candidate, resolve_allowed_entry_types(context))
        elif agent == "position_feedback":
            result = validate_position_feedback_candidate(candidate)
        elif agent == "technical_interpretation":
            result = validate_technical_interpretation(candidate)
        elif validator is not None:
            result = validator(candidate)
        else:
            raise OpenAIApiError("invalid_model_output", "Model output validator is missing.", retryable=False)
        result["model_id"] = payload.get("model", model)
        return result

    async def _post(self, headers: dict, body: dict, *, agent: str) -> httpx.Response:
        """POST once per attempt, retrying after stripping rejected parameters.

        Each 400/404/422 names the parameters or features the provider refused;
        those are removed from the body and the request is retried. On the
        OpenCode Go dialect this also covers the structured-output fallback
        (prompt-enforced JSON); every fallback output still passes the local
        fail-closed validators.
        """
        while True:
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                    response = await client.post(chat_completions_url(self.base_url), headers=headers, json=body)
            except httpx.TimeoutException as exc:
                raise OpenAIApiError("provider_timeout", "The LLM provider request timed out.", retryable=True) from exc
            except httpx.HTTPError as exc:
                raise OpenAIApiError("provider_unavailable", "The LLM provider could not be reached.", retryable=True) from exc
            if response.status_code < 200 or response.status_code >= 300:
                if response.status_code in (400, 404, 422) and self._strip_rejected_parameters(response, body, agent=agent):
                    continue
                self._reject_unsupported_parameters(response)
                retryable = response.status_code == 429 or response.status_code >= 500
                detail = f"LLM provider returned HTTP {response.status_code}."
                if response.status_code == 429:
                    try:
                        error = response.json().get("error", {})
                        metadata = error.get("metadata", {}) if isinstance(error, dict) else {}
                        limit_source = metadata.get("limit_source") if isinstance(metadata, dict) else None
                    except (ValueError, TypeError, AttributeError):
                        limit_source = None
                    if isinstance(limit_source, str) and re.fullmatch(r"[a-z0-9_]{1,80}", limit_source):
                        detail = f"LLM provider returned HTTP 429 (limit_source={limit_source})."
                raise OpenAIApiError("provider_unavailable", detail, retryable=retryable)
            return response

    def _strip_rejected_parameters(self, response: httpx.Response, body: dict, *, agent: str) -> bool:
        """Remove parameters the provider refused; return True when retrying."""
        message = self._provider_error_message(response).lower()
        if not message:
            return False
        stripped = False
        for parameter in ("reasoning_effort", "max_tokens", "temperature"):
            if parameter in message and parameter in body:
                body.pop(parameter)
                stripped = True
        if self.opencode_go and "response_format" in body and any(
            marker in message for marker in ("response_format", "json_schema", "structured output")
        ):
            body.pop("response_format")
            stripped = True
        return stripped

    async def analyze_macro(
        self,
        context: dict,
        *,
        allowed_source_urls: Collection[str] | None = None,
    ) -> tuple[dict, int]:
        """Synthesize one macro report from backend-collected data, without tools.

        Returns ``(report, llm_calls)``: one synthesis call plus at most one
        retry when the model output fails the fail-closed report validator.
        """
        instrument = context.get("instrument", {}).get("logical_symbol")
        if instrument not in ("WIN", "WDO"):
            raise OpenAIApiError("invalid_model_output", "A WIN or WDO instrument is required for macro analysis.", retryable=False)
        base_prompt = load_prompt("macro_analysis", instrument=instrument)

        def validate(candidate: Any) -> dict:
            return validate_macro_report(candidate, instrument, allowed_source_urls=allowed_source_urls)

        async def run(prompt: str) -> dict:
            return await self._complete(
                context,
                agent="macro_analysis",
                model=self.macro_model,
                schema=MACRO_REPORT_SCHEMA,
                prompt=prompt,
                schema_name="macroeconomic_report",
                validator=validate,
            )

        try:
            return await run(base_prompt), 1
        except OpenAIApiError as exc:
            if exc.code != "invalid_model_output":
                raise
            logger.warning(
                "Macro analysis invalid output; retrying once instrument=%s diagnostic=%s",
                instrument, exc.message,
            )
            retry_prompt = base_prompt + MACRO_FORMAT_FEEDBACK.format(diagnostic=exc.message)
        result = await run(retry_prompt)
        return result, 2

    async def probe_macro_model(self) -> dict:
        """Verify the macro model answers valid report JSON without tools."""
        result = await self._complete(
            {"instrument": {"logical_symbol": "WDO"}, "preflight": True},
            agent="macro_analysis",
            model=self.macro_model,
            schema=MACRO_REPORT_SCHEMA,
            prompt=MACRO_PROBE_INSTRUCTION,
            schema_name="macroeconomic_report",
            validator=lambda candidate: validate_macro_report(candidate, "WDO", allowed_source_urls=set()),
        )
        return {"supported": True, "model": result["model_id"], "detail": f"O modelo {result['model_id']} respondeu JSON válido no schema do relatório macro (sem ferramentas)."}

    async def interpret_technical(self, context: dict) -> dict:
        prompt = load_prompt("technical_interpretation")

        async def complete_with_prompt(instructions: str) -> dict:
            return await self._complete(
                context,
                agent="technical_interpretation",
                model=self.technical_model,
                schema=TECHNICAL_INTERPRETATION_SCHEMA,
                prompt=instructions,
                schema_name="technical_interpretation",
            )

        try:
            return await complete_with_prompt(prompt)
        except OpenAIApiError as exc:
            if exc.code != "invalid_model_output":
                raise
            corrected_prompt = (
                prompt + "\n\nA resposta anterior foi rejeitada por formato: " + exc.message +
                " Retorne novamente apenas o JSON exigido, com summary de 1 a 240 caracteres "
                "e rationale de 1 a 300 caracteres, ambos em português."
            )
            return await complete_with_prompt(corrected_prompt)

    async def decide(self, context: dict) -> dict:
        allowed_types = resolve_allowed_entry_types(context)
        schema = {
            **DECISION_SCHEMA,
            "properties": {
                **DECISION_SCHEMA["properties"],
                "entry_type": {
                    **DECISION_SCHEMA["properties"]["entry_type"],
                    "enum": list(allowed_types),
                },
            },
        }
        prompt = load_prompt("decision")
        try:
            return await self._complete(
                context,
                agent="decision",
                model=self.model,
                schema=schema,
                prompt=prompt,
                schema_name="trading_decision_candidate",
            )
        except OpenAIApiError as exc:
            if exc.code != "invalid_model_output":
                raise
            corrected_prompt = (
                prompt + "\n\nA resposta anterior foi rejeitada por formato ou tipo não permitido: " + exc.message +
                " Retorne novamente apenas o JSON exigido com action (BUY, SELL ou NO_SIGNAL), entry_type "
                f"obrigatoriamente em {json.dumps(allowed_types)}, confidence (low, medium ou high) e scenario "
                "em português com 1 a 240 caracteres, sem nenhuma chave adicional."
            )
            return await self._complete(
                context,
                agent="decision",
                model=self.model,
                schema=schema,
                prompt=corrected_prompt,
                schema_name="trading_decision_candidate",
            )

    async def review_position(self, context: dict) -> dict:
        prompt = load_prompt("position_feedback")

        async def complete_with_prompt(instructions: str) -> dict:
            return await self._complete(
                context,
                agent="position_feedback",
                model=self.position_feedback_model,
                schema=POSITION_FEEDBACK_SCHEMA,
                prompt=instructions,
                schema_name="position_feedback_review",
            )

        try:
            return await complete_with_prompt(prompt)
        except OpenAIApiError as exc:
            if exc.code != "invalid_model_output":
                raise
            corrected_prompt = (
                prompt + "\n\nA resposta anterior foi rejeitada por formato: " + exc.message +
                " Retorne novamente apenas o JSON exigido com action (HOLD ou CLOSE), confidence "
                "(low, medium ou high) e scenario em português com 1 a 240 caracteres."
            )
            return await complete_with_prompt(corrected_prompt)


def validate_technical_interpretation(value: Any) -> dict:
    if not isinstance(value, dict) or set(value) != set(TECHNICAL_INTERPRETATION_SCHEMA["properties"]):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation does not match the required schema.", retryable=False)
    if value.get("trend") not in ("bullish", "bearish", "sideways", "unclear"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains an unsupported trend.", retryable=False)
    if value.get("momentum") not in ("positive", "negative", "mixed", "unclear"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains unsupported momentum.", retryable=False)
    if value.get("saturation") not in ("none", "overbought", "oversold", "exhaustion_up", "exhaustion_down"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains unsupported saturation.", retryable=False)
    if value.get("structure") not in ("top_formation", "bottom_formation", "breakout", "breakdown", "pullback", "range", "unclear"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains unsupported structure.", retryable=False)
    if value.get("entry_timing") not in ("favorable", "wait_pullback", "extended", "avoid"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains unsupported entry_timing.", retryable=False)
    for field in ("support", "resistance"):
        level = value.get(field)
        if level is not None and (
            isinstance(level, bool)
            or not isinstance(level, (int, float))
            or not math.isfinite(level)
            or level <= 0
        ):
            raise OpenAIApiError("invalid_model_output", f"Technical interpretation {field} must be a positive finite number or null.", retryable=False)
    if value["support"] is not None and value["resistance"] is not None and value["support"] > value["resistance"]:
        raise OpenAIApiError("invalid_model_output", "Technical interpretation support must not exceed resistance.", retryable=False)
    summary = value.get("summary")
    if not isinstance(summary, str):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation summary must be a string.", retryable=False)
    if not summary.strip():
        raise OpenAIApiError("invalid_model_output", "Technical interpretation summary must be non-empty.", retryable=False)
    if len(summary) > 240:
        raise OpenAIApiError("invalid_model_output", "Technical interpretation summary exceeds 240 characters.", retryable=False)
    rationale = value.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise OpenAIApiError("invalid_model_output", "Technical interpretation rationale must be a non-empty string.", retryable=False)
    if len(rationale) > 300:
        raise OpenAIApiError("invalid_model_output", "Technical interpretation rationale exceeds 300 characters.", retryable=False)
    return value


def _macro_source_host(url: object) -> tuple[str, bool]:
    """Return the verified host of a macro source and its official flag.

    Social networks are rejected: they are not on the allowed source list.
    """
    try:
        parsed_url = urlsplit(url if isinstance(url, str) else "")
    except ValueError:
        parsed_url = urlsplit("")
    host = (parsed_url.hostname or "").lower()
    citable = any(host == domain or host.endswith("." + domain) for domain in MACRO_CITABLE_DOMAINS)
    if parsed_url.scheme != "https" or parsed_url.username or parsed_url.password or not citable:
        raise OpenAIApiError(
            "invalid_model_output",
            "A macroeconomic source URL is outside the allowed source list.",
            retryable=False,
        )
    primary = any(host == domain or host.endswith("." + domain) for domain in MACRO_PRIMARY_DOMAINS)
    return host, primary


def _macro_text(value: object, field: str, limit: int, *, allow_empty: bool = False) -> str:
    """Validate a bounded text field of the macroeconomic report."""
    if not isinstance(value, str):
        raise OpenAIApiError("invalid_model_output", f"A macroeconomic report {field} must be a string.", retryable=False)
    if not value.strip() and not allow_empty:
        raise OpenAIApiError("invalid_model_output", f"A macroeconomic report {field} must be non-empty.", retryable=False)
    if len(value) > limit:
        raise OpenAIApiError("invalid_model_output", f"A macroeconomic report {field} exceeds {limit} characters.", retryable=False)
    return value


def _macro_timestamp(value: object) -> str | None:
    """Return an ISO 8601 timestamp with timezone, or None when unverified."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_macro_report(
    value: Any,
    instrument: str | None = None,
    *,
    allowed_source_urls: Collection[str] | None = None,
) -> dict:
    """Validate the structured macroeconomic report (v9) fail-closed."""
    if instrument not in ("WIN", "WDO"):
        raise OpenAIApiError("invalid_model_output", "A WIN or WDO instrument is required for macro research.", retryable=False)
    expected = set(MACRO_REPORT_SCHEMA["properties"])
    if not isinstance(value, dict) or set(value) != expected:
        if isinstance(value, dict):
            missing = ", ".join(sorted(expected - set(value))) or "none"
            extra_count = len(set(value) - expected)
            detail = f"missing fields: {missing}; unexpected field count: {extra_count}"
        else:
            detail = f"output type: {type(value).__name__}"
        raise OpenAIApiError("invalid_model_output", f"Macroeconomic report output does not match the required schema ({detail}).", retryable=False)
    status = value["status"]
    if status not in ("available", "no_relevant_news", "unavailable"):
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report contains an unsupported status.", retryable=False)
    summary = _macro_text(value["summary"], "summary", 600)

    assessment = value["assessment"]
    assessment_keys = set(MACRO_REPORT_SCHEMA["properties"]["assessment"]["properties"])
    if not isinstance(assessment, dict) or set(assessment) != assessment_keys:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report assessment does not match the required schema.", retryable=False)
    if assessment["bias"] not in MACRO_BIAS_VALUES:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report assessment contains an unsupported bias.", retryable=False)
    if assessment["confidence"] not in ("low", "medium", "high"):
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report assessment contains an unsupported confidence.", retryable=False)
    if assessment["horizon"] not in MACRO_HORIZON_VALUES:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report assessment contains an unsupported horizon.", retryable=False)
    if assessment["attention"] not in ("low", "medium", "high"):
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report assessment contains an unsupported attention level.", retryable=False)
    rationale = _macro_text(assessment["rationale"], "rationale", 300)
    invalidators = _macro_text(assessment["invalidators"], "invalidators", 200)

    drivers = value["drivers"]
    driver_keys = set(MACRO_REPORT_SCHEMA["properties"]["drivers"]["items"]["properties"])
    if not isinstance(drivers, list) or len(drivers) > 3:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report drivers are invalid.", retryable=False)
    normalized_drivers = []
    for index, driver in enumerate(drivers):
        if not isinstance(driver, dict) or set(driver) != driver_keys:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report driver {index} does not match the required schema.", retryable=False)
        if driver["factor"] not in MACRO_FACTOR_VALUES:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report driver {index} has an unsupported factor.", retryable=False)
        if driver["direction"] not in MACRO_EFFECT_VALUES:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report driver {index} has an unsupported direction.", retryable=False)
        if driver["relevance"] not in ("high", "medium"):
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report driver {index} has an unsupported relevance.", retryable=False)
        detail = _macro_text(driver["detail"], "driver detail", 300)
        channel = _macro_text(driver["channel"], "driver channel", 300)
        normalized_drivers.append({**driver, "detail": detail, "channel": channel})

    events = value["events"]
    event_keys = set(MACRO_REPORT_SCHEMA["properties"]["events"]["items"]["properties"])
    if not isinstance(events, list) or len(events) > 3:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report events are invalid.", retryable=False)
    normalized_events = []
    for index, event in enumerate(events):
        if not isinstance(event, dict) or set(event) != event_keys:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report event {index} does not match the required schema.", retryable=False)
        name = _macro_text(event["name"], "event name", 120)
        if event["state"] not in ("released", "upcoming"):
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report event {index} has an unsupported state.", retryable=False)
        if event["impact"] not in MACRO_EFFECT_VALUES:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report event {index} has an unsupported impact.", retryable=False)
        time_brl = event["time_brl"]
        if time_brl is not None:
            time_brl = _macro_text(time_brl, "event time_brl", 40)
        expectation = _macro_text(event["expectation_vs_result"], "event expectation_vs_result", 200, allow_empty=True)
        normalized_events.append({**event, "name": name, "time_brl": time_brl, "expectation_vs_result": expectation})

    sources = value["sources"]
    source_keys = set(MACRO_REPORT_SCHEMA["properties"]["sources"]["items"]["properties"])
    if not isinstance(sources, list) or len(sources) > 6:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic report sources are invalid.", retryable=False)
    normalized_sources = []
    for index, source in enumerate(sources):
        if not isinstance(source, dict) or set(source) != source_keys:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report source {index} does not match the required schema.", retryable=False)
        title = _macro_text(source["title"], "source title", 240)
        if isinstance(source["url"], str) and len(source["url"]) > 1000:
            raise OpenAIApiError("invalid_model_output", "A macroeconomic source URL exceeds 1000 characters.", retryable=False)
        host, is_primary = _macro_source_host(source["url"])
        if allowed_source_urls is not None and source["url"] not in allowed_source_urls:
            raise OpenAIApiError(
                "invalid_model_output",
                f"Macroeconomic report source {index} cites a URL that was not opened and read in this run.",
                retryable=False,
            )
        if source["confirmation"] not in MACRO_CONFIRMATION_VALUES:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report source {index} has an unsupported confirmation level.", retryable=False)
        if source["relevance"] not in ("high", "medium"):
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report source {index} has an unsupported relevance.", retryable=False)
        if source["direction"] not in MACRO_EFFECT_VALUES:
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report source {index} has an unsupported direction.", retryable=False)
        if source["impact"] not in ("low", "medium", "high"):
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic report source {index} has an unsupported impact level.", retryable=False)
        channel = _macro_text(source["channel"], "source channel", 300)
        source_type = "primary_official" if is_primary else "financial_news"
        normalized_sources.append({
            **source, "title": title, "published_at": _macro_timestamp(source["published_at"]),
            "channel": channel, "source_name": host, "source_type": source_type,
            "rumor_only": False, "instrument": instrument,
        })

    if status == "available":
        if not normalized_drivers:
            raise OpenAIApiError("invalid_model_output", "An available macroeconomic report must include at least one driver.", retryable=False)
        if not normalized_sources:
            raise OpenAIApiError("invalid_model_output", "An available macroeconomic report must include at least one source.", retryable=False)
    elif normalized_drivers or normalized_events or normalized_sources:
        raise OpenAIApiError("invalid_model_output", "A non-available macroeconomic report must not include drivers, events or sources.", retryable=False)

    bias = assessment["bias"]
    confidence = assessment["confidence"]
    if status == "no_relevant_news" and (bias != "unclear" or confidence != "low"):
        raise OpenAIApiError("invalid_model_output", "A macroeconomic report without a relevant fact must be unclear with low confidence.", retryable=False)
    if bias == "unclear" and confidence != "low":
        raise OpenAIApiError("invalid_model_output", "An unclear macroeconomic bias cannot carry confidence above low.", retryable=False)
    if confidence == "high":
        if bias not in ("supports_upside", "supports_downside"):
            raise OpenAIApiError("invalid_model_output", "High macroeconomic confidence requires a directional bias.", retryable=False)
        strong_drivers = [driver for driver in normalized_drivers if driver["relevance"] == "high"]
        if len(strong_drivers) < 2:
            raise OpenAIApiError("invalid_model_output", "High macroeconomic confidence requires at least two high-relevance drivers.", retryable=False)
        conflicting = "supports_downside" if bias == "supports_upside" else "supports_upside"
        if any(driver["direction"] == conflicting for driver in normalized_drivers):
            raise OpenAIApiError("invalid_model_output", "High macroeconomic confidence cannot coexist with a conflicting driver.", retryable=False)
    if bias in ("supports_upside", "supports_downside"):
        # Opposing high-relevance drivers mean the evidence cannot be weighed
        # into one direction: the reading must be a conflict (unclear) or a
        # declared stagnation (neutral), never a directional bias.
        upside = any(driver["direction"] == "supports_upside" and driver["relevance"] == "high" for driver in normalized_drivers)
        downside = any(driver["direction"] == "supports_downside" and driver["relevance"] == "high" for driver in normalized_drivers)
        if upside and downside:
            raise OpenAIApiError("invalid_model_output", "Opposing high-relevance drivers forbid a directional macroeconomic bias.", retryable=False)

    return {
        **value,
        "summary": summary,
        "assessment": {**assessment, "rationale": rationale, "invalidators": invalidators},
        "drivers": normalized_drivers,
        "events": normalized_events,
        "sources": normalized_sources,
    }
