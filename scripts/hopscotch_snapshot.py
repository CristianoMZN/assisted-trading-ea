"""Generate a current, synthetic contract-1.5 snapshot for HTTP smoke tests."""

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


def _position_feedback_defaults(payload: dict, bid: float, ask: float, now: datetime,
                                overrides: dict, opened_minutes_ago: float) -> dict:
    if opened_minutes_ago < 0:
        raise ValueError("position_opened_minutes_ago must be non-negative")
    preferences = payload["preferences"]
    tick = payload["symbol_properties"]["tick_size"]
    direction = overrides.get("direction", "BUY")
    entry_default = round((ask if direction == "BUY" else bid) / tick) * tick
    entry = overrides.get("entry_price", entry_default)
    stop_distance = float(preferences["stop_distance_points"])
    rr_multiple = 2.0 if preferences["risk_reward"] == "1:2" else 3.0
    sign = 1.0 if direction == "BUY" else -1.0
    defaults = {
        "position_id": "987654321",
        "direction": direction,
        "volume": float(preferences["contracts"]),
        "entry_price": entry,
        "stop_loss": entry - sign * stop_distance,
        "take_profit": entry + sign * stop_distance * rr_multiple,
        "opened_at": stamp(now - timedelta(minutes=opened_minutes_ago)),
        "daily_realized_points": 0.0,
    }
    merged = {**defaults, **overrides}
    if "unrealized_profit" not in overrides and isinstance(merged.get("entry_price"), (int, float)):
        exit_price = bid if merged["direction"] == "BUY" else ask
        unrealized_points = (exit_price - merged["entry_price"]) * sign
        tick_value = payload["symbol_properties"]["tick_value_profit"]
        merged["unrealized_profit"] = round(unrealized_points / tick * tick_value * float(merged["volume"]), 2)
    return merged


def parse_entry_types(value: str | list[str]) -> list[str]:
    items = [part.strip().upper() for part in value.split(",")] if isinstance(value, str) else list(value)
    if not items or any(not item for item in items):
        raise ValueError("entry_types must list at least one of MARKET, LIMIT, STOP")
    invalid = [item for item in items if item not in ("MARKET", "LIMIT", "STOP")]
    if invalid:
        raise ValueError(f"entry_types contains unsupported values: {', '.join(str(i) for i in invalid)} (use MARKET, LIMIT, STOP)")
    if len(set(items)) != len(items):
        raise ValueError("entry_types must not repeat the same type")
    return items


def make_snapshot(instrument: str, broker_symbol: str, bid: float, ask: float,
                  window_minutes: int = MIN_WINDOW_MINUTES, *, entry_strictness: int | None = None,
                  allowed_entry_types: str | list[str] | None = None,
                  position_feedback: dict | None = None,
                  position_opened_minutes_ago: float = 30.0) -> dict:
    if not MIN_WINDOW_MINUTES <= window_minutes <= MAX_WINDOW_MINUTES or window_minutes % 5:
        raise ValueError("window_minutes must be a multiple of 5 between 24 hours and 7 days")
    template = Path(__file__).resolve().parents[1] / "contracts/examples/request-valid.json"
    payload = json.loads(template.read_text(encoding="utf-8"))
    payload.pop("position_feedback", None)
    if entry_strictness is None:
        payload["preferences"].pop("entry_strictness", None)
    else:
        payload["preferences"]["entry_strictness"] = entry_strictness
    if allowed_entry_types is None:
        payload["preferences"].pop("allowed_entry_types", None)
    else:
        payload["preferences"]["allowed_entry_types"] = parse_entry_types(allowed_entry_types)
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
    if position_feedback is not None:
        if not isinstance(position_feedback, dict):
            raise ValueError("position_feedback must be a JSON object")
        payload["position_feedback"] = _position_feedback_defaults(
            payload, bid, ask, now, position_feedback, position_opened_minutes_ago
        )
    validate_request(payload)
    return payload


def position_feedback_cli_overrides(args: argparse.Namespace) -> dict | None:
    if not getattr(args, "with_position_feedback", False):
        return None
    overrides: dict = {}
    for arg_name, field_name in (
        ("position_direction", "direction"),
        ("position_entry_price", "entry_price"),
        ("position_sl", "stop_loss"),
        ("position_tp", "take_profit"),
        ("position_daily_realized", "daily_realized_points"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            overrides[field_name] = value
    return overrides


def add_position_feedback_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--with-position-feedback", action="store_true",
                        help="include position_feedback so POST /v1/analyze runs position feedback instead of entry analysis")
    parser.add_argument("--position-direction", choices=("BUY", "SELL"), help="side of the open position (default BUY)")
    parser.add_argument("--position-entry-price", type=float, help="position average entry price")
    parser.add_argument("--position-opened-minutes-ago", type=float, default=30.0,
                        help="minutes since position opened (default 30; must be >= 0)")
    parser.add_argument("--position-sl", type=float, help="current stop loss of the position (default derived from entry and stop)")
    parser.add_argument("--position-tp", type=float, help="current take profit of the position (default derived from entry and RR)")
    parser.add_argument("--position-daily-realized", type=float, help="daily realized result in points-contract (default 0)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instrument", choices=("WIN", "WDO"), required=True)
    parser.add_argument("--broker-symbol", required=True)
    parser.add_argument("--bid", required=True, type=float)
    parser.add_argument("--ask", required=True, type=float)
    parser.add_argument("--window-minutes", type=int, default=MIN_WINDOW_MINUTES, help=WINDOW_MINUTES_HELP)
    parser.add_argument("--entry-strictness", type=int, help="0 to 100; omit to use the backend default")
    parser.add_argument("--entry-types",
                        help="comma-separated allowed entry types: MARKET, LIMIT, STOP (e.g. MARKET,LIMIT); default MARKET")
    add_position_feedback_arguments(parser)
    args = parser.parse_args()
    if args.bid <= 0 or args.ask < args.bid:
        parser.error("require 0 < bid <= ask")
    try:
        payload = make_snapshot(args.instrument, args.broker_symbol, args.bid, args.ask, args.window_minutes,
                                entry_strictness=args.entry_strictness,
                                allowed_entry_types=args.entry_types,
                                position_feedback=position_feedback_cli_overrides(args),
                                position_opened_minutes_ago=args.position_opened_minutes_ago)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
