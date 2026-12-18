"""Read the public economic calendar that backs the report event list.

The calendar feed carries the expectation and the previous reading of each
event. It carries no Brazilian event and no actual result: the actual value
must come from a page the research opened.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from backend.config import macro_calendar_currencies, macro_calendar_url
from backend.prompts import REPORT_TIMEZONE


logger = logging.getLogger(__name__)


# The report timezone of the project; the calendar times are shown in it.
REPORT_ZONE = ZoneInfo(REPORT_TIMEZONE)
# The feed announces the importance of an event; the report states the
# direction, so the level is only an input for the model.
IMPACT_LEVELS = {"High": "high", "Medium": "medium", "Low": "low"}
# The public feed answers with HTTP 429 when the calls arrive too close to
# each other. The reading is kept for a while, so repeated runs of the command
# do not spend the allowance of the feed.
CACHE_TTL_SECONDS = 600
_CACHED: dict[str, tuple[float, list[dict]]] = {}


class CalendarError(RuntimeError):
    """Raised when the economic calendar cannot be read."""


@dataclass(frozen=True)
class CalendarEvent:
    """One economic event of the calendar."""

    name: str
    currency: str
    time_brl: str
    impact_level: str
    forecast: str
    previous: str
    scheduled_state: str

    def as_context(self) -> dict:
        return {
            "name": self.name,
            "currency": self.currency,
            "time_brl": self.time_brl,
            "impact_level": self.impact_level,
            "forecast": self.forecast,
            "previous": self.previous,
            "scheduled_state": self.scheduled_state,
        }


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _stamp(value: datetime) -> str:
    return value.astimezone(REPORT_ZONE).isoformat()


class EconomicCalendar:
    """Read the economic calendar feed."""

    def __init__(
        self,
        *,
        url: str | None = None,
        currencies: tuple[str, ...] | None = None,
        timeout_seconds: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.url = url if url is not None else macro_calendar_url()
        self.currencies = currencies if currencies is not None else macro_calendar_currencies()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def read(self, *, now: datetime | None = None) -> list[CalendarEvent]:
        """Return the events of the calendar, most recent first."""
        moment = now if now is not None else datetime.now(timezone.utc)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.get(self.url, headers={"Accept": "application/json"})
        except httpx.TimeoutException as exc:
            raise CalendarError("O calendário econômico excedeu o tempo limite.") from exc
        except httpx.HTTPError as exc:
            raise CalendarError("O calendário econômico não pôde ser lido.") from exc
        if response.status_code >= 400:
            raise CalendarError(f"O calendário econômico respondeu HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise CalendarError("O calendário econômico respondeu um corpo inválido.") from exc
        if not isinstance(payload, list):
            raise CalendarError("O calendário econômico respondeu um corpo inválido.")
        events: list[CalendarEvent] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            currency = str(item.get("country") or "").strip().upper()
            if self.currencies and currency not in self.currencies:
                continue
            name = str(item.get("title") or "").strip()
            scheduled = _parse_time(item.get("date"))
            if not name or scheduled is None:
                continue
            # Only the events around the execution are relevant: the past
            # carries the reading that was published, the future the pending
            # ones.
            if scheduled < moment - timedelta(hours=24):
                continue
            if scheduled > moment + timedelta(days=7):
                continue
            events.append(CalendarEvent(
                name=name[:120],
                currency=currency,
                time_brl=_stamp(scheduled),
                impact_level=IMPACT_LEVELS.get(str(item.get("impact") or ""), "low"),
                forecast=str(item.get("forecast") or "")[:60],
                previous=str(item.get("previous") or "")[:60],
                scheduled_state="upcoming" if scheduled > moment else "released",
            ))
        events.sort(key=lambda event: event.time_brl)
        return events

    async def context(self, *, now: datetime | None = None) -> list[dict]:
        """Return the events as the context block of the report.

        The reading is kept for a short while: the public feed refuses the
        calls that arrive too close to each other, and a run repeated in the
        same hour must not spend the allowance of the feed.
        """
        moment = now if now is not None else datetime.now(timezone.utc)
        cached = _CACHED.get(self.url)
        if cached is not None and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
            return [dict(event) for event in cached[1]]
        events = await self.read(now=moment)
        context = [event.as_context() for event in events]
        _CACHED[self.url] = (time.monotonic(), context)
        return [dict(event) for event in context]
