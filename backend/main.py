"""FastAPI entry point coordinating model agents and deterministic risk checks."""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.config import CONTRACT_VERSION, SERVICE_VERSION, agent_enabled, decision_entry_strictness, macro_validity_minutes
from backend.database import get_session_factory
from backend.news import RSSNewsAdapter
from backend.openrouter import OpenRouterClient, OpenRouterError
from backend.prompts import ANALYSIS_VERSIONS, PROMPT_VERSIONS
from backend.repository import AnalysisRepository
from backend.risk import RiskValidationError, validate_operational_candidate
from backend.secrets import OpenRouterCredentialStore
from scripts.backend_contract import ContractError, validate_request
from backend.technical import calculate_indicators


@asynccontextmanager
async def lifespan(_app: FastAPI):
    decision_entry_strictness()
    yield


# Keep the public HTTP surface limited to the two supported routes. FastAPI's
# generated Swagger, ReDoc, and OpenAPI routes are intentionally disabled.
app = FastAPI(
    title="Assisted Trading Backend",
    version=SERVICE_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
# Uvicorn configures this logger for console output at INFO level. Reusing it
# keeps progress, warning, and error messages in the server terminal only.
logger = logging.getLogger("uvicorn.error")
logger.setLevel(logging.INFO)


def log_storage_failure(operation: str, request_id: object, exc: SQLAlchemyError) -> None:
    underlying = getattr(exc, "orig", None)
    detail = str(underlying) if underlying is not None else type(exc).__name__
    logger.error(
        "Local analysis storage failure: operation=%s request_id=%s error_type=%s detail=%s",
        operation,
        request_id if isinstance(request_id, str) else "unknown",
        type(exc).__name__,
        detail,
    )


def error_response(request_id: object, code: str, message: str, retryable: bool, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "schema_version": CONTRACT_VERSION,
            "message_type": "error",
            "request_id": request_id if isinstance(request_id, str) else None,
            "error": {"code": code, "message": message, "retryable": retryable},
        },
    )


def error_payload(request_id: object, code: str, message: str, retryable: bool) -> dict:
    return {
        "schema_version": CONTRACT_VERSION,
        "message_type": "error",
        "request_id": request_id if isinstance(request_id, str) else None,
        "error": {"code": code, "message": message, "retryable": retryable},
    }


def log_analysis_stage(
    request_id: object,
    stage: str,
    state: str,
    started_at: float | None = None,
) -> None:
    duration = ""
    if started_at is not None:
        duration = f" duration_ms={int((time.perf_counter() - started_at) * 1000)}"
    logger.info(
        "Analysis stage=%s state=%s request_id=%s%s",
        stage,
        state,
        request_id if isinstance(request_id, str) else "unknown",
        duration,
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service_version": SERVICE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "agents": {
            "decision": agent_enabled("decision"),
            "news_analysis": agent_enabled("news_analysis"),
            "technical_interpretation": agent_enabled("technical_interpretation"),
        },
    }


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _market_deadline(payload: dict) -> datetime:
    from backend.config import market_snapshot_max_age_seconds
    max_age = timedelta(seconds=market_snapshot_max_age_seconds())
    sent_at = datetime.fromisoformat(payload["sent_at"].replace("Z", "+00:00"))
    quote_at = datetime.fromisoformat(payload["current_quote"]["timestamp"].replace("Z", "+00:00"))
    return min(sent_at + max_age, quote_at + max_age)


def _analysis_result(payload: dict, sources: list[dict], *, now: datetime, status: str,
                     decision: dict | None = None, reason_code: str | None = None,
                     reason: str | None = None, deadline: datetime | None = None) -> dict:
    expiry = min(now + timedelta(minutes=1), deadline) if deadline and deadline > now else now + timedelta(minutes=1)
    return {
        "schema_version": CONTRACT_VERSION, "message_type": "analysis_response",
        "request_id": payload["request_id"], "created_at": _iso(now), "expires_at": _iso(expiry),
        "instrument": payload["instrument"], "status": status, "decision": decision,
        "reason_code": reason_code, "reason": reason, "sources": sources,
    }


@app.post("/v1/analyze")
async def analyze(payload: Any = Body(...)) -> JSONResponse:
    return await _analyze(payload)


