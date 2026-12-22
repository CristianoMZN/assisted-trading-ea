"""Read the market instruments that corroborate the macroeconomic reading.

The report states facts about the economy; the dollar index, the American
ten-year yield and the oil price are market readings, not dated facts. They
never enter the source list of the report: they reach the macro agent during
the research and, when the report mentions them, the decision agent as market
context.

The default chain reads CNBC first (one batched request for all missing
instruments) and falls back to Yahoo Finance for whatever CNBC could not
provide. ``MACRO_CORRELATION_PROVIDERS`` selects and orders the providers.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from backend.config import (
    DEFAULT_MACRO_CORRELATION_NAMES,
    macro_correlation_cnbc_url,
    macro_correlation_providers,
    macro_correlation_symbols,
    macro_correlation_url,
)


logger = logging.getLogger(__name__)


BROWSER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
# Logical symbol (kept in MarketReading.symbol and in the prompt context)
# mapped to the symbol understood by CNBC's quote service.
CNBC_SYMBOLS = {
    "DX-Y.NYB": ".DXY",
    "^TNX": "US10Y",
    "BZ=F": "@BZ.1",
}
CNBC_QUERY_PARAMS = {
    "requestMethod": "quick",
    "noform": "1",
    "partnerId": "2",
    "fund": "1",
    "exthrs": "1",
    "output": "json",
}
_VALID_PROVIDERS = frozenset({"cnbc", "yahoo"})
# Yahoo answers one symbol per call and refuses calls that arrive too close
# together; its readings are spaced. CNBC is read in a single batched call.
READ_INTERVAL_SECONDS = 1.5
# The readings are kept for a short while, so a run repeated in the same
# window does not spend the allowance of the endpoints.
CACHE_TTL_SECONDS = 120
_CACHED: dict[tuple, tuple[float, list[dict]]] = {}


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


def _utc_stamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _now_stamp() -> str:
    return _utc_stamp(datetime.now(timezone.utc))


def _parse_price(raw: object) -> float | None:
    """Parse a quote price, accepting strings such as ``"5.02%"``."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        price = float(raw)
    elif isinstance(raw, str):
        cleaned = raw.strip().replace("%", "").replace(",", "")
        if not cleaned:
            return None
        try:
            price = float(cleaned)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    return price


