"""Load immutable, versioned analysis prompts shipped with the backend.

The system prompt of each agent is a versioned file under ``backend/prompts/``.
The user prompt is assembled in code by :func:`build_user_prompt`, because it
carries the variable part of every call: execution time and the attached
snapshot/indicator payload.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


PROMPT_VERSIONS = {
    "news_analysis": "macroeconomic-news-v10",
    "technical_interpretation": "technical-interpretation-v4",
    "decision": "market-decision-v10",
}
# The macro report prompt is versioned per instrument: WDO already runs the
# structured report v8, while WIN keeps the legacy news prompt v7 until its
# own prompt is rewritten. Each instrument records the version it used.
NEWS_ANALYSIS_PROMPT_VERSIONS = {"WIN": "macroeconomic-news-v7", "WDO": "macroeconomic-news-v10"}
NEWS_ANALYSIS_PROMPT_FILES = {"WIN": "news_analysis_win_v7.txt", "WDO": "news_analysis_wdo_v10.txt"}
ANALYSIS_VERSIONS = {"technical_indicators": "technical-indicators-v2", **PROMPT_VERSIONS}
PROMPT_DIR = Path(__file__).with_name("prompts")

# Separates the execution header from the JSON payload; tests parse it back.
USER_PROMPT_JSON_MARKER = "--- CONTEXTO (JSON) ---"
REPORT_TIMEZONE = "America/Sao_Paulo"


def prompt_version(component: str, *, instrument: str | None = None) -> str:
    """Return the version of a prompt, resolving the instrument when needed."""
    if component not in PROMPT_VERSIONS:
        raise ValueError(f"Unknown prompt component: {component}")
    if component == "news_analysis":
        if instrument not in NEWS_ANALYSIS_PROMPT_VERSIONS:
            raise ValueError("news_analysis requires instrument WIN or WDO")
        return NEWS_ANALYSIS_PROMPT_VERSIONS[instrument]
    return PROMPT_VERSIONS[component]


def load_prompt(component: str, *, instrument: str | None = None) -> str:
    if component not in PROMPT_VERSIONS:
        raise ValueError(f"Unknown prompt component: {component}")
    if component == "news_analysis":
        if instrument not in NEWS_ANALYSIS_PROMPT_FILES:
            raise ValueError("news_analysis requires instrument WIN or WDO")
        filename = NEWS_ANALYSIS_PROMPT_FILES[instrument]
    elif component == "decision":
        filename = "decision_v10.txt"
    elif component == "technical_interpretation":
        filename = "technical_interpretation_v4.txt"
    else:
        filename = f"{component}_v1.txt"
    path = PROMPT_DIR / filename
    return path.read_text(encoding="utf-8")


def _report_timezone():
    """Return the report timezone, falling back to a fixed Brasília offset."""
    try:
        return ZoneInfo(REPORT_TIMEZONE)
    except Exception:
        return timezone(timedelta(hours=-3))


def build_user_prompt(context: dict, *, now: datetime | None = None) -> str:
    """Assemble the user message: execution header plus the intact context JSON.

    ``now`` is injectable so tests can assert the exact header.
    """
    moment = now if now is not None else datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(_report_timezone())
    lines = [
        "Dados da execução desta análise:",
        f"- data_utc: {moment.isoformat()}",
        f"- data_{REPORT_TIMEZONE.replace('/', '_')}: {local.isoformat()}",
        f"- fuso: {REPORT_TIMEZONE}",
    ]
    snapshot = context.get("snapshot") if isinstance(context, dict) else None
    if isinstance(snapshot, dict) and isinstance(snapshot.get("request_id"), str):
        lines.append(f"- request_id: {snapshot['request_id']}")
    lines.append("")
    lines.append(
        "Use exclusivamente os dados anexados em JSON como fonte desta requisição. "
        "O payload abaixo está íntegro e deve ser lido por completo; não invente "
        "campos ausentes nem ignore os que não forem relevantes."
    )
    lines.append("")
    lines.append(USER_PROMPT_JSON_MARKER)
    lines.append(json.dumps(context, ensure_ascii=False, allow_nan=False))
    return "\n".join(lines)


def version_records() -> list[dict]:
    return [
        {"component": component, "version": version}
        for component, version in sorted(ANALYSIS_VERSIONS.items())
    ]
