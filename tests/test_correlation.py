import asyncio
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.parse import unquote

import httpx

from backend.config import macro_correlation_cnbc_url, macro_correlation_providers, macro_correlation_url
from backend.correlation import _CACHED, CorrelationError, MarketCorrelations


YAHOO_URL = "https://yahoo.test/chart/{symbol}?interval=1d&range=5d"
CNBC_URL = "https://cnbc.test/quote"

CHART = {
    "chart": {"result": [{
        "meta": {
            "symbol": "DX-Y.NYB", "currency": "USD",
            "regularMarketPrice": 106.303, "regularMarketTime": 1797619811,
        },
    }]},
}

CNBC_ITEMS = [
    {
        "symbol": ".DXY", "code": 0, "last": "106.127", "currencyCode": "USD",
        "last_time": "2026-12-22T16:55:03.000-0500",
    },
    {
        "symbol": "US10Y", "code": 0, "last": "5.02%", "currencyCode": None,
        "last_time": "2026-12-22T16:52:00.000-0500",
    },
    {
        "symbol": "@BZ.1", "code": 0, "last": "93.93", "currencyCode": "USD",
        "last_time": "2026-12-22T16:42:28.000-0500", "realTime": "false",
    },
]


def yahoo_payload(price, moment=1797619811, currency="USD"):
    return {
        "chart": {"result": [{
            "meta": {
                "currency": currency,
                "regularMarketPrice": price,
                "regularMarketTime": moment,
            },
        }]},
    }


def cnbc_envelope(items):
    return {"FormattedQuoteResult": {"FormattedQuote": items}}


def yahoo_symbol_of(request):
    return unquote(request.url.path).rsplit("/", 1)[-1]


