"""Atomic, append-only persistence for instrument-specific macro research."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import macro_validity_minutes
from backend.models import MacroExecution
from backend.openai_api import (
    MACRO_REPORT_SCHEMA,
    NEWS_ANALYSIS_SCHEMA,
    OpenAIApiError,
    validate_macro_report,
    validate_news_analysis,
)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Macro timestamps must have a timezone")
    return value.astimezone(timezone.utc)


def _stored_utc(value: datetime) -> datetime:
    # SQLite stores DateTime without its offset even when timezone=True.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _iso_utc(value: datetime) -> str:
    """Format a timestamp the way the MetaTrader client parses it.

    The EA only accepts ISO 8601 timestamps with the UTC suffix, so the
    stored macro timestamps must never be rendered with a numeric offset.
    """
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _validated_content(instrument: str, state: str, summary: object, items: object) -> dict:
    if not isinstance(items, list):
        raise ValueError("Macro items must be a list")
    fields = set(NEWS_ANALYSIS_SCHEMA["properties"]["items"]["items"]["properties"])
    if any(not isinstance(item, dict) or item.get("instrument", instrument) != instrument for item in items):
        raise ValueError("Macro items do not match the instrument")
    stripped = [{key: item[key] for key in fields if key in item} for item in items]
    try:
        return validate_news_analysis({"status": state, "summary": summary, "items": stripped}, instrument)
    except OpenAIApiError as exc:
        raise ValueError(exc.message) from exc


def _validated_report(instrument: str, report: object) -> dict:
    """Validate a macroeconomic report before it is stored.

    The report comes from the client already normalized, so the derived
    fields are dropped and the strict schema is applied again.
    """
    if not isinstance(report, dict):
        raise ValueError("Macro report must be an object")
    fields = set(MACRO_REPORT_SCHEMA["properties"])
    source_fields = set(MACRO_REPORT_SCHEMA["properties"]["sources"]["items"]["properties"])
    sources = report.get("sources")
    if not isinstance(sources, list):
        raise ValueError("Macro report sources must be a list")
    stripped = {
        **{key: report[key] for key in fields if key in report},
        "sources": [
            {key: source[key] for key in source_fields if key in source}
            for source in sources if isinstance(source, dict)
        ],
    }
    try:
        return validate_macro_report(stripped, instrument)
    except OpenAIApiError as exc:
        raise ValueError(exc.message) from exc


def _stored_report(instrument: str, report: object) -> dict:
    """Re-validate a report read back from the database before reuse."""
    if not isinstance(report, dict):
        raise ValueError("Macro report must be an object")
    fields = set(MACRO_REPORT_SCHEMA["properties"])
    source_fields = set(MACRO_REPORT_SCHEMA["properties"]["sources"]["items"]["properties"])
    sources = report.get("sources")
    if not isinstance(sources, list):
        raise ValueError("Macro report sources must be a list")
    stripped = {
        **{key: report[key] for key in fields if key in report},
        "sources": [
            {key: source[key] for key in source_fields if key in source}
            for source in sources if isinstance(source, dict)
        ],
    }
    try:
        return validate_macro_report(stripped, instrument)
    except OpenAIApiError as exc:
        raise ValueError(exc.message) from exc


class MacroRepository:
    def __init__(self, session_factory: Callable[[], Session], validity_minutes: int | None = None):
        self.session_factory = session_factory
        self.validity_minutes = macro_validity_minutes() if validity_minutes is None else validity_minutes
        if not 1 <= self.validity_minutes <= 1440:
            raise ValueError("validity_minutes must be between 1 and 1440")

    def save_success(
        self,
        instrument: str,
        result: dict,
        *,
        rss_evidence: list[dict],
        as_of: datetime,
        completed_at: datetime,
        prompt_version: str,
        research: dict | None = None,
    ) -> int:
        if instrument not in ("WIN", "WDO"):
            raise ValueError("instrument must be WIN or WDO")
        state = result.get("status")
        summary = result.get("summary")
        model_id = result.get("model_id")
        if state not in ("available", "no_relevant_news") or not isinstance(model_id, str) or not model_id:
            raise ValueError("A complete, usable macro result is required")
        if not isinstance(rss_evidence, list) or not prompt_version:
            raise ValueError("RSS evidence and prompt version are required")
        report = None
        stored_items = None
        stored_summary = summary
        if "assessment" in result:
            # Structured report (v9): the client adds the model identifier and
            # the tool-use counter, which are not part of the report itself.
            payload = {key: value for key, value in result.items() if key not in ("tool_use", "model_id", "research")}
            content = _validated_report(instrument, payload)
            report = content
            stored_summary = content["summary"]
        else:
            content = _validated_content(instrument, state, summary, result.get("items"))
            stored_items = content["items"]
            stored_summary = content["summary"]
        as_of = _utc(as_of)
        completed_at = _utc(completed_at)
        valid_until = completed_at + timedelta(minutes=self.validity_minutes)
        with self.session_factory() as session:
            record = MacroExecution(
                logical_symbol=instrument, state=state, summary=stored_summary, items=stored_items,
                report=report, research=research, rss_evidence=rss_evidence, as_of=as_of,
                completed_at=completed_at, valid_until=valid_until, model_id=model_id,
                prompt_version=prompt_version,
            )
            session.add(record)
            session.commit()
            return record.id

    def save_failure(
        self, instrument: str, *, as_of: datetime, completed_at: datetime,
        error_code: str, error_detail: str | None = None,
        rss_evidence: list[dict] | None = None,
    ) -> int:
        if instrument not in ("WIN", "WDO"):
            raise ValueError("instrument must be WIN or WDO")
        # Callers provide only a safe error code/diagnostic, never raw provider output.
        with self.session_factory() as session:
            record = MacroExecution(
                logical_symbol=instrument, state="unavailable", as_of=_utc(as_of),
                completed_at=_utc(completed_at), error_code=error_code,
                error_detail=error_detail, rss_evidence=rss_evidence,
            )
            session.add(record)
            session.commit()
            return record.id

    def _payload(self, record: MacroExecution, instrument: str, current: datetime) -> dict | None:
        """Build the reusable payload of a macro record, or None when unusable."""
        if not record.model_id or not record.prompt_version:
            return None
        research = record.research if isinstance(record.research, dict) else None
        completed_at = _stored_utc(record.completed_at)
        valid_until = _stored_utc(record.valid_until) if record.valid_until else None
        base = {
            "id": record.id,
            "instrument": record.logical_symbol,
            "status": record.state,
            "as_of": _iso_utc(_stored_utc(record.as_of)),
            "completed_at": _iso_utc(completed_at),
            "valid_until": _iso_utc(valid_until) if valid_until else None,
            "age_minutes": max(0, int((current - completed_at).total_seconds() // 60)),
            "stale": bool(valid_until is not None and current > valid_until),
            "model_id": record.model_id,
            "prompt_version": record.prompt_version,
            "rss_evidence": record.rss_evidence or [],
            "research": research,
        }
        if record.report is not None:
            # A report without executed research would claim a research that
            # never happened, so it is not usable as decision context.
            if not research or not research.get("executed"):
                return None
            try:
                report = _stored_report(instrument, record.report)
            except ValueError:
                return None
            return {**base, "summary": report["summary"], "items": [], "report": report}
        try:
            content = _validated_content(instrument, record.state, record.summary, record.items)
        except ValueError:
            return None
        return {**base, "summary": content["summary"], "items": content["items"], "report": None}

    def latest_report(self, instrument: str, *, now: datetime | None = None) -> dict | None:
        """Return the most recent stored macroeconomic report of an instrument.

        The report is returned even after its validity window ended: the
        caller receives ``age_minutes`` and ``stale`` to weigh it, and an
        expired report never blocks a decision by itself.
        """
        if instrument not in ("WIN", "WDO"):
            raise ValueError("instrument must be WIN or WDO")
        current = _utc(now or datetime.now(timezone.utc))
        with self.session_factory() as session:
            records = session.scalars(
                select(MacroExecution).where(
                    MacroExecution.logical_symbol == instrument,
                    MacroExecution.state.in_(("available", "no_relevant_news")),
                    MacroExecution.report.is_not(None),
                    MacroExecution.completed_at <= current,
                ).order_by(MacroExecution.completed_at.desc(), MacroExecution.id.desc())
            )
            for record in records:
                payload = self._payload(record, instrument, current)
                if payload is None or payload["report"] is None:
                    continue
                return payload
        return None

    def latest_usable(self, instrument: str, *, now: datetime | None = None) -> dict | None:
        if instrument not in ("WIN", "WDO"):
            raise ValueError("instrument must be WIN or WDO")
        current = _utc(now or datetime.now(timezone.utc))
        with self.session_factory() as session:
            # A later failure never masks an earlier success within its original validity.
            records = session.scalars(
                select(MacroExecution).where(
                    MacroExecution.logical_symbol == instrument,
                    MacroExecution.state.in_(("available", "no_relevant_news")),
                    MacroExecution.valid_until > current,
                    MacroExecution.completed_at <= current,
                ).order_by(MacroExecution.completed_at.desc(), MacroExecution.id.desc())
            )
            for record in records:
                payload = self._payload(record, instrument, current)
                if payload is None:
                    continue
                return payload
        return None
