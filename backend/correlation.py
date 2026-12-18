"""Read the market instruments that corroborate the macroeconomic reading.

The report states facts about the economy; the dollar index, the American
ten-year yield and the oil price are market readings, not dated facts. They
never enter the source list of the report: they reach the decision agent as
market context.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from backend.config import (
    DEFAULT_MACRO_CORRELATION_NAMES,
    macro_correlation_symbols,
    macro_correlation_url,
)


logger = logging.getLogger(__name__)


CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
BROWSER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
# The public endpoint answers with HTTP 429 when the calls arrive too close
# to each other; the readings are spaced and the run continues without them.
READ_INTERVAL_SECONDS = 1.5
# The readings are kept for a short while, so a run repeated in the same
# window does not spend the allowance of the endpoint.
CACHE_TTL_SECONDS = 120
_CACHED: dict[str, tuple[float, list[dict]]] = {}


class CorrelationError(RuntimeError):
    """Raised when the market readings cannot be read."""


@dataclass(frozen=True)
class MarketReading:
    """One market instrument read as macro context."""

    symbol: str
    name: str
    price: float
    currency: str
    observed_at: str

    def as_context(self) -> dict:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "price": self.price,
            "currency": self.currency,
            "observed_at": self.observed_at,
        }


class MarketCorrelations:
    """Read the market instruments that follow the macro reading."""

    def __init__(
        self,
        *,
        symbols: tuple[str, ...] | None = None,
        url: str | None = None,
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.symbols = symbols if symbols is not None else macro_correlation_symbols()
        self.url = url if url is not None else macro_correlation_url()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def _name(self, symbol: str) -> str:
        return DEFAULT_MACRO_CORRELATION_NAMES.get(symbol, symbol)

    async def read(self, symbol: str) -> MarketReading:
        """Return the last reading of one instrument."""
        url = self.url.format(symbol=symbol)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.get(url, headers={"User-Agent": BROWSER_AGENT})
        except httpx.TimeoutException as exc:
            raise CorrelationError("A leitura de mercado excedeu o tempo limite.") from exc
        except httpx.HTTPError as exc:
            raise CorrelationError("A leitura de mercado não pôde ser executada.") from exc
        if response.status_code >= 400:
            raise CorrelationError(f"A leitura de mercado respondeu HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise CorrelationError("A leitura de mercado respondeu um corpo inválido.") from exc
        chart = payload.get("chart") if isinstance(payload, dict) else None
        results = chart.get("result") if isinstance(chart, dict) else None
        if not isinstance(results, list) or not results:
            raise CorrelationError("A leitura de mercado não trouxe resultado.")
        meta = results[0].get("meta") if isinstance(results[0], dict) else None
        if not isinstance(meta, dict):
            raise CorrelationError("A leitura de mercado não trouxe metadados.")
        price = meta.get("regularMarketPrice")
        if not isinstance(price, (int, float)) or isinstance(price, bool):
            raise CorrelationError("A leitura de mercado não trouxe preço.")
        moment = meta.get("regularMarketTime")
        observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        if isinstance(moment, int) and not isinstance(moment, bool) and moment > 0:
            observed_at = datetime.fromtimestamp(moment, timezone.utc).isoformat().replace("+00:00", "Z")
        return MarketReading(
            symbol=symbol,
            name=self._name(symbol),
            price=float(price),
            currency=str(meta.get("currency") or ""),
            observed_at=observed_at,
        )

    async def context(self) -> list[dict]:
        """Return the readings available, ignoring the instruments that failed.

        The reading is kept for a short while: the public endpoint refuses the
        calls that arrive too close to each other, and a run repeated in the
        same window must not spend the allowance of the endpoint.
        """
        cached = _CACHED.get(self.url)
        if cached is not None and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
            return [dict(reading) for reading in cached[1]]
        readings: list[dict] = []
        for index, symbol in enumerate(self.symbols):
            if index:
                await asyncio.sleep(READ_INTERVAL_SECONDS)
            try:
                readings.append((await self.read(symbol)).as_context())
            except CorrelationError as exc:
                logger.warning("Market reading unavailable symbol=%s detail=%s", symbol, exc)
        if readings:
            _CACHED[self.url] = (time.monotonic(), readings)
        return [dict(reading) for reading in readings]
