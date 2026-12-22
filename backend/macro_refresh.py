"""Run macro analysis outside the HTTP request path."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import SQLAlchemyError

from backend.calendar import CalendarError, EconomicCalendar
from backend.config import macro_context_enabled, searxng_url
from backend.correlation import CorrelationError, MarketCorrelations
from backend.database import get_session_factory
from backend.macro_repository import MacroRepository
from backend.macro_research import collect_macro_research
from backend.openai_api import MACRO_CITABLE_DOMAINS, OpenAIApiClient, OpenAIApiError
from backend.prompts import prompt_version
from backend.research import PageFetcher, ResearchBudget, SearXNGSearchSource
from backend.secrets import ProviderCredentialStore


logger = logging.getLogger(__name__)


def _stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _provider_key() -> str | None:
    with get_session_factory()() as session:
        return ProviderCredentialStore(session).get()


async def _calendar_context(as_of: datetime) -> list[dict]:
    """Return the economic calendar of the execution, or an empty list."""
    try:
        return await EconomicCalendar().context(now=as_of)
    except CalendarError as exc:
        logger.warning("Economic calendar unavailable detail=%s", exc)
        return []


async def _correlation_context() -> list[dict]:
    """Return the market readings of the execution, or an empty list."""
    try:
        return await MarketCorrelations().context()
    except CorrelationError as exc:
        logger.warning("Market readings unavailable detail=%s", exc)
        return []


async def refresh_macro(instrument: str) -> tuple[bool, str]:
    if instrument not in ("WIN", "WDO"):
        raise ValueError("instrument must be WIN or WDO")
    if not macro_context_enabled():
        return False, (
            f"instrument={instrument} state=disabled reason=macro_context_disabled "
            "hint=set AGENT_MACRO_CONTEXT_ENABLED=TRUE in .env to run the macro analysis"
        )
    as_of = datetime.now(timezone.utc)
    budget = ResearchBudget()
    repository = MacroRepository(get_session_factory())
    try:
        calendar = await _calendar_context(as_of)
        correlations = await _correlation_context()
        collection = await collect_macro_research(
            instrument,
            calendar=calendar,
            budget=budget,
            source=SearXNGSearchSource(),
            fetcher=PageFetcher(MACRO_CITABLE_DOMAINS),
        )
        context = {
            "instrument": {"logical_symbol": instrument},
            "as_of": _stamp(as_of),
            "timezone": "America/Sao_Paulo",
            "economic_calendar": calendar,
            "market_correlations": correlations,
            **collection.prompt_blocks(),
        }
        client = OpenAIApiClient(_provider_key)
        budget.turns = 1
        result, llm_calls = await client.analyze_macro(
            context, allowed_source_urls=collection.readable_urls
        )
        budget.turns = llm_calls
        completed = datetime.now(timezone.utc)
        used_prompt_version = prompt_version("macro_analysis", instrument=instrument)
        research_evidence = budget.evidence()
        research_evidence.update({
            "source": "searxng",
            "search_endpoint": searxng_url(),
            "model_id": result.get("model_id"),
            "prompt_version": used_prompt_version,
        })
        record_id = repository.save_success(
            instrument, result, as_of=as_of, completed_at=completed,
            prompt_version=used_prompt_version, research=research_evidence,
        )
        valid_until = _stamp(completed + timedelta(minutes=repository.validity_minutes))
        age_minutes = max(0, int((datetime.now(timezone.utc) - completed).total_seconds() // 60))
        return True, (
            f"instrument={instrument} state={result['status']} cache_id={record_id} "
            f"valid_until={valid_until} age_minutes={age_minutes} prompt_version={used_prompt_version} "
            f"format=report searches={research_evidence['searches']} "
            f"fetches={research_evidence['readable_fetches']} llm_calls={llm_calls}"
        )
    except OpenAIApiError as exc:
        try:
            repository.save_failure(
                instrument, as_of=as_of, completed_at=datetime.now(timezone.utc),
                error_code=exc.code, error_detail=exc.message, research=budget.evidence(),
            )
        except SQLAlchemyError:
            return False, f"instrument={instrument} state=unavailable error=storage_unavailable"
        return False, f"instrument={instrument} state=unavailable error={exc.code} diagnostic={exc.message}"
    except SQLAlchemyError:
        return False, f"instrument={instrument} state=unavailable error=storage_unavailable"


def run_refresh_macro(instrument: str) -> int:
    success, message = asyncio.run(refresh_macro(instrument))
    print(message)
    return 0 if success else 1
