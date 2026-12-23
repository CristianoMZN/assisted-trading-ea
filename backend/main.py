"""FastAPI entry point coordinating model agents and deterministic risk checks."""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Body, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.config import (
    CONTRACT_VERSION,
    SERVICE_VERSION,
    http_request_log_enabled,
    http_request_log_retention_days,
    macro_context_enabled,
    online_agent_enabled as agent_enabled,
    decision_entry_strictness,
)
from backend.database import get_session_factory
from backend.http_logs import HttpRequestLogMiddleware
from backend.macro_repository import MacroRepository
from backend.openai_api import MACRO_REPORT_VERSION, OpenAIApiClient, OpenAIApiError
from backend.position_feedback import (
    build_position_feedback_decision,
    build_position_metrics,
    validate_feedback_market,
)
from backend.prompts import ANALYSIS_VERSIONS, PROMPT_VERSIONS
from backend.repository import AnalysisRepository
from backend.risk import RiskValidationError, _effective_stop_distance, validate_operational_candidate
from backend.secrets import ProviderCredentialStore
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
# Debug HTTP exchange log stored in SQLite; adds no routes and never changes
# request/response bodies, headers or status codes. session_factory is resolved
# lazily from this module so tests patching backend.main.get_session_factory apply.
app.add_middleware(
    HttpRequestLogMiddleware,
    session_factory_provider=lambda: get_session_factory(),
    enabled_provider=http_request_log_enabled,
    retention_days_provider=http_request_log_retention_days,
)
# Uvicorn configures this logger for console output at INFO level. Reusing it
# keeps progress, warning, and error messages in the server terminal only.
logger = logging.getLogger("uvicorn.error")
logger.setLevel(logging.INFO)


@app.exception_handler(RequestValidationError)
async def log_http_validation_error(request, exc: RequestValidationError):
    # Preserve FastAPI's normal 422 response body while recording malformed
    # JSON and other validation failures that occur before the route runs.
    logger.warning(
        "HTTP request validation failed method=%s path=%s error_count=%d",
        request.method,
        request.url.path,
        len(exc.errors()),
    )
    response = await request_validation_exception_handler(request, exc)
    logger.warning("ANALYSIS RESPONSE request_id=unknown http_status=%d body=FastAPI validation error count=%d",
                   response.status_code, len(exc.errors()))
    return response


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
    log_method = logger.error if status_code >= 500 else logger.warning
    log_method(
        "Analysis request failed request_id=%s http_status=%d error_code=%s retryable=%s message=%s",
        request_id if isinstance(request_id, str) else "unknown",
        status_code,
        code,
        retryable,
        message,
    )
    body = {
        "schema_version": CONTRACT_VERSION,
        "message_type": "error",
        "request_id": request_id if isinstance(request_id, str) else None,
        "error": {"code": code, "message": message, "retryable": retryable},
    }
    log_method("ANALYSIS RESPONSE request_id=%s http_status=%d body=%s",
               request_id if isinstance(request_id, str) else "unknown", status_code, _log_json(body))
    return JSONResponse(
        status_code=status_code,
        content=body,
    )


