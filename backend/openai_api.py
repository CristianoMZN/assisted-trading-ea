"""OpenAI-compatible chat-completions client with fail-closed candidate validation.

The backend is provider agnostic: any service exposing an OpenAI-compatible
`POST {base}/chat/completions` endpoint can be used through `OPENAI_API_BASE_URL`.
OpenRouter is only the default base URL, not a code dependency.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import string
from datetime import datetime, timezone
from urllib.parse import urlsplit
from typing import Any, Callable

import httpx

from backend.config import (
    DEFAULT_OPENAI_API_BASE_URL,
    openai_api_base_url,
    openai_api_macro_analyst_model,
    openai_api_max_tokens,
    openai_api_model,
    openai_api_reasoning_effort,
    openai_api_session_header,
    openai_api_session_id_prefix,
    openai_api_timeout_seconds,
)
from backend.prompts import build_user_prompt, load_prompt
from backend.research import (
    RESEARCH_TOOLS,
    SEARCH_LANGUAGES,
    SEARCH_TIME_RANGES,
    SearchError,
)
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
        "summary": {"type": "string", "maxLength": 240},
    },
    "required": ["trend", "momentum", "summary"],
}
NEWS_ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "status": {"type": "string", "enum": ["available", "no_relevant_news", "unavailable"], "description": "Use exactly one enum value: available with items, no_relevant_news after a completed empty search, unavailable if research failed."},
        "summary": {"type": "string", "maxLength": 600},
        "items": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string", "maxLength": 240},
                    "url": {"type": "string", "maxLength": 1000},
                    "published_at": {"type": ["string", "null"]},
                    "confirmation": {"type": "string", "enum": ["official_confirmation", "independently_reported", "single_report", "unverified_rumor"], "description": "Use exactly one enum value. Official primary source, independent corroboration, one attributed report, or unverified rumor respectively."},
                    "relevance": {"type": "string", "enum": ["high", "medium"]},
                    "instrument_effect": {"type": "string", "enum": ["supports_upside", "supports_downside", "mixed", "unclear"]},
                    "fact_summary": {"type": "string", "maxLength": 500},
                    "transmission_channel": {"type": "string", "maxLength": 300},
                },
                "required": ["title", "url", "published_at", "confirmation", "relevance", "instrument_effect", "fact_summary", "transmission_channel"],
            },
        },
    },
    "required": ["status", "summary", "items"],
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
    "validate_news_analysis",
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
MACRO_NEWS_TOOLS = [
    {
        "type": "openrouter:web_search",
        "parameters": {
            "engine": "exa",
            "mode": "fast",
            "max_results": 4,
            "max_uses": 3,
            "max_total_results": 8,
            "search_context_size": "low",
            "allowed_domains": MACRO_NEWS_DOMAINS,
        },
    },
    {
        "type": "openrouter:web_fetch",
        "parameters": {
            "engine": "openrouter",
            "max_uses": 4,
            "max_content_tokens": 3500,
            "allowed_domains": MACRO_NEWS_DOMAINS,
        },
    },
]

# OpenCode Go exposes hosted web search as a bare tool type; it does not
# understand the OpenRouter tool dialect or its parameter envelope.
OPENCODE_GO_NEWS_TOOLS = [{"type": "web_search"}]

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


def _safe_tool_counts(source: dict, names: tuple[str, ...]) -> dict:
    return {
        name: count for name in names
        if isinstance((count := source.get(name)), int) and not isinstance(count, bool) and count >= 0
    }


def _extract_tool_use_counts(usage: Any) -> dict | None:
    """Return safe hosted web-research counts from a usage payload, or None.

    OpenRouter reports server tool usage under ``server_tool_use(_details)``;
    OpenCode Go reports hosted search under ``tool_usage.web_search.num_requests``
    (with the same shape at the usage root on some gateways). Absence means the
    provider did not report counts — never a fabricated zero.
    """
    if not isinstance(usage, dict):
        return None
    # Current OpenRouter responses use server_tool_use_details; keep the older
    # field for responses recorded by previous versions.
    for key in ("server_tool_use_details", "server_tool_use"):
        legacy = usage.get(key)
        if isinstance(legacy, dict):
            counts = _safe_tool_counts(legacy, ("web_search_requests", "web_fetch_requests"))
            if counts:
                return counts
    candidates = [usage.get("web_search")]
    tool_usage = usage.get("tool_usage")
    if isinstance(tool_usage, dict):
        candidates.insert(0, tool_usage.get("web_search"))
    for candidate in candidates:
        if isinstance(candidate, dict):
            count = candidate.get("num_requests")
            if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
                return {"web_search_requests": count}
    return None


def validate_candidate(value: Any) -> dict:
    if not isinstance(value, dict) or set(value) != set(DECISION_SCHEMA["properties"]):
        raise OpenAIApiError("invalid_model_output", "Model output does not match the required decision schema.", retryable=False)
    action = value.get("action")
    if action not in ("BUY", "SELL", "NO_SIGNAL"):
        raise OpenAIApiError("invalid_model_output", "Model output contains an unsupported action.", retryable=False)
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


# Closes the collection phase and opens the consolidation turn: the model
# stops using the web tools and turns the collected evidence into the final
# report.
CONSOLIDATION_INSTRUCTION = (
    "FASE DE CONSOLIDAÇÃO: a coleta terminou. Nenhuma ferramenta está disponível. "
    "Produza agora o relatório final a partir exclusivamente das buscas e das "
    "páginas abertas nesta conversa, além do contexto anexado. Retorne somente o "
    "objeto JSON do relatório estruturado, com a leitura individual de cada fonte "
    "(direction, impact e channel) e o assessment agregado do conjunto. Não invente "
    "fato, fonte, horário ou URL que não tenha aparecido em uma página aberta."
)

# Instructs the consolidation retry when its answer failed the report schema.
CONSOLIDATION_FORMAT_FEEDBACK = (
    "A consolidação anterior foi rejeitada por formato: {diagnostic}. Retorne "
    "somente o objeto JSON exigido pelo relatório estruturado, sem reabrir a coleta."
)


class OpenAIApiClient:
    def __init__(
        self,
        api_key_provider: Callable[[], str | None],
        *,
        model: str | None = None,
        news_model: str | None = None,
        technical_model: str | None = None,
        analyst_model: str | None = None,
        timeout_seconds: float | None = None,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key_provider = api_key_provider
        self.model = model if model is not None else openai_api_model("decision")
        self.news_model = news_model if news_model is not None else openai_api_model("news_analysis")
        self.technical_model = (
            technical_model
            if technical_model is not None
            else (model if model is not None else openai_api_model("technical_interpretation"))
        )
        # Consolidation model of the macro research: empty follows the research
        # model, so a single-model installation keeps working unchanged.
        self.macro_analyst_model = (
            analyst_model
            if analyst_model is not None
            else openai_api_macro_analyst_model()
        ) or self.news_model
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
                        validator: Callable[[Any, str | None], dict] | None = None) -> dict:
        api_key = self.api_key_provider()
        if not api_key:
            raise OpenAIApiError("provider_key_missing", "The provider API key is not configured.", retryable=False)
        if not model:
            setting_by_agent = {
                "news_analysis": "OPENAI_MODEL_NEWS_ANALYSIS",
                "technical_interpretation": "OPENAI_MODEL_TECHNICAL_INTERPRETATION",
                "decision": "OPENAI_MODEL_DECISION",
            }
            setting_name = setting_by_agent[agent]
            raise OpenAIApiError("model_not_configured", f"{setting_name} is not configured.", retryable=False)
        if agent == "news_analysis" and not (self.openrouter_dialect or self.opencode_go):
            raise OpenAIApiError(
                "model_parameters_unsupported",
                "The news agent requires a provider exposing web research tools (OpenRouter or OpenCode Go dialect).",
                retryable=False,
            )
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
            # the requested structured output and tools.
            body["provider"] = {"require_parameters": True}
        if agent == "news_analysis":
            body["tools"] = MACRO_NEWS_TOOLS if self.openrouter_dialect else list(OPENCODE_GO_NEWS_TOOLS)
            body["tool_choice"] = "required"
            if self.openrouter_dialect:
                # OpenRouter-only budget for server-side tool rounds.
                body["max_tool_calls"] = 7
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if self.session_header_name:
            headers[self.session_header_name] = session_id()
        response = await self._post(headers, body, agent=agent)
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            candidate = json.loads(content) if isinstance(content, str) else content
        except (ValueError, TypeError, KeyError, IndexError):
            raise OpenAIApiError("invalid_model_output", "The LLM provider response did not contain structured JSON.", retryable=False) from None
        if agent == "decision":
            result = validate_candidate(candidate)
        elif agent == "technical_interpretation":
            result = validate_technical_interpretation(candidate)
        else:
            instrument = context.get("instrument", {}).get("logical_symbol")
            if validator is not None:
                result = validator(candidate, instrument)
            else:
                result = validate_news_analysis(candidate, instrument=instrument)
            counts = _extract_tool_use_counts(payload.get("usage") if isinstance(payload, dict) else None)
            if counts:
                result["tool_use"] = counts
        result["model_id"] = payload.get("model", model)
        return result

    async def _post(self, headers: dict, body: dict, *, agent: str) -> httpx.Response:
        """POST once per attempt, retrying after stripping rejected parameters.

        Each 400/404/422 names the parameters or features the provider refused;
        those are removed from the body and the request is retried. On the
        OpenCode Go dialect this also covers the structured-output and web-tool
        fallbacks (prompt-enforced JSON, RSS-only research); every fallback
        output still passes the local fail-closed validators.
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
        if self.opencode_go and agent == "news_analysis" and "tools" in body and (
            "tool" in message or "web_search" in message
        ):
            body.pop("tools")
            body.pop("tool_choice", None)
            body.pop("max_tool_calls", None)
            stripped = True
        return stripped

    async def analyze_news(self, context: dict) -> dict:
        instrument = context.get("instrument", {}).get("logical_symbol")
        if instrument == "WDO":
            # WDO already runs the structured macroeconomic report (v9).
            return await self._complete(
                context,
                agent="news_analysis",
                model=self.news_model,
                schema=MACRO_REPORT_SCHEMA,
                prompt=load_prompt("news_analysis", instrument="WDO"),
                schema_name="macroeconomic_report",
                validator=validate_macro_report,
            )
        # WIN keeps the legacy news research until its own prompt is rewritten.
        return await self._complete(
            context,
            agent="news_analysis",
            model=self.news_model,
            schema=NEWS_ANALYSIS_SCHEMA,
            prompt=load_prompt("news_analysis", instrument="WIN"),
            schema_name="macroeconomic_news_analysis",
            validator=validate_news_analysis,
        )

    async def probe_research_tools(self) -> dict:
        """Return whether the configured macro model emits web tool calls."""
        api_key = self.api_key_provider()
        if not api_key:
            raise OpenAIApiError("provider_key_missing", "The provider API key is not configured.", retryable=False)
        if not self.news_model:
            raise OpenAIApiError("model_not_configured", "OPENAI_MODEL_NEWS_ANALYSIS is not configured.", retryable=False)
        body = {
            "model": self.news_model,
            "temperature": 0,
            "stream": False,
            "messages": [{"role": "user", "content": "Pesquise na web usando a ferramenta web_search."}],
            "tools": RESEARCH_TOOLS,
            "tool_choice": "required",
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if self.session_header_name:
            headers[self.session_header_name] = session_id()
        response = await self._post(headers, body, agent="news_analysis")
        try:
            payload = response.json()
            message = payload["choices"][0]["message"]
        except (ValueError, TypeError, KeyError, IndexError):
            return {"supported": False, "detail": "A resposta do provedor não pôde ser interpretada."}
        tool_calls = message.get("tool_calls") or []
        model = payload.get("model", self.news_model)
        if tool_calls:
            return {"supported": True, "model": model, "detail": f"O modelo {model} emitiu chamada de ferramenta."}
        return {
            "supported": False,
            "model": model,
            "detail": f"O modelo {model} não emitiu chamadas de ferramenta; este provedor não executa a pesquisa web.",
        }

    async def research_macro(
        self,
        context: dict,
        *,
        source,
        fetcher,
        budget,
    ) -> dict:
        """Run the macro research in two phases on one conversation.

        The collection phase lets the model drive the backend-executed web
        tools (``web_search`` and ``web_fetch`` answered locally by the
        backend) until it stops calling them; the consolidation turn then
        produces the final report from the collected evidence without any
        tool, optionally on a dedicated model. The run only succeeds when at
        least one search really happened; otherwise the report would claim a
        research that never ran.
        """
        instrument = context.get("instrument", {}).get("logical_symbol")
        if instrument not in ("WIN", "WDO"):
            raise OpenAIApiError("invalid_model_output", "A WIN or WDO instrument is required for macro research.", retryable=False)
        api_key = self.api_key_provider()
        if not api_key:
            raise OpenAIApiError("provider_key_missing", "The provider API key is not configured.", retryable=False)
        if not self.news_model:
            raise OpenAIApiError("model_not_configured", "OPENAI_MODEL_NEWS_ANALYSIS is not configured.", retryable=False)
        messages = [
            {"role": "system", "content": load_prompt("news_analysis", instrument=instrument)},
            {"role": "user", "content": build_user_prompt(context)},
        ]
        body = {
            "model": self.news_model,
            "temperature": 0,
            "stream": False,
            "messages": messages,
            "tools": self._research_tools(),
            "tool_choice": "auto",
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        if self.max_tokens is not None:
            body["max_tokens"] = self.max_tokens
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        if self.session_header_name:
            headers[self.session_header_name] = session_id()
        # Collection phase: the model drives the backend-executed web tools.
        collector_content = ""
        while budget.allow_turn():
            budget.turns += 1
            response = await self._post(headers, body, agent="news_analysis")
            try:
                payload = response.json()
                message = payload["choices"][0]["message"]
            except (ValueError, TypeError, KeyError, IndexError):
                raise OpenAIApiError("invalid_model_output", "The LLM provider response did not contain a usable message.", retryable=False) from None
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                collector_content = message.get("content") if isinstance(message.get("content"), str) else ""
                break
            messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": tool_calls})
            for call in tool_calls:
                answer = await self._execute_research_tool(
                    call, source=source, fetcher=fetcher, budget=budget
                )
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "content": json.dumps(answer, ensure_ascii=False),
                })
            body["messages"] = messages
        else:
            raise OpenAIApiError(
                "research_unavailable",
                "The macro research did not finish within the configured budget.",
                retryable=True,
            )
        if not budget.allow_turn():
            raise OpenAIApiError(
                "research_unavailable",
                "The macro research left no budget for the consolidation turn.",
                retryable=True,
            )
        # Consolidation phase: the collected evidence becomes the final report on
        # a tool-free call, optionally on a dedicated model.
        messages.append({"role": "assistant", "content": collector_content})
        messages.append({"role": "user", "content": CONSOLIDATION_INSTRUCTION})
        analyst_body = {
            "model": self.macro_analyst_model,
            "temperature": 0,
            "stream": False,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "macroeconomic_report", "strict": True, "schema": MACRO_REPORT_SCHEMA},
            },
        }
        if self.reasoning_effort:
            analyst_body["reasoning_effort"] = self.reasoning_effort
        if self.max_tokens is not None:
            analyst_body["max_tokens"] = self.max_tokens
        invalid_attempts = 0
        while budget.allow_turn():
            budget.turns += 1
            response = await self._post(headers, analyst_body, agent="news_analysis")
            try:
                payload = response.json()
                content = payload["choices"][0]["message"]["content"]
            except (ValueError, TypeError, KeyError, IndexError):
                raise OpenAIApiError("invalid_model_output", "The LLM provider response did not contain a usable message.", retryable=False) from None
            candidate = _model_json(content)
            try:
                result = validate_macro_report(candidate, instrument)
            except OpenAIApiError as exc:
                if exc.code != "invalid_model_output" or invalid_attempts:
                    raise
                invalid_attempts += 1
                logger.warning("Macro consolidation invalid output; retrying once instrument=%s diagnostic=%s", instrument, exc.message)
                messages.append({"role": "assistant", "content": content if isinstance(content, str) else ""})
                messages.append({"role": "user", "content": CONSOLIDATION_FORMAT_FEEDBACK.format(diagnostic=exc.message)})
                analyst_body["messages"] = messages
                continue
            result["research"] = budget.evidence()
            result["model_id"] = payload.get("model", self.macro_analyst_model)
            return result
        raise OpenAIApiError(
            "research_unavailable",
            "The macro consolidation did not finish within the configured budget.",
            retryable=True,
        )

    def _research_tools(self) -> list[dict]:
        """Return the tools the model may call."""
        return list(RESEARCH_TOOLS)

    async def _execute_research_tool(self, call: dict, *, source, fetcher, budget) -> dict:
        """Execute one research tool requested by the model."""
        function = call.get("function") if isinstance(call, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        raw_arguments = function.get("arguments") if isinstance(function, dict) else None
        try:
            arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else dict(raw_arguments or {})
        except (ValueError, TypeError):
            return {"error": "The tool arguments are not valid JSON."}
        if name == "web_search":
            query = str(arguments.get("query") or "").strip()
            if not query:
                return {"error": "The web_search tool requires a non-empty query."}
            language = arguments.get("language")
            if language is not None and language not in SEARCH_LANGUAGES:
                return {"error": "The web_search language must be pt-BR or en.", "query": query}
            time_range = arguments.get("time_range")
            if time_range is not None and time_range not in SEARCH_TIME_RANGES:
                return {"error": "The web_search time_range must be day or week.", "query": query}
            if not budget.allow_search():
                return {"error": "The web search budget of this run is exhausted."}
            budget.searches += 1
            try:
                results = await source.search(query, language=language, time_range=time_range)
            except SearchError as exc:
                budget.record_search(query, results=0, error=str(exc),
                                     language=language or "", time_range=time_range or "")
                return {"error": str(exc), "query": query}
            budget.searched += 1
            budget.record_search(query, results=len(results),
                                 language=language or "pt-BR", time_range=time_range or "default")
            return {"query": query, "results": [result.as_tool_payload() for result in results]}
        if name == "web_fetch":
            url = str(arguments.get("url") or "").strip()
            if not url:
                return {"error": "The web_fetch tool requires a URL."}
            if not budget.allow_fetch():
                return {"error": "The page download budget of this run is exhausted."}
            budget.fetches += 1
            page = await fetcher.fetch(url)
            if page.status == "ok":
                budget.readable_fetches += 1
            budget.record_fetch(url, status=page.status, text_length=len(page.text), detail=page.detail)
            return page.as_tool_payload()
        return {"error": f"Unknown research tool: {name}"}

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
                " Retorne novamente apenas o JSON exigido. O campo summary deve ser "
                "uma frase em português com 1 a 180 caracteres."
            )
            return await complete_with_prompt(corrected_prompt)

    async def decide(self, context: dict) -> dict:
        return await self._complete(
            context,
            agent="decision",
            model=self.model,
            schema=DECISION_SCHEMA,
            prompt=load_prompt("decision"),
            schema_name="trading_decision_candidate",
        )