async def _analyze(payload: Any) -> JSONResponse:
    # Some API clients expand a JSON variable as a quoted JSON string.
    # Decode that one transport layer before applying the snapshot contract.
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return error_response(None, "invalid_request", "Request body must contain a JSON object.", False, 422)
    if not isinstance(payload, dict):
        return error_response(None, "invalid_request", "Request body must contain a JSON object.", False, 422)
    request_id = payload.get("request_id")
    if payload.get("schema_version") != CONTRACT_VERSION:
        return error_response(request_id, "unsupported_schema_version", f"Supported schema_version is {CONTRACT_VERSION}.", False, 400)
    try:
        validate_request(payload)
    except ContractError as exc:
        return error_response(request_id, "invalid_request", str(exc), False, 422)

    started = time.perf_counter()
    symbol = payload["instrument"]["logical_symbol"]
    configured_agents = {
        "decision": agent_enabled("decision"),
        "news_analysis": agent_enabled("news_analysis"),
        "technical_interpretation": agent_enabled("technical_interpretation"),
    }
    agents = {
        "decision": configured_agents["decision"],
        "news_analysis": configured_agents["news_analysis"] and configured_agents["decision"],
        "technical_interpretation": configured_agents["technical_interpretation"] and configured_agents["decision"],
    }
    logger.info("Analysis request started request_id=%s symbol=%s candles=%d agents=%s", request_id, symbol, len(payload["candles"]), agents)
    stage_started = time.perf_counter()
    indicators = calculate_indicators(payload)
    log_analysis_stage(request_id, "indicators", "completed", stage_started)
    market_deadline = _market_deadline(payload)
    observed = datetime.now(timezone.utc)
    technical_evidence = {
        "type": "technical", "status": "valid" if indicators["status"] != "insufficient" else "insufficient",
        "source": "backend-indicators", "observed_at": _iso(observed),
        "valid_until": _iso(market_deadline),
        "summary": json.dumps(indicators, ensure_ascii=False, allow_nan=False), "data": indicators,
    }
    sources = [technical_evidence]
    active_components = {"technical_indicators"}
    if agents["technical_interpretation"]:
        active_components.add("technical_interpretation")
    if agents["news_analysis"]:
        active_components.add("news_analysis")
    if agents["decision"]:
        active_components.add("decision")
    versions = [{"component": name, "version": version} for name, version in ANALYSIS_VERSIONS.items()
                if name in active_components]
    repository = AnalysisRepository(get_session_factory())
    macro_id = None

    def persist(response: dict) -> None:
        stage_started = time.perf_counter()
        repository.save(payload, response, versions=versions, macro_execution_id=macro_id)
        repository.prune()
        log_analysis_stage(request_id, "persistence", "completed", stage_started)

    if indicators["status"] == "insufficient" or observed >= market_deadline:
        reason_code = "insufficient_market_data" if indicators["status"] == "insufficient" else "stale_market_snapshot"
        reason = "Dados OHLC insuficientes para iniciar a análise técnica." if indicators["status"] == "insufficient" else "Snapshot ou cotação venceram antes da análise."
        response = _analysis_result(payload, sources, now=observed, status="no_signal", reason_code=reason_code, reason=reason)
        try:
            persist(response)
        except SQLAlchemyError as exc:
            log_storage_failure("save_no_signal", request_id, exc)
            return error_response(request_id, "storage_unavailable", "Local analysis storage is unavailable; apply database migrations and check DATABASE_URL.", True, 503)
        return JSONResponse(status_code=200, content=response)

    def provider_key() -> str | None:
        try:
            with get_session_factory()() as session:
                return OpenRouterCredentialStore(session).get()
        except SQLAlchemyError as exc:
            log_storage_failure("load_openrouter_credential", request_id, exc)
            raise OpenRouterError("credential_storage_unavailable", "Local credential storage is unavailable.", retryable=True) from exc

    client = OpenRouterClient(provider_key)
    context = {"snapshot": payload, "indicators": indicators, "evidence": sources}
    active_subagents: list[str] = []
    subagent_outputs: dict[str, dict] = {}
    news_analysis = None
    technical_interpretation = None
    candidate = None
    provider_stage = "news_analysis"
    provider_started = time.perf_counter()
    try:
        if agents["news_analysis"]:
            stage_started = time.perf_counter()
            rss_evidence = [source.as_evidence() for source in RSSNewsAdapter().collect(symbol)]
            sources.extend(rss_evidence)
            log_analysis_stage(request_id, "news_feeds", "completed", stage_started)
            news_context = {
                "instrument": {"logical_symbol": symbol},
                "as_of": _iso(datetime.now(timezone.utc)),
                "timezone": "America/Sao_Paulo",
                "existing_news_evidence": rss_evidence,
            }
            provider_started = time.perf_counter()
            for attempt in range(2):
                try:
                    news_analysis = await client.analyze_news(news_context)
                    break
                except OpenRouterError as exc:
                    if exc.code != "invalid_model_output" or attempt:
                        raise
                    logger.warning("News analysis invalid output; retrying once request_id=%s diagnostic=%s", request_id, exc.message)
                    news_context = {**news_context, "format_feedback": exc.message}
            log_analysis_stage(request_id, provider_stage, "completed", provider_started)
            if news_analysis["status"] == "unavailable":
                tool_use = news_analysis.get("tool_use")
                counts = " ".join(
                    f"{name}={tool_use[name]}" for name in ("web_search_requests", "web_fetch_requests")
                    if isinstance(tool_use, dict) and name in tool_use
                )
                detail = "Web research could not be completed."
                if counts:
                    detail += f" {counts}"
                raise OpenRouterError("research_unavailable", detail, retryable=True)
            active_subagents.append("news_analysis")
            subagent_outputs["news_analysis"] = news_analysis
            versions.append({"component": "news_analysis_model", "version": news_analysis["model_id"], "model_id": news_analysis["model_id"]})
            news_completed = datetime.now(timezone.utc)
            news_valid_until = _iso(news_completed + timedelta(minutes=macro_validity_minutes()))
            sources.append({
                "type": "macroeconomic_news", "status": news_analysis["status"],
                "source": "openrouter-web-research", "observed_at": _iso(news_completed),
                "valid_until": news_valid_until, "summary": news_analysis["summary"],
                "data": {"instrument": symbol, "items": news_analysis["items"],
                         "completed_at": _iso(news_completed), "model_id": news_analysis["model_id"],
                         "prompt_version": PROMPT_VERSIONS["news_analysis"]},
            })
            versions.append({"component": "news_analysis_prompt", "version": PROMPT_VERSIONS["news_analysis"]})

        context["evidence"] = sources
        if agents["technical_interpretation"] and datetime.now(timezone.utc) < market_deadline:
            provider_stage = "technical_interpretation"
            provider_started = time.perf_counter()
            technical_interpretation = await client.interpret_technical(context)
            log_analysis_stage(request_id, provider_stage, "completed", provider_started)
            active_subagents.append("technical_interpretation")
            subagent_outputs["technical_interpretation"] = technical_interpretation
            technical_evidence["observed_at"] = _iso(datetime.now(timezone.utc))
            technical_evidence["summary"] = technical_interpretation["summary"]
            technical_evidence["data"] = {**indicators, "model_interpretation": technical_interpretation}
            versions.append({"component": "technical_interpretation_model", "version": technical_interpretation["model_id"], "model_id": technical_interpretation["model_id"]})
        elif agents["technical_interpretation"]:
            log_analysis_stage(request_id, "technical_interpretation", "skipped_stale")

        if agents["decision"] and datetime.now(timezone.utc) < market_deadline:
            provider_stage = "decision"
            provider_started = time.perf_counter()
            entry_strictness = payload["preferences"].get("entry_strictness")
            if entry_strictness is None:
                entry_strictness = decision_entry_strictness()
            logger.info("Decision entry strictness request_id=%s value=%d", request_id, entry_strictness)
            decision_context = {
                **context,
                "entry_strictness": entry_strictness,
                "active_subagents": active_subagents,
                "subagent_outputs": subagent_outputs,
            }
            candidate = await client.decide(decision_context)
            log_analysis_stage(request_id, provider_stage, "completed", provider_started)
            versions.append({"component": "decision_model", "version": candidate["model_id"], "model_id": candidate["model_id"]})
        elif agents["decision"]:
            log_analysis_stage(request_id, "decision", "skipped_stale")
    except OpenRouterError as exc:
        logger.warning("Analysis stage=%s state=failed request_id=%s error_code=%s duration_ms=%d", provider_stage, request_id, exc.code, int((time.perf_counter() - provider_started) * 1000))
        response = error_payload(request_id, exc.code, exc.message, exc.retryable)
        try:
            repository.save(payload, response, versions=versions, evidence=sources, macro_execution_id=macro_id)
            repository.prune()
        except SQLAlchemyError as storage_exc:
            log_storage_failure("save_provider_error", request_id, storage_exc)
            return error_response(request_id, "storage_unavailable", "Local analysis storage is unavailable; apply database migrations and check DATABASE_URL.", True, 503)
        return JSONResponse(status_code=503, content=response)

    completed = datetime.now(timezone.utc)
    deadline = market_deadline
    if completed >= deadline:
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="stale_market_snapshot", reason="Snapshot ou cotação venceram durante a análise.")
    elif not agents["decision"]:
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="decision_agent_disabled", reason="O agente de decisão está desativado na configuração do backend.")
    elif indicators["status"] == "partial" and candidate["action"] != "NO_SIGNAL":
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="insufficient_market_data", reason="Menos de 20 candles M5; análise técnica parcial sem decisão operacional.")
    elif candidate["action"] == "NO_SIGNAL":
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="model_no_signal", reason=candidate["scenario"])
    else:
        try:
            decision = validate_operational_candidate(candidate, payload)
            response = _analysis_result(payload, sources, now=completed, status="actionable", decision=decision, deadline=deadline)
        except RiskValidationError as exc:
            response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code=exc.reason_code, reason=exc.message)
    from scripts.backend_contract import validate_response
    validate_response(response, now=completed, expected_request_id=request_id,
                      expected_instrument=payload["instrument"], tick_size=payload["symbol_properties"]["tick_size"])
    try:
        persist(response)
    except SQLAlchemyError as exc:
        log_storage_failure("save_analysis", request_id, exc)
        return error_response(request_id, "storage_unavailable", "Local analysis storage is unavailable; apply database migrations and check DATABASE_URL.", True, 503)
    logger.info("Analysis request completed request_id=%s status=%s duration_ms=%d", request_id, response["status"], int((time.perf_counter() - started) * 1000))
    return JSONResponse(status_code=200, content=response)