def _log_json(value: Any) -> str:
    """Render a compact, single-line JSON value for terminal monitoring."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def log_model_event(request_id: object, agent: str, event: str, model: str, **details: Any) -> None:
    logger.info(
        "MODEL %s request_id=%s agent=%s model=%s details=%s",
        event,
        request_id if isinstance(request_id, str) else "unknown",
        agent,
        model or "not_configured",
        _log_json(details),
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


def log_analysis_result(response: dict, *, symbol: str, candle_count: int, started_at: float) -> None:
    duration_ms = int((time.perf_counter() - started_at) * 1000)
    request_id = response.get("request_id", "unknown")
    if response.get("status") == "no_signal":
        logger.warning(
            "ANALYSIS FINAL request_id=%s symbol=%s status=no_signal reason_code=%s reason=%s candles=%d duration_ms=%d response=%s",
            request_id,
            symbol,
            response.get("reason_code", "unknown"),
            response.get("reason", ""),
            candle_count,
            duration_ms,
            _log_json(response),
        )
        return
    if response.get("status") == "position_feedback":
        review = response.get("position_feedback") or {}
        logger.info(
            "ANALYSIS FINAL request_id=%s symbol=%s status=position_feedback action=%s position_id=%s direction=%s reference_price=%s confidence=%s scenario=%s candles=%d duration_ms=%d response=%s",
            request_id,
            symbol,
            review.get("action", "-"),
            review.get("position_id", "-"),
            review.get("direction", "-"),
            review.get("reference_price", "-"),
            review.get("confidence", "-"),
            review.get("scenario", "-"),
            candle_count,
            duration_ms,
            _log_json(response),
        )
        return
    decision = response.get("decision") or {}
    logger.info(
        "ANALYSIS FINAL request_id=%s symbol=%s status=%s direction=%s entry_type=%s entry_price=%s reference_price=%s risk_reward=%s scenario=%s confidence=%s estimated_loss=%s net_expected_reward=%s candles=%d duration_ms=%d response=%s",
        request_id,
        symbol,
        response.get("status", "unknown"),
        decision.get("direction", "-"),
        decision.get("entry_type", "-"),
        decision.get("entry_price", "-"),
        decision.get("reference_price", "-"),
        decision.get("risk_reward", "-"),
        decision.get("scenario", "-"),
        decision.get("confidence", "-"),
        decision.get("estimated_loss", "-"),
        decision.get("net_expected_reward", "-"),
        candle_count,
        duration_ms,
        _log_json(response),
    )


@app.exception_handler(Exception)
async def log_unhandled_exception(request: Request, exc: Exception):
    # Preserve FastAPI's normal 500 response while making unexpected failures
    # visible in the backend terminal with a traceback.
    logger.exception(
        "HTTP UNHANDLED ERROR method=%s path=%s error_type=%s",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    from fastapi.responses import PlainTextResponse
    logger.error("ANALYSIS RESPONSE request_id=unknown http_status=500 body=Internal Server Error")
    return PlainTextResponse("Internal Server Error", status_code=500)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service_version": SERVICE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "agents": {
            "decision": agent_enabled("decision"),
            "technical_interpretation": agent_enabled("technical_interpretation"),
            "macro_context": macro_context_enabled(),
        },
    }


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _market_deadline(payload: dict) -> datetime:
    from backend.config import market_snapshot_max_age_seconds
    max_age = timedelta(seconds=market_snapshot_max_age_seconds())
    sent_at = datetime.fromisoformat(payload["sent_at"].replace("Z", "+00:00"))
    if not isinstance(payload.get("current_quote"), dict):
        return sent_at + max_age
    quote_at = datetime.fromisoformat(payload["current_quote"]["timestamp"].replace("Z", "+00:00"))
    return min(sent_at + max_age, quote_at + max_age)


def _analysis_result(payload: dict, sources: list[dict], *, now: datetime, status: str,
                     decision: dict | None = None, reason_code: str | None = None,
                     reason: str | None = None, deadline: datetime | None = None,
                     position_feedback: dict | None = None) -> dict:
    expiry = min(now + timedelta(minutes=1), deadline) if deadline and deadline > now else now + timedelta(minutes=1)
    body = {
        "schema_version": CONTRACT_VERSION, "message_type": "analysis_response",
        "request_id": payload["request_id"], "created_at": _iso(now), "expires_at": _iso(expiry),
        "instrument": payload["instrument"], "status": status, "decision": decision,
        "reason_code": reason_code, "reason": reason, "sources": sources,
    }
    if position_feedback is not None:
        body["position_feedback"] = position_feedback
    return body


@app.post("/v1/analyze")
async def analyze(payload: Any = Body(...)) -> JSONResponse:
    return await _analyze(payload)


async def _analyze(payload: Any) -> JSONResponse:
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
        "technical_interpretation": agent_enabled("technical_interpretation"),
    }
    agents = {
        "decision": configured_agents["decision"],
        "technical_interpretation": configured_agents["technical_interpretation"] and configured_agents["decision"],
    }
    macro_context_active = macro_context_enabled() and agents["decision"]
    review_mode = "position_feedback" in payload
    quote_available = isinstance(payload.get("current_quote"), dict)
    allowed_entry_types = payload["preferences"].get("allowed_entry_types", ["MARKET"])
    candles = payload["candles"]
    terminal_values = payload["terminal_indicators"]["values"]
    latest_terminal_values = terminal_values[-1]
    logger.info(
        "ANALYSIS RECEIVED request_id=%s snapshot=%s",
        request_id,
        _log_json({
            "instrument": payload["instrument"],
            "timeframe": payload["timeframe"],
            "sent_at": payload["sent_at"],
            "window": payload["window"],
            "candles": {
                "count": len(candles),
                "first_timestamp": candles[0].get("timestamp"),
                "last_timestamp": candles[-1].get("timestamp"),
                "last_ohlc": {key: candles[-1].get(key) for key in ("open", "high", "low", "close")},
                "latest_tick_volume": candles[-1].get("tick_volume"),
                "latest_real_volume": candles[-1].get("real_volume"),
            },
            "terminal_indicators": {
                "source": payload["terminal_indicators"]["source"],
                "timeframe": payload["terminal_indicators"]["timeframe"],
                "count": len(terminal_values),
                "first_timestamp": terminal_values[0]["timestamp"],
                "last_timestamp": latest_terminal_values["timestamp"],
                "latest_values": {key: latest_terminal_values[key] for key in (
                    "ema_9", "ema_20", "ema_50", "rsi_14", "atr_14", "daily_vwap"
                )},
            },
            "current_quote": payload.get("current_quote"),
            "quote_available": quote_available,
            "tick_flow": payload["tick_flow"],
            "symbol_properties": payload["symbol_properties"],
            "preferences": payload["preferences"],
            "position_feedback": payload.get("position_feedback"),
            "unavailable_fields": payload["unavailable_fields"],
            "agents_enabled": agents,
            "agents_configured": configured_agents,
        }),
    )
    stage_started = time.perf_counter()
    indicators = calculate_indicators(payload)
    log_analysis_stage(request_id, "indicators", "completed", stage_started)
    logger.info("ANALYSIS INDICATORS request_id=%s data=%s", request_id, _log_json(indicators))
    market_deadline = _market_deadline(payload)
    observed = datetime.now(timezone.utc)
    # Without a live quote the response is always no_signal (never an order),
    # so chart analysis may run on closed candles without a short quote deadline.
    model_deadline = market_deadline if quote_available else (observed + timedelta(minutes=5))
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
    if agents["decision"]:
        active_components.add("position_feedback" if review_mode else "decision")
    versions = [{"component": name, "version": version} for name, version in ANALYSIS_VERSIONS.items()
                if name in active_components]
    repository = AnalysisRepository(get_session_factory())
    macro_execution_id: int | None = None
    macro_report: dict | None = None
    macro_decision_context: dict = {"available": False, "instrument": symbol}

    def persist(response: dict) -> None:
        stage_started = time.perf_counter()
        repository.save(payload, response, versions=versions, macro_execution_id=macro_execution_id)
        repository.prune()
        log_analysis_stage(request_id, "persistence", "completed", stage_started)

    preflight_failure: tuple[str, str] | None = None
    if indicators["status"] == "insufficient":
        preflight_failure = ("insufficient_market_data", "Dados OHLC insuficientes para iniciar a análise técnica.")
    elif observed >= market_deadline:
        preflight_failure = ("stale_market_snapshot", "Snapshot ou cotação venceram antes da análise.")
    elif review_mode and quote_available:
        try:
            validate_feedback_market(payload)
        except RiskValidationError as exc:
            preflight_failure = (exc.reason_code, exc.message)
    if preflight_failure is not None:
        reason_code, reason = preflight_failure
        response = _analysis_result(payload, sources, now=observed, status="no_signal", reason_code=reason_code, reason=reason)
        try:
            persist(response)
        except SQLAlchemyError as exc:
            log_storage_failure("save_no_signal", request_id, exc)
            return error_response(request_id, "storage_unavailable", "Local analysis storage is unavailable; apply database migrations and check DATABASE_URL.", True, 503)
        log_analysis_result(response, symbol=symbol, candle_count=len(payload["candles"]), started_at=started)
        logger.info("ANALYSIS RESPONSE request_id=%s http_status=200 body=%s", request_id, _log_json(response))
        return JSONResponse(status_code=200, content=response)

    def provider_key() -> str | None:
        try:
            with get_session_factory()() as session:
                return ProviderCredentialStore(session).get()
        except SQLAlchemyError as exc:
            log_storage_failure("load_provider_credential", request_id, exc)
            raise OpenAIApiError("credential_storage_unavailable", "Local credential storage is unavailable.", retryable=True) from exc

    if macro_context_active:
        # The macroeconomic context is a report produced by a separate manual
        # run and stored locally. It is never researched here: the route only
        # reuses the last stored report of the same instrument.
        stage_started = time.perf_counter()
        try:
            macro_report = MacroRepository(get_session_factory()).latest_report(symbol)
        except SQLAlchemyError as exc:
            log_storage_failure("read_macro_context", request_id, exc)
            macro_report = None
        log_analysis_stage(request_id, "macro_context", "completed" if macro_report else "unavailable", stage_started)
        if macro_report is not None:
            macro_execution_id = macro_report["id"]
            report = macro_report["report"]
            macro_evidence = {
                "type": "macroeconomic_news",
                "status": "available" if macro_report["status"] == "available" else "no_relevant_news",
                "source": f"macro-cache:{macro_report['instrument']}",
                "observed_at": macro_report["completed_at"],
                "valid_until": _iso(market_deadline),
                "summary": macro_report["summary"],
                "data": {
                    "report_id": macro_report["id"],
                    "instrument": macro_report["instrument"],
                    "report_version": MACRO_REPORT_VERSION,
                    "state": macro_report["status"],
                    "as_of": macro_report["as_of"],
                    "completed_at": macro_report["completed_at"],
                    "report_valid_until": macro_report["valid_until"],
                    "age_minutes": macro_report["age_minutes"],
                    "stale": macro_report["stale"],
                    "model_id": macro_report["model_id"],
                    "prompt_version": macro_report["prompt_version"],
                    "research": macro_report.get("research"),
                    "assessment": report["assessment"],
                    "drivers": report["drivers"],
                    "events": report["events"],
                    "sources": report["sources"],
                },
            }
            sources.append(macro_evidence)
            macro_decision_context = {
                "available": True,
                "instrument": macro_report["instrument"],
                "report_id": macro_report["id"],
                "state": macro_report["status"],
                "assessment": report["assessment"],
                "age_minutes": macro_report["age_minutes"],
                "stale": macro_report["stale"],
                "completed_at": macro_report["completed_at"],
                "report_valid_until": macro_report["valid_until"],
                "model_id": macro_report["model_id"],
                "prompt_version": macro_report["prompt_version"],
            }
            versions.append({
                "component": "macro_context",
                "version": macro_report["prompt_version"] or MACRO_REPORT_VERSION,
                "model_id": macro_report["model_id"],
            })
            logger.info(
                "ANALYSIS MACRO CONTEXT request_id=%s data=%s",
                request_id,
                _log_json({
                    "report_id": macro_report["id"],
                    "instrument": macro_report["instrument"],
                    "state": macro_report["status"],
                    "age_minutes": macro_report["age_minutes"],
                    "stale": macro_report["stale"],
                    "assessment": report["assessment"],
                    "drivers": len(report["drivers"]),
                    "events": len(report["events"]),
                    "sources": len(report["sources"]),
                }),
            )

    client = OpenAIApiClient(provider_key)
    logger.info(
        "ANALYSIS MODELS request_id=%s configured=%s",
        request_id,
        _log_json({
            "technical_interpretation": client.technical_model if agents["technical_interpretation"] else None,
            "decision": client.model if (agents["decision"] and not review_mode and quote_available) else None,
            "position_feedback": client.position_feedback_model if (agents["decision"] and review_mode and quote_available) else None,
        }),
    )
    context = {"snapshot": payload, "indicators": indicators, "evidence": sources}
    if review_mode and quote_available:
        context["position_metrics"] = build_position_metrics(payload)
    active_subagents: list[str] = []
    subagent_outputs: dict[str, dict] = {}
    technical_interpretation = None
    candidate = None
    feedback_candidate = None
    provider_stage = "technical_interpretation"
    provider_started = time.perf_counter()
    try:
        context["evidence"] = sources
        if agents["technical_interpretation"] and datetime.now(timezone.utc) < model_deadline:
            provider_stage = "technical_interpretation"
            provider_started = time.perf_counter()
            log_model_event(request_id, provider_stage, "START", client.technical_model,
                            prompt_version=PROMPT_VERSIONS["technical_interpretation"])
            technical_interpretation = await client.interpret_technical(
                {
                    **context,
                    "terminal_indicators": payload["terminal_indicators"],
                    "evidence": [technical_evidence],
                }
            )
            log_analysis_stage(request_id, provider_stage, "completed", provider_started)
            log_model_event(request_id, provider_stage, "RESULT", technical_interpretation.get("model_id", client.technical_model),
                            output=technical_interpretation)
            active_subagents.append("technical_interpretation")
            subagent_outputs["technical_interpretation"] = technical_interpretation
            technical_evidence["observed_at"] = _iso(datetime.now(timezone.utc))
            technical_evidence["summary"] = technical_interpretation["summary"]
            technical_evidence["data"] = {**indicators, "model_interpretation": technical_interpretation}
            versions.append({"component": "technical_interpretation_model", "version": technical_interpretation["model_id"], "model_id": technical_interpretation["model_id"]})
        elif agents["technical_interpretation"]:
            log_analysis_stage(request_id, "technical_interpretation", "skipped_stale")

        if agents["decision"] and review_mode and quote_available and datetime.now(timezone.utc) < model_deadline:
            provider_stage = "position_feedback"
            provider_started = time.perf_counter()
            log_model_event(request_id, provider_stage, "START", client.position_feedback_model,
                            prompt_version=PROMPT_VERSIONS["position_feedback"],
                            position_id=payload["position_feedback"]["position_id"])
            feedback_candidate = await client.review_position({
                **context,
                "mode": "position_feedback",
                "active_subagents": active_subagents,
                "subagent_outputs": subagent_outputs,
                "macro_context": macro_decision_context,
            })
            log_analysis_stage(request_id, provider_stage, "completed", provider_started)
            log_model_event(request_id, provider_stage, "RESULT", feedback_candidate.get("model_id", client.position_feedback_model),
                            output=feedback_candidate)
            versions.append({"component": "position_feedback_model", "version": feedback_candidate["model_id"], "model_id": feedback_candidate["model_id"]})
        elif agents["decision"] and not review_mode and quote_available and datetime.now(timezone.utc) < model_deadline:
            provider_stage = "decision"
            provider_started = time.perf_counter()
            entry_strictness = payload["preferences"].get("entry_strictness")
            if entry_strictness is None:
                entry_strictness = decision_entry_strictness()
            logger.info("Decision entry strictness request_id=%s value=%d", request_id, entry_strictness)
            stop_distance = float(payload["preferences"]["stop_distance_points"])
            risk_reward = payload["preferences"]["risk_reward"]
            target_multiple = 2.0 if risk_reward == "1:2" else 3.0
            effective_stop_distance = _effective_stop_distance(
                stop_distance, float(payload["symbol_properties"]["tick_size"])
            )
            take_profit_distance_points = round(effective_stop_distance * target_multiple, 12)
            decision_context = {
                **context,
                "entry_strictness": entry_strictness,
                "allowed_entry_types": allowed_entry_types,
                "stop_distance_points": payload["preferences"]["stop_distance_points"],
                "risk_reward": risk_reward,
                "take_profit_distance_points": take_profit_distance_points,
                "active_subagents": active_subagents,
                "subagent_outputs": subagent_outputs,
                "macro_context": macro_decision_context,
            }
            log_model_event(request_id, provider_stage, "START", client.model,
                            prompt_version=PROMPT_VERSIONS["decision"], entry_strictness=entry_strictness,
                            allowed_entry_types=allowed_entry_types,
                            active_subagents=active_subagents,
                            macro_context=macro_decision_context["available"])
            candidate = await client.decide(decision_context)
            log_analysis_stage(request_id, provider_stage, "completed", provider_started)
            log_model_event(request_id, provider_stage, "RESULT", candidate.get("model_id", client.model),
                            output=candidate)
            versions.append({"component": "decision_model", "version": candidate["model_id"], "model_id": candidate["model_id"]})
        elif agents["decision"]:
            skip_state = "skipped_missing_quote" if not quote_available else "skipped_stale"
            log_analysis_stage(request_id, "position_feedback" if review_mode else "decision", skip_state)
    except OpenAIApiError as exc:
        logger.warning(
            "Analysis stage=%s state=failed request_id=%s error_code=%s message=%s duration_ms=%d",
            provider_stage,
            request_id,
            exc.code,
            exc.message,
            int((time.perf_counter() - provider_started) * 1000),
        )
        response = error_payload(request_id, exc.code, exc.message, exc.retryable)
        try:
            repository.save(payload, response, versions=versions, evidence=sources)
            repository.prune()
        except SQLAlchemyError as storage_exc:
            log_storage_failure("save_provider_error", request_id, storage_exc)
            return error_response(request_id, "storage_unavailable", "Local analysis storage is unavailable; apply database migrations and check DATABASE_URL.", True, 503)
        logger.error("ANALYSIS RESPONSE request_id=%s http_status=503 body=%s", request_id, _log_json(response))
        return JSONResponse(status_code=503, content=response)

    completed = datetime.now(timezone.utc)
    deadline = market_deadline
    if not quote_available and agents["decision"]:
        reason = (
            "Sem BID/ASK (possivelmente mercado fechado; referência WDO: 9h às 19h). Leitura gráfica em Fontes; sem ordens."
            if symbol == "WDO" else
            "Sem BID/ASK (possivelmente mercado fechado/fora do horário de pregão). Leitura gráfica em Fontes; sem ordens."
        )
        display_deadline = completed + timedelta(minutes=1)
        response = _analysis_result(payload, sources, now=completed, status="no_signal",
                                    reason_code="quote_unavailable", reason=reason, deadline=display_deadline)
        for item in sources:
            item["valid_until"] = response["expires_at"]
    elif completed >= deadline:
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="stale_market_snapshot", reason="Snapshot ou cotação venceram durante a análise.")
    elif not agents["decision"]:
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="decision_agent_disabled", reason="O agente de decisão está desativado na configuração do backend.")
    elif indicators["status"] == "partial" and (review_mode or candidate["action"] != "NO_SIGNAL"):
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="insufficient_market_data", reason="Menos de 20 candles M5; análise técnica parcial sem decisão operacional.")
    elif review_mode:
        response = _analysis_result(payload, sources, now=completed, status="position_feedback",
                                    position_feedback=build_position_feedback_decision(feedback_candidate, payload),
                                    deadline=deadline)
    elif candidate["action"] == "NO_SIGNAL":
        response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code="model_no_signal", reason=candidate["scenario"])
    else:
        try:
            decision = validate_operational_candidate(candidate, payload, technical_interpretation)
            response = _analysis_result(payload, sources, now=completed, status="actionable", decision=decision, deadline=deadline)
        except RiskValidationError as exc:
            response = _analysis_result(payload, sources, now=completed, status="no_signal", reason_code=exc.reason_code, reason=exc.message)
    from scripts.backend_contract import validate_response
    try:
        validate_response(response, now=completed, expected_request_id=request_id,
                          expected_instrument=payload["instrument"], tick_size=payload["symbol_properties"]["tick_size"],
                          expected_position_feedback=payload.get("position_feedback") if review_mode else None,
                          expected_entry_types=None if review_mode else allowed_entry_types)
    except ContractError as exc:
        logger.exception("ANALYSIS RESPONSE INVALID request_id=%s validation_error=%s response=%s",
                         request_id, str(exc), _log_json(response))
        raise
    try:
        persist(response)
    except SQLAlchemyError as exc:
        log_storage_failure("save_analysis", request_id, exc)
        return error_response(request_id, "storage_unavailable", "Local analysis storage is unavailable; apply database migrations and check DATABASE_URL.", True, 503)
    log_analysis_result(response, symbol=symbol, candle_count=len(payload["candles"]), started_at=started)
    logger.info("ANALYSIS RESPONSE request_id=%s http_status=200 body=%s", request_id, _log_json(response))
    return JSONResponse(status_code=200, content=response)
