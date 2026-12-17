"""Run macro research outside the HTTP request path."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import SQLAlchemyError

from backend.config import macro_context_enabled
from backend.database import get_session_factory
from backend.macro_repository import MacroRepository
from backend.news import RSSNewsAdapter
from backend.openai_api import OpenAIApiClient, OpenAIApiError
from backend.prompts import prompt_version
from backend.secrets import ProviderCredentialStore


logger = logging.getLogger(__name__)

# Instructs a retry when the provider reported no web search at all (the tool
# was dropped or refused): fall back to the RSS evidence already collected
# instead of declaring the research unavailable.
NO_SEARCH_FEEDBACK = (
    "A pesquisa web não retornou requisições nesta execução. Gere o resultado somente "
    "a partir de existing_news_evidence e não declare status unavailable apenas pela "
    "ausência de pesquisa web."
)


def _stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _provider_key() -> str | None:
    with get_session_factory()() as session:
        return ProviderCredentialStore(session).get()


async def refresh_macro(instrument: str) -> tuple[bool, str]:
    if instrument not in ("WIN", "WDO"):
        raise ValueError("instrument must be WIN or WDO")
    if not macro_context_enabled():
        return False, (
            f"instrument={instrument} state=disabled reason=macro_context_disabled "
            "hint=set AGENT_NEWS_ANALYSIS_ENABLED=TRUE in .env to run the macro research"
        )
    as_of = datetime.now(timezone.utc)
    rss_evidence: list[dict] = []
    try:
        rss_evidence = [source.as_evidence() for source in RSSNewsAdapter().collect(instrument)]
        client = OpenAIApiClient(_provider_key)
        context = {
            "instrument": {"logical_symbol": instrument},
            "as_of": _stamp(as_of),
            "timezone": "America/Sao_Paulo",
            "existing_news_evidence": rss_evidence,
        }
        for attempt in range(2):
            try:
                result = await client.analyze_news(context)
            except OpenAIApiError as exc:
                if exc.code != "invalid_model_output" or attempt:
                    raise
                logger.warning("Macro research invalid output; retrying once instrument=%s diagnostic=%s", instrument, exc.message)
                context = {**context, "format_feedback": exc.message}
                continue
            tool_use = result.get("tool_use") if isinstance(result, dict) else None
            search_count = tool_use.get("web_search_requests") if isinstance(tool_use, dict) else None
            if result.get("status") == "unavailable" and not search_count and not attempt:
                logger.warning("Macro research reported no web search; retrying from RSS evidence instrument=%s", instrument)
                context = {**context, "research_feedback": NO_SEARCH_FEEDBACK}
                continue
            break
        if result["status"] == "unavailable":
            tool_use = result.get("tool_use")
            counts = " ".join(f"{name}={tool_use[name]}" for name in ("web_search_requests", "web_fetch_requests") if isinstance(tool_use, dict) and name in tool_use)
            detail = "Web research could not be completed."
            if counts:
                detail += f" {counts}"
            raise OpenAIApiError("research_unavailable", detail, retryable=True)
        completed = datetime.now(timezone.utc)
        repository = MacroRepository(get_session_factory())
        used_prompt_version = prompt_version("news_analysis", instrument=instrument)
        record_id = repository.save_success(
            instrument, result, rss_evidence=rss_evidence, as_of=as_of,
            completed_at=completed, prompt_version=used_prompt_version,
        )
        valid_until = _stamp(completed + timedelta(minutes=repository.validity_minutes))
        age_minutes = max(0, int((datetime.now(timezone.utc) - completed).total_seconds() // 60))
        report = "report" if isinstance(result.get("assessment"), dict) else "items"
        return True, (
            f"instrument={instrument} state={result['status']} cache_id={record_id} "
            f"valid_until={valid_until} age_minutes={age_minutes} prompt_version={used_prompt_version} format={report}"
        )
    except OpenAIApiError as exc:
        try:
            MacroRepository(get_session_factory()).save_failure(
                instrument, as_of=as_of, completed_at=datetime.now(timezone.utc),
                error_code=exc.code, error_detail=exc.message, rss_evidence=rss_evidence,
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
