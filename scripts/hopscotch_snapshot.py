"""Generate a current, synthetic contract-1.4 snapshot for HTTP smoke tests."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.backend_contract import MAX_WINDOW_MINUTES, MIN_WINDOW_MINUTES, validate_request


WINDOW_MINUTES_HELP = (
    f"M5 history window in 5-minute steps, from {MIN_WINDOW_MINUTES} (24 hours, default) "
    f"to {MAX_WINDOW_MINUTES} (7 days)"
)


def stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def make_snapshot(instrument: str, broker_symbol: str, bid: float, ask: float,
                  window_minutes: int = MIN_WINDOW_MINUTES, *, entry_strictness: int | None = None) -> dict:
    if not MIN_WINDOW_MINUTES <= window_minutes <= MAX_WINDOW_MINUTES or window_minutes % 5:
        raise ValueError("window_minutes must be a multiple of 5 between 24 hours and 7 days")
    template = Path(__file__).resolve().parents[1] / "contracts/examples/request-valid.json"
    payload = json.loads(template.read_text(encoding="utf-8"))
    if entry_strictness is None:
        payload["preferences"].pop("entry_strictness", None)
    else:
        payload["preferences"]["entry_strictness"] = entry_strictness
    now = datetime.now(timezone.utc).replace(microsecond=0)
    payload["request_id"] = __import__("uuid").uuid4().__str__()
    payload["sent_at"] = stamp(now)
    payload["instrument"] = {"logical_symbol": instrument, "broker_symbol": broker_symbol}
    payload["window"] = {"from": stamp(now - timedelta(minutes=window_minutes)), "to": stamp(now)}
    payload["history_first_available_at"] = stamp(now - timedelta(minutes=window_minutes + 5))
    payload["current_quote"].update({"timestamp": stamp(now), "bid": bid, "ask": ask, "last": ask})
    payload["tick_flow"].update({"from": stamp(now - timedelta(minutes=1)), "to": stamp(now)})
    tick = payload["symbol_properties"]["tick_size"]
    base = round(ask / tick) * tick
    payload["candles"] = []
    candle_count = window_minutes // 5
    for index in range(candle_count):
        close = base + (index - candle_count + 1) * tick
        payload["candles"].append({
            "timestamp": stamp(now - timedelta(minutes=5 * (candle_count - index))),
            "open": close - tick, "high": close + tick, "low": close - 2 * tick,
            "close": close, "tick_volume": 100, "real_volume": None,
            "buy_volume": None, "sell_volume": None,
        })
    payload["terminal_indicators"]["source"] = "synthetic"
    payload["terminal_indicators"]["values"] = [
        {
            "timestamp": candle["timestamp"],
            "ema_9": None,
            "ema_20": None,
            "ema_50": None,
            "rsi_14": None,
            "atr_14": None,
            "daily_vwap": None,
        }
        for candle in payload["candles"]
    ][-288:]
    payload["unavailable_fields"] = list(dict.fromkeys([
        *payload["unavailable_fields"],
        "terminal_indicators.ema_9",
        "terminal_indicators.ema_20",
        "terminal_indicators.ema_50",
        "terminal_indicators.rsi_14",
        "terminal_indicators.atr_14",
        "terminal_indicators.daily_vwap",
    ]))
    validate_request(payload)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instrument", choices=("WIN", "WDO"), required=True)
    parser.add_argument("--broker-symbol", required=True)
    parser.add_argument("--bid", required=True, type=float)
    parser.add_argument("--ask", required=True, type=float)
    parser.add_argument("--window-minutes", type=int, default=MIN_WINDOW_MINUTES, help=WINDOW_MINUTES_HELP)
    parser.add_argument("--entry-strictness", type=int, help="0 to 100; omit to use the backend default")
    args = parser.parse_args()
    if args.bid <= 0 or args.ask < args.bid:
        parser.error("require 0 < bid <= ask")
    try:
        payload = make_snapshot(args.instrument, args.broker_symbol, args.bid, args.ask, args.window_minutes,
                                entry_strictness=args.entry_strictness)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
