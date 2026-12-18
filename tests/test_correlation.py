import asyncio
import unittest

import httpx

from backend.correlation import CorrelationError, MarketCorrelations


CHART = {
    "chart": {"result": [{
        "meta": {
            "symbol": "DX-Y.NYB", "currency": "USD",
            "regularMarketPrice": 106.303, "regularMarketTime": 1797619811,
        },
    }]},
}


class MarketCorrelationsTests(unittest.TestCase):
    def readings(self, payload, symbols=("DX-Y.NYB",)):
        transport = httpx.MockTransport(lambda _request: httpx.Response(200, json=payload))
        return MarketCorrelations(symbols=symbols, transport=transport)

    def test_last_reading_is_reported_with_its_time(self):
        correlations = self.readings(CHART)
        reading = asyncio.run(correlations.read("DX-Y.NYB"))
        self.assertEqual(reading.price, 106.303)
        self.assertEqual(reading.currency, "USD")
        self.assertEqual(reading.name, "dxy")
        self.assertTrue(reading.observed_at.endswith("Z"))

    def test_instrument_without_a_price_is_reported_as_an_error(self):
        correlations = self.readings({"chart": {"result": [{"meta": {"symbol": "X"}}]}})
        with self.assertRaises(CorrelationError):
            asyncio.run(correlations.read("DX-Y.NYB"))

    def test_http_failure_is_reported_as_an_error(self):
        transport = httpx.MockTransport(lambda _request: httpx.Response(503))
        correlations = MarketCorrelations(symbols=("DX-Y.NYB",), transport=transport)
        with self.assertRaises(CorrelationError):
            asyncio.run(correlations.read("DX-Y.NYB"))

    def test_context_skips_the_instrument_that_failed(self):
        def respond(request):
            if "DX-Y.NYB" in str(request.url):
                return httpx.Response(200, json=CHART)
            return httpx.Response(503)

        transport = httpx.MockTransport(respond)
        correlations = MarketCorrelations(symbols=("DX-Y.NYB", "BZ=F"), transport=transport)
        context = asyncio.run(correlations.context())
        self.assertEqual([item["symbol"] for item in context], ["DX-Y.NYB"])

    def test_context_keeps_the_reading_for_a_short_while(self):
        calls = []

        def respond(request):
            calls.append(str(request.url))
            return httpx.Response(200, json=CHART)

        transport = httpx.MockTransport(respond)
        correlations = MarketCorrelations(symbols=("DX-Y.NYB",), transport=transport)
        first = asyncio.run(correlations.context())
        second = asyncio.run(correlations.context())
        self.assertEqual(first, second)
        # The second read came from the cache: the endpoint was asked once.
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