class MarketCorrelationsTests(unittest.TestCase):
    def setUp(self):
        _CACHED.clear()
        self.addCleanup(_CACHED.clear)
        spacing = patch("backend.correlation.READ_INTERVAL_SECONDS", 0)
        spacing.start()
        self.addCleanup(spacing.stop)

    def client(self, respond, **kwargs):
        transport = httpx.MockTransport(respond)
        kwargs.setdefault("symbols", ("DX-Y.NYB", "^TNX", "BZ=F"))
        return MarketCorrelations(
            url=YAHOO_URL, cnbc_url=CNBC_URL, transport=transport, **kwargs
        )

    def cnbc_only_client(self, items=CNBC_ITEMS):
        calls = []

        def respond(request):
            calls.append(request)
            requested = request.url.params.get("symbols", "").split("|")
            filtered = [item for item in items if item["symbol"] in requested]
            return httpx.Response(200, json=cnbc_envelope(filtered))

        client = self.client(respond, providers=("cnbc",))
        return client, calls

    def test_cnbc_batch_reads_all_instruments_in_one_request(self):
        client, calls = self.cnbc_only_client()
        readings = asyncio.run(client.context())

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].url.host, "cnbc.test")
        self.assertEqual(calls[0].url.params["symbols"], ".DXY|US10Y|@BZ.1")
        self.assertEqual([item["symbol"] for item in readings], ["DX-Y.NYB", "^TNX", "BZ=F"])
        self.assertEqual([item["name"] for item in readings], ["dxy", "us10y", "brent"])

    def test_cnbc_parses_yield_percent_missing_currency_and_offset_time(self):
        client, _calls = self.cnbc_only_client()
        readings = asyncio.run(client.context())

        self.assertEqual(readings[0]["price"], 106.127)
        self.assertEqual(readings[0]["observed_at"], "2026-12-22T21:55:03Z")
        us10y = readings[1]
        self.assertEqual(us10y["price"], 5.02)
        self.assertEqual(us10y["currency"], "USD")
        self.assertEqual(us10y["observed_at"], "2026-12-22T21:52:00Z")
        self.assertEqual(readings[2]["price"], 93.93)
        self.assertEqual(readings[2]["observed_at"], "2026-12-22T21:42:28Z")
        for item in readings:
            self.assertEqual(
                set(item), {"symbol", "name", "price", "currency", "observed_at"}
            )

    def test_cnbc_partial_invalid_items_fall_back_only_missing_symbols_to_yahoo(self):
        partial_items = [
            CNBC_ITEMS[0],
            {**CNBC_ITEMS[1], "code": 1},
            {**CNBC_ITEMS[2], "last": "N/A"},
        ]
        cnbc_calls = []
        yahoo_symbols = []
        yahoo_prices = {"^TNX": 5.11, "BZ=F": 94.5}

        def respond(request):
            if request.url.host == "cnbc.test":
                cnbc_calls.append(request)
                return httpx.Response(200, json=cnbc_envelope(partial_items))
            symbol = yahoo_symbol_of(request)
            yahoo_symbols.append(symbol)
            return httpx.Response(200, json=yahoo_payload(yahoo_prices[symbol]))

        client = self.client(respond, providers=("cnbc", "yahoo"))
        readings = asyncio.run(client.context())

        self.assertEqual(len(cnbc_calls), 1)
        self.assertEqual(yahoo_symbols, ["^TNX", "BZ=F"])
        self.assertEqual([item["symbol"] for item in readings], ["DX-Y.NYB", "^TNX", "BZ=F"])
        self.assertEqual(readings[0]["price"], 106.127)
        self.assertEqual(readings[1]["price"], 5.11)
        self.assertEqual(readings[2]["price"], 94.5)

    def test_cnbc_http_429_falls_back_to_yahoo_for_all_symbols(self):
        cnbc_calls = []
        yahoo_calls = []

        def respond(request):
            if request.url.host == "cnbc.test":
                cnbc_calls.append(request)
                return httpx.Response(429, text="Too Many Requests")
            yahoo_calls.append(request)
            return httpx.Response(200, json=yahoo_payload(101.5, moment=1797619811))

        client = self.client(respond, providers=("cnbc", "yahoo"))
        readings = asyncio.run(client.context())

        self.assertEqual(len(cnbc_calls), 1)
        self.assertEqual(len(yahoo_calls), 3)
        self.assertEqual([item["price"] for item in readings], [101.5, 101.5, 101.5])
        expected_time = datetime.fromtimestamp(1797619811, timezone.utc).isoformat().replace("+00:00", "Z")
        self.assertEqual(readings[0]["observed_at"], expected_time)
        self.assertEqual(readings[0]["currency"], "USD")

    def test_yahoo_only_provider_does_not_call_cnbc(self):
        calls = []

        def respond(request):
            calls.append(request.url.host)
            return httpx.Response(200, json=yahoo_payload(105.0))

        client = self.client(respond, providers=("yahoo",))
        readings = asyncio.run(client.context())

        self.assertEqual(calls, ["yahoo.test", "yahoo.test", "yahoo.test"])
        self.assertEqual([item["price"] for item in readings], [105.0, 105.0, 105.0])

    def test_cnbc_only_provider_does_not_fall_back_to_yahoo(self):
        hosts = []

        def respond(request):
            hosts.append(request.url.host)
            if request.url.host == "cnbc.test":
                return httpx.Response(503)
            return httpx.Response(200, json=yahoo_payload(105.0))

        client = self.client(respond, providers=("cnbc",))
        self.assertEqual(asyncio.run(client.context()), [])
        self.assertEqual(hosts, ["cnbc.test"])

    def test_all_providers_failing_returns_empty_and_does_not_cache_empty_result(self):
        failing = True

        def respond(request):
            if failing or request.url.host == "cnbc.test":
                return httpx.Response(503)
            return httpx.Response(200, json=yahoo_payload(105.0))

        client = self.client(respond, providers=("cnbc", "yahoo"))
        self.assertEqual(asyncio.run(client.context()), [])
        self.assertEqual(_CACHED, {})

        failing = False
        readings = asyncio.run(client.context())
        self.assertEqual(len(readings), 3)

    def test_cache_avoids_second_request_and_is_scoped_to_configuration(self):
        client_a, calls = self.cnbc_only_client()
        first = asyncio.run(client_a.context())
        second = asyncio.run(client_a.context())
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 1)

        # Different requested symbols with the same endpoints must not reuse
        # the cached list of another configuration.
        other = self.client(
            lambda request: httpx.Response(200, json=cnbc_envelope(CNBC_ITEMS)),
            providers=("cnbc",),
            symbols=("BZ=F",),
        )
        result = asyncio.run(other.context())
        self.assertEqual([item["symbol"] for item in result], ["BZ=F"])
        self.assertEqual(len(calls), 1)

    def test_read_supports_explicit_provider_and_configured_default(self):
        def respond(request):
            if request.url.host == "cnbc.test":
                return httpx.Response(200, json=cnbc_envelope(CNBC_ITEMS))
            return httpx.Response(200, json=CHART)

        cnbc_first = self.client(respond, providers=("cnbc", "yahoo"))
        self.assertEqual(asyncio.run(cnbc_first.read("DX-Y.NYB")).price, 106.127)
        yahoo_reading = asyncio.run(cnbc_first.read("DX-Y.NYB", provider="yahoo"))
        self.assertEqual(yahoo_reading.price, 106.303)
        expected_time = datetime.fromtimestamp(1797619811, timezone.utc).isoformat().replace("+00:00", "Z")
        self.assertEqual(yahoo_reading.observed_at, expected_time)

        yahoo_first = self.client(respond, providers=("yahoo",))
        self.assertEqual(asyncio.run(yahoo_first.read("DX-Y.NYB")).price, 106.303)

    def test_read_reports_missing_price_and_http_or_body_errors(self):
        invalid_meta = MarketCorrelations(
            url=YAHOO_URL,
            cnbc_url=CNBC_URL,
            providers=("yahoo",),
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"chart": {"result": [{"meta": {"symbol": "X"}}]}})
            ),
        )
        with self.assertRaises(CorrelationError):
            asyncio.run(invalid_meta.read("DX-Y.NYB", provider="yahoo"))

        for response in (
            httpx.Response(503),
            httpx.Response(200, text="not json"),
            httpx.Response(200, json={"FormattedQuoteResult": {"FormattedQuote": "bad"}}),
        ):
            provider = "cnbc" if "FormattedQuoteResult" in response.text else "yahoo"
            client = self.client(lambda _r, resp=response: resp, providers=(provider,))
            with self.assertRaises(CorrelationError):
                asyncio.run(client.read("DX-Y.NYB", provider=provider))

        with self.assertRaises(ValueError):
            asyncio.run(self.client(lambda _r: httpx.Response(200)).read("DX-Y.NYB", provider="bloomberg"))

    def test_constructor_rejects_invalid_providers(self):
        for bad in ((), ("bloomberg",), ("cnbc", "")):
            with self.assertRaises(ValueError):
                self.client(lambda _r: httpx.Response(200), providers=bad)


