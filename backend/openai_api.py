"""OpenAI-compatible chat-completions client with fail-closed candidate validation.

The backend is provider agnostic: any service exposing an OpenAI-compatible
`POST {base}/chat/completions` endpoint can be used through `OPENAI_API_BASE_URL`.
OpenRouter is only the default base URL, not a code dependency.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from urllib.parse import urlsplit
from typing import Any, Callable

import httpx

from backend.config import (
    DEFAULT_OPENAI_API_BASE_URL,
    openai_api_base_url,
    openai_api_model,
    openai_api_timeout_seconds,
)
from backend.prompts import load_prompt


# Server-side web research tools exist only in the OpenRouter dialect of the
# OpenAI API; other compatible providers do not understand these tool types.
OPENROUTER_HOSTS = ("openrouter.ai",)


def chat_completions_url(base_url: str | None = None) -> str:
    base = (base_url or DEFAULT_OPENAI_API_BASE_URL).strip().rstrip("/")
    return base + "/chat/completions"


def supports_openrouter_extras(base_url: str) -> bool:
    """Return whether the configured base URL speaks the OpenRouter dialect."""
    try:
        host = (urlsplit(base_url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == name or host.endswith("." + name) for name in OPENROUTER_HOSTS)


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

MACRO_NEWS_DOMAINS = [
    "bcb.gov.br", "ibge.gov.br", "gov.br", "tesourotransparente.gov.br", "b3.com.br",
    "federalreserve.gov", "fred.stlouisfed.org", "bls.gov", "bea.gov", "home.treasury.gov", "census.gov", "cftc.gov",
    "ecb.europa.eu", "imf.org", "bis.org", "oecd.org", "worldbank.org", "opec.org",
    "reuters.com", "bloomberg.com", "ft.com", "wsj.com", "valor.globo.com", "estadao.com.br", "apnews.com",
]
MACRO_PRIMARY_DOMAINS = {
    "bcb.gov.br", "ibge.gov.br", "gov.br", "tesourotransparente.gov.br", "b3.com.br",
    "federalreserve.gov", "fred.stlouisfed.org", "bls.gov", "bea.gov", "home.treasury.gov", "census.gov", "cftc.gov",
    "ecb.europa.eu", "imf.org", "bis.org", "oecd.org", "worldbank.org", "opec.org",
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


class OpenAIApiClient:
    def __init__(
        self,
        api_key_provider: Callable[[], str | None],
        *,
        model: str | None = None,
        news_model: str | None = None,
        technical_model: str | None = None,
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
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else openai_api_timeout_seconds()
        self.base_url = (base_url if base_url is not None else openai_api_base_url()).strip().rstrip("/")
        self.transport = transport
        self.openrouter_dialect = supports_openrouter_extras(self.base_url)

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

    async def _complete(self, context: dict, *, agent: str, model: str, schema: dict, prompt: str, schema_name: str) -> dict:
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
        if agent == "news_analysis" and not self.openrouter_dialect:
            raise OpenAIApiError(
                "model_parameters_unsupported",
                "The news agent requires a provider exposing the OpenRouter web search and fetch tools.",
                retryable=False,
            )
        body = {
            "model": model,
            "temperature": 0,
            "stream": False,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False, allow_nan=False)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": True, "schema": schema},
            },
        }
        if self.openrouter_dialect:
            # OpenRouter-only routing hint: refuse endpoints that cannot honour
            # the requested structured output and tools.
            body["provider"] = {"require_parameters": True}
        if agent == "news_analysis":
            body["tools"] = MACRO_NEWS_TOOLS
            body["tool_choice"] = "required"
            body["max_tool_calls"] = 7
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.post(chat_completions_url(self.base_url), headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise OpenAIApiError("provider_timeout", "The LLM provider request timed out.", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise OpenAIApiError("provider_unavailable", "The LLM provider could not be reached.", retryable=True) from exc
        if response.status_code < 200 or response.status_code >= 300:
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
            result = validate_news_analysis(candidate, instrument=context.get("instrument", {}).get("logical_symbol"))
            usage = payload.get("usage") if isinstance(payload, dict) else None
            tool_use = None
            if isinstance(usage, dict):
                # Current OpenRouter responses use server_tool_use_details; keep
                # the older field for responses recorded by previous versions.
                tool_use = usage.get("server_tool_use_details") or usage.get("server_tool_use")
            if isinstance(tool_use, dict):
                result["tool_use"] = {
                    name: count for name in ("web_search_requests", "web_fetch_requests")
                    if isinstance((count := tool_use.get(name)), int) and not isinstance(count, bool) and count >= 0
                }
        result["model_id"] = payload.get("model", model)
        return result

    async def analyze_news(self, context: dict) -> dict:
        return await self._complete(
            context,
            agent="news_analysis",
            model=self.news_model,
            schema=NEWS_ANALYSIS_SCHEMA,
            prompt=load_prompt("news_analysis", instrument=context.get("instrument", {}).get("logical_symbol")),
            schema_name="macroeconomic_news_analysis",
        )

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