class MarketCorrelations:
    """Read the market instruments that follow the macro reading."""

    def __init__(
        self,
        *,
        symbols: tuple[str, ...] | None = None,
        providers: tuple[str, ...] | list[str] | None = None,
        url: str | None = None,
        cnbc_url: str | None = None,
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.symbols = symbols if symbols is not None else macro_correlation_symbols()
        self.providers = (
            macro_correlation_providers()
            if providers is None
            else self._validate_providers(providers)
        )
        self.url = url if url is not None else macro_correlation_url()
        self.cnbc_url = cnbc_url if cnbc_url is not None else macro_correlation_cnbc_url()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    @staticmethod
    def _validate_providers(providers: tuple[str, ...] | list[str]) -> tuple[str, ...]:
        cleaned = tuple(str(item).strip().lower() for item in providers)
        if not cleaned or any(item not in _VALID_PROVIDERS for item in cleaned):
            raise ValueError("providers must list cnbc and/or yahoo")
        return tuple(dict.fromkeys(cleaned))

    def _name(self, symbol: str) -> str:
        return DEFAULT_MACRO_CORRELATION_NAMES.get(symbol, symbol)

    def _cache_key(self) -> tuple:
        return (self.providers, tuple(self.symbols), self.cnbc_url, self.url)

    async def _get_json(self, url: str, *, params: dict | None = None) -> object:
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = await client.get(url, params=params, headers={"User-Agent": BROWSER_AGENT})
        except httpx.TimeoutException as exc:
            raise CorrelationError("A leitura de mercado excedeu o tempo limite.") from exc
        except httpx.HTTPError as exc:
            raise CorrelationError("A leitura de mercado não pôde ser executada.") from exc
        if response.status_code >= 400:
            raise CorrelationError(f"A leitura de mercado respondeu HTTP {response.status_code}.")
        try:
            return response.json()
        except ValueError as exc:
            raise CorrelationError("A leitura de mercado respondeu um corpo inválido.") from exc

    async def _read_yahoo(self, symbol: str) -> MarketReading:
        payload = await self._get_json(self.url.format(symbol=symbol))
        chart = payload.get("chart") if isinstance(payload, dict) else None
        results = chart.get("result") if isinstance(chart, dict) else None
        if not isinstance(results, list) or not results:
            raise CorrelationError("A leitura de mercado não trouxe resultado.")
        meta = results[0].get("meta") if isinstance(results[0], dict) else None
        if not isinstance(meta, dict):
            raise CorrelationError("A leitura de mercado não trouxe metadados.")
        price = _parse_price(meta.get("regularMarketPrice"))
        if price is None:
            raise CorrelationError("A leitura de mercado não trouxe preço.")
        moment = meta.get("regularMarketTime")
        observed_at = _now_stamp()
        if isinstance(moment, int) and not isinstance(moment, bool) and moment > 0:
            observed_at = _utc_stamp(datetime.fromtimestamp(moment, timezone.utc))
        return MarketReading(
            symbol=symbol,
            name=self._name(symbol),
            price=price,
            currency=str(meta.get("currency") or ""),
            observed_at=observed_at,
        )

    async def _read_cnbc(self, symbols: list[str]) -> dict[str, MarketReading]:
        """Read the requested symbols in one CNBC call, keyed by logical symbol."""
        if not symbols:
            return {}
        provider_symbols = {symbol: CNBC_SYMBOLS.get(symbol, symbol) for symbol in symbols}
        by_exact = {value: key for key, value in provider_symbols.items()}
        by_upper = {value.upper(): key for key, value in provider_symbols.items()}
        payload = await self._get_json(
            self.cnbc_url,
            params={**CNBC_QUERY_PARAMS, "symbols": "|".join(provider_symbols.values())},
        )
        result = payload.get("FormattedQuoteResult") if isinstance(payload, dict) else None
        items = result.get("FormattedQuote") if isinstance(result, dict) else None
        if not isinstance(items, list):
            raise CorrelationError("A leitura de mercado da CNBC não trouxe resultados.")

        readings: dict[str, MarketReading] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_symbol = item.get("symbol")
            if not isinstance(raw_symbol, str):
                continue
            logical = by_exact.get(raw_symbol) or by_upper.get(raw_symbol.upper())
            if logical is None or logical in readings:
                continue
            if str(item.get("code", 0)) != "0":
                continue
            price = _parse_price(item.get("last"))
            if price is None:
                continue
            currency_raw = item.get("currencyCode")
            currency = str(currency_raw).strip() if currency_raw else "USD"
            observed_at = _now_stamp()
            raw_time = item.get("last_time")
            if isinstance(raw_time, str) and raw_time.strip():
                try:
                    observed_at = _utc_stamp(datetime.fromisoformat(raw_time.strip()))
                except ValueError:
                    pass
            readings[logical] = MarketReading(
                symbol=logical,
                name=self._name(logical),
                price=price,
                currency=currency,
                observed_at=observed_at,
            )
        return readings

    async def read(self, symbol: str, provider: str | None = None) -> MarketReading:
        """Return one reading using ``provider`` (default: first configured provider)."""
        chosen = provider if provider is not None else self.providers[0]
        if chosen == "yahoo":
            return await self._read_yahoo(symbol)
        if chosen == "cnbc":
            readings = await self._read_cnbc([symbol])
            if symbol not in readings:
                raise CorrelationError("A leitura de mercado da CNBC não trouxe preço válido para o instrumento.")
            return readings[symbol]
        raise ValueError(f"Unknown market correlation provider: {chosen}")

    async def context(self) -> list[dict]:
        """Return the readings available, falling back across providers.

        Each provider only fetches the instruments still missing. A symbol
        that no provider could deliver is skipped with a warning, never
        aborting the run. Non-empty readings are cached for a short while per
        effective configuration.
        """
        cache_key = self._cache_key()
        cached = _CACHED.get(cache_key)
        if cached is not None and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
            return [dict(reading) for reading in cached[1]]

        collected: dict[str, MarketReading] = {}
        for provider in self.providers:
            missing = [symbol for symbol in self.symbols if symbol not in collected]
            if not missing:
                break
            if provider == "cnbc":
                try:
                    collected.update(await self._read_cnbc(missing))
                except CorrelationError as exc:
                    logger.warning("Market reading provider unavailable provider=cnbc detail=%s", exc)
                continue
            for index, symbol in enumerate(missing):
                if index:
                    await asyncio.sleep(READ_INTERVAL_SECONDS)
                try:
                    collected[symbol] = await self._read_yahoo(symbol)
                except CorrelationError as exc:
                    logger.info(
                        "Market reading provider attempt failed provider=yahoo symbol=%s detail=%s",
                        symbol, exc,
                    )

        for symbol in self.symbols:
            if symbol not in collected:
                logger.warning(
                    "Market reading unavailable symbol=%s providers=%s detail=%s",
                    symbol, ",".join(self.providers),
                    "nenhum provedor configurado devolveu uma cotação válida.",
                )

        readings = [collected[symbol].as_context() for symbol in self.symbols if symbol in collected]
        if readings:
            _CACHED[cache_key] = (time.monotonic(), readings)
        return [dict(reading) for reading in readings]