class MarketCorrelationConfigTests(unittest.TestCase):
    KEYS = ("MACRO_CORRELATION_PROVIDERS", "MACRO_CORRELATION_CNBC_URL", "MACRO_CORRELATION_URL")

    def environ_without(self, values):
        env = {k: v for k, v in os.environ.items() if k not in self.KEYS}
        env.update(values)
        return patch.dict(os.environ, env, clear=True)

    def test_default_providers_and_urls(self):
        with self.environ_without({}):
            self.assertEqual(macro_correlation_providers(), ("cnbc", "yahoo"))
            self.assertEqual(
                macro_correlation_cnbc_url(),
                "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol",
            )
            self.assertIn("{symbol}", macro_correlation_url())

    def test_custom_provider_order_and_deduplication(self):
        for raw, expected in (
            ("yahoo", ("yahoo",)),
            (" cnbc ", ("cnbc",)),
            ("YAHOO, CNBC", ("yahoo", "cnbc")),
            ("cnbc,cnbc", ("cnbc",)),
        ):
            with self.environ_without({"MACRO_CORRELATION_PROVIDERS": raw}):
                self.assertEqual(macro_correlation_providers(), expected)

    def test_invalid_providers_and_urls_raise_value_error(self):
        for raw in ("", "   ", "bloomberg", "cnbc,,yahoo", ",cnbc"):
            with self.environ_without({"MACRO_CORRELATION_PROVIDERS": raw}):
                with self.assertRaises(ValueError):
                    macro_correlation_providers()

        for bad_url in ("", "ftp://quote.example"):
            with self.environ_without({"MACRO_CORRELATION_CNBC_URL": bad_url}):
                with self.assertRaises(ValueError):
                    macro_correlation_cnbc_url()

        with self.environ_without({"MACRO_CORRELATION_URL": "https://example.test/chart"}):
            with self.assertRaises(ValueError):
                macro_correlation_url()


if __name__ == "__main__":
    unittest.main()