def validate_technical_interpretation(value: Any) -> dict:
    if not isinstance(value, dict) or set(value) != set(TECHNICAL_INTERPRETATION_SCHEMA["properties"]):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation does not match the required schema.", retryable=False)
    if value.get("trend") not in ("bullish", "bearish", "sideways", "unclear"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains an unsupported trend.", retryable=False)
    if value.get("momentum") not in ("positive", "negative", "mixed", "unclear"):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation contains unsupported momentum.", retryable=False)
    summary = value.get("summary")
    if not isinstance(summary, str):
        raise OpenAIApiError("invalid_model_output", "Technical interpretation summary must be a string.", retryable=False)
    if not summary.strip():
        raise OpenAIApiError("invalid_model_output", "Technical interpretation summary must be non-empty.", retryable=False)
    if len(summary) > 240:
        raise OpenAIApiError("invalid_model_output", "Technical interpretation summary exceeds 240 characters.", retryable=False)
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


def validate_macro_report(value: Any, instrument: str | None = None) -> dict:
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


def validate_news_analysis(value: Any, instrument: str | None = None) -> dict:
    if instrument not in ("WIN", "WDO"):
        raise OpenAIApiError("invalid_model_output", "A WIN or WDO instrument is required for macro research.", retryable=False)
    expected = set(NEWS_ANALYSIS_SCHEMA["properties"])
    if not isinstance(value, dict) or set(value) != expected:
        if isinstance(value, dict):
            missing = ", ".join(sorted(expected - set(value))) or "none"
            extra_count = len(set(value) - expected)
            detail = f"missing fields: {missing}; unexpected field count: {extra_count}"
        else:
            detail = f"output type: {type(value).__name__}"
        raise OpenAIApiError("invalid_model_output", f"Macroeconomic news output does not match the required schema ({detail}).", retryable=False)
    if value["status"] not in ("available", "no_relevant_news", "unavailable"):
        raise OpenAIApiError("invalid_model_output", "Macroeconomic news output contains an unsupported status.", retryable=False)
    items = value["items"]
    if not isinstance(items, list) or len(items) > 4:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic news items are invalid.", retryable=False)
    item_keys = set(NEWS_ANALYSIS_SCHEMA["properties"]["items"]["items"]["properties"])
    allowed_hosts = tuple(MACRO_NEWS_DOMAINS)
    normalized_items = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic news item {index} has an invalid type.", retryable=False)
        if set(item) != item_keys:
            detail = f"missing fields: {', '.join(sorted(item_keys - set(item))) or 'none'}; unexpected field count: {len(set(item) - item_keys)}"
            raise OpenAIApiError("invalid_model_output", f"Macroeconomic news item {index} does not match the required schema ({detail}).", retryable=False)
        try:
            parsed_url = urlsplit(item["url"] if isinstance(item["url"], str) else "")
        except ValueError:
            parsed_url = urlsplit("")
        host = (parsed_url.hostname or "").lower()
        if parsed_url.scheme != "https" or parsed_url.username or parsed_url.password or not any(host == domain or host.endswith("." + domain) for domain in allowed_hosts) or len(item["url"]) > 1000:
            raise OpenAIApiError("invalid_model_output", "A macroeconomic news URL is outside the allowed source list.", retryable=False)
        is_primary = any(host == domain or host.endswith("." + domain) for domain in MACRO_PRIMARY_DOMAINS)
        if item["confirmation"] not in ("official_confirmation", "independently_reported", "single_report", "unverified_rumor"):
            raise OpenAIApiError("invalid_model_output", "A macroeconomic news item has an unsupported confirmation level.", retryable=False)
        if item["relevance"] not in ("high", "medium"):
            raise OpenAIApiError("invalid_model_output", "A macroeconomic news item has an unsupported assessment.", retryable=False)
        if item["instrument_effect"] not in ("supports_upside", "supports_downside", "mixed", "unclear"):
            raise OpenAIApiError("invalid_model_output", "A macroeconomic news item has an unsupported instrument effect.", retryable=False)
        if item["confirmation"] == "unverified_rumor" and item["instrument_effect"] != "unclear":
            raise OpenAIApiError("invalid_model_output", "An unverified rumor cannot carry a directional instrument assessment.", retryable=False)
        published_at_value = item["published_at"]
        if published_at_value is not None:
            if not isinstance(published_at_value, str):
                raise OpenAIApiError("invalid_model_output", "A macroeconomic news item has an invalid publication time type.", retryable=False)
            try:
                published_at = datetime.fromisoformat(published_at_value.replace("Z", "+00:00"))
            except ValueError:
                published_at = None
            if published_at is None or published_at.tzinfo is None:
                published_at_value = None
        for field, limit in (("title", 240), ("fact_summary", 500), ("transmission_channel", 300)):
            field_value = item[field]
            if not isinstance(field_value, str):
                problem = "must be a string"
            elif not field_value.strip():
                problem = "must be non-empty"
            elif len(field_value) > limit:
                problem = f"exceeds {limit} characters"
            else:
                continue
            raise OpenAIApiError("invalid_model_output", f"A macroeconomic news item has invalid {field} text ({problem}).", retryable=False)
        normalized_items.append({**item, "published_at": published_at_value, "source_name": host, "source_type": "primary_official" if is_primary else "financial_news", "instrument": instrument})
    if value["status"] == "available" and not items:
        raise OpenAIApiError("invalid_model_output", "Available macroeconomic news must include at least one item.", retryable=False)
    if value["status"] != "available" and items:
        raise OpenAIApiError("invalid_model_output", "Non-available macroeconomic news must not include items.", retryable=False)
    value = {**value, "items": normalized_items}
    summary = value["summary"]
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 600:
        raise OpenAIApiError("invalid_model_output", "Macroeconomic news summary is missing or invalid.", retryable=False)
    return value
