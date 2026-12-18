import asyncio
import unittest
from datetime import datetime, timezone

import httpx

from backend.calendar import CalendarError, EconomicCalendar


FEED = [
    {"title": "Core PPI m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00",
     "impact": "High", "forecast": "0.2%", "previous": "0.3%"},
    {"title": "Official Bank Rate", "country": "GBP", "date": "2026-12-17T07:00:00-05:00",
     "impact": "High", "forecast": "4.25%", "previous": "4.00%"},
    {"title": "Evento antigo", "country": "USD", "date": "2025-01-02T08:30:00-05:00",
     "impact": "High", "forecast": "", "previous": ""},
]


class EconomicCalendarTests(unittest.TestCase):
    def calendar(self, payload, **kwargs):
        transport = httpx.MockTransport(lambda _request: httpx.Response(200, json=payload))
        return EconomicCalendar(transport=transport, **kwargs)

    def test_events_keep_the_expectation_and_the_previous_reading(self):
        calendar = self.calendar(FEED, currencies=("USD", "GBP"))
        now = datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc)
        events = asyncio.run(calendar.read(now=now))
        names = [event.name for event in events]
        self.assertIn("Core PPI m/m", names)
        self.assertIn("Official Bank Rate", names)
        # The event of the previous year is outside the window of the run.
        self.assertNotIn("Evento antigo", names)
        ppi = next(event for event in events if event.name == "Core PPI m/m")
        self.assertEqual(ppi.forecast, "0.2%")
        self.assertEqual(ppi.previous, "0.3%")
        self.assertEqual(ppi.impact_level, "high")
        self.assertEqual(ppi.scheduled_state, "released")

    def test_currencies_outside_the_configuration_are_dropped(self):
        calendar = self.calendar(FEED, currencies=("USD",))
        now = datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc)
        events = asyncio.run(calendar.read(now=now))
        self.assertEqual([event.currency for event in events], ["USD"])

    def test_time_is_expressed_in_the_report_timezone(self):
        calendar = self.calendar(FEED, currencies=("USD",))
        now = datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc)
        events = asyncio.run(calendar.read(now=now))
        ppi = next(event for event in events if event.name == "Core PPI m/m")
        # 08:30 in New York is 10:30 in Brasilia.
        self.assertIn("10:30", ppi.time_brl)
        self.assertIn("-03:00", ppi.time_brl)

    def test_upcoming_event_is_marked_as_upcoming(self):
        calendar = self.calendar(FEED, currencies=("USD",))
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        events = asyncio.run(calendar.read(now=now))
        ppi = next(event for event in events if event.name == "Core PPI m/m")
        self.assertEqual(ppi.scheduled_state, "upcoming")

    def test_invalid_body_is_reported_as_an_error(self):
        transport = httpx.MockTransport(lambda _request: httpx.Response(200, json={"events": []}))
        calendar = EconomicCalendar(transport=transport)
        with self.assertRaises(CalendarError):
            asyncio.run(calendar.read())

    def test_http_failure_is_reported_as_an_error(self):
        transport = httpx.MockTransport(lambda _request: httpx.Response(503))
        calendar = EconomicCalendar(transport=transport)
        with self.assertRaises(CalendarError) as caught:
            asyncio.run(calendar.read())
        self.assertIn("503", str(caught.exception))

    def test_context_keeps_the_reading_for_a_short_while(self):
        calls = []

        def respond(request):
            calls.append(str(request.url))
            return httpx.Response(200, json=FEED)

        transport = httpx.MockTransport(respond)
        calendar = EconomicCalendar(url="https://calendar.example/feed.json", transport=transport)
        now = datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc)
        first = asyncio.run(calendar.context(now=now))
        second = asyncio.run(calendar.context(now=now))
        self.assertEqual(first, second)
        # The second read came from the cache: the feed was asked once.
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
