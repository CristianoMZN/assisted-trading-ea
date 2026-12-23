"""Deterministic position metrics and response payload for position feedback.

Position feedback reviews an already open position on ``POST /v1/analyze``.
It never proposes new entries, prices, stops or targets: the model only chooses
``HOLD`` or ``CLOSE`` with a confidence and a short scenario. All numeric
metrics below are computed here from the snapshot so the model and the EA never
rely on model arithmetic.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math

from backend.risk import RiskValidationError


BAR_DURATION = timedelta(minutes=5)


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _finite_positive(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def reference_exit_price(payload: dict) -> float:
    """Live-quote reference used to close the reviewed position (informational)."""
    quote = payload["current_quote"]
    direction = payload["position_feedback"]["direction"]
    return float(quote["bid"] if direction == "BUY" else quote["ask"])


def validate_feedback_market(payload: dict) -> None:
    """Ensure the exit reference quote can be represented on the symbol tick.

    Raises RiskValidationError so the route returns a normal HTTP 200 no_signal
    instead of failing response validation later.
    """
    tick_size = float(payload["symbol_properties"]["tick_size"])
    price = reference_exit_price(payload)
    if not _finite_positive(price) or not _finite_positive(tick_size):
        raise RiskValidationError("invalid_prices", "Cotação de saída da posição não contém preço positivo válido.")
    steps = price / tick_size
    if abs(steps - round(steps)) > 1e-6:
        raise RiskValidationError("off_tick", "Cotação de saída da posição não respeita o tick size do símbolo.")


def build_position_metrics(payload: dict) -> dict:
    """Compute position context deterministically from candles, quote and request.

    ``mfe_points`` and ``mae_points`` are non-negative magnitudes in market
    points (1 point = 1.0 price unit): the best unrealized gain and the worst
    unrealized drawdown observed since ``opened_at`` using closed candles (plus
    ``forming_candle`` when present and overlapping the position life) whose M5
    bar overlaps the position life, also bounded by the current exit reference
    quote. ``giveback_from_mfe_points`` is how far price has retreated from the
    maximum favorable excursion (``mfe_points - unrealized_points``, >= 0).
    """
    feedback = payload["position_feedback"]
    direction = feedback["direction"]
    entry = float(feedback["entry_price"])
    digits = int(payload["symbol_properties"]["digits"])
    is_buy = direction == "BUY"
    sign = 1.0 if is_buy else -1.0

    exit_price = reference_exit_price(payload)
    unrealized_points = round((exit_price - entry) * sign, digits)

    opened_at = _timestamp(feedback["opened_at"])
    sent_at = _timestamp(payload["sent_at"])
    overlapping = [
        candle for candle in payload["candles"]
        if _timestamp(candle["timestamp"]) + BAR_DURATION > opened_at
    ]
    forming = payload.get("forming_candle")
    include_forming = (
        isinstance(forming, dict)
        and _timestamp(forming["timestamp"]) <= sent_at
        and _timestamp(forming["timestamp"]) + BAR_DURATION > opened_at
        and _finite_positive(forming.get("high"))
        and _finite_positive(forming.get("low"))
    )
    if overlapping or include_forming:
        highs = [float(candle["high"]) for candle in overlapping] + [exit_price]
        lows = [float(candle["low"]) for candle in overlapping] + [exit_price]
        if include_forming:
            highs.append(float(forming["high"]))
            lows.append(float(forming["low"]))
        if is_buy:
            mfe_points = round(max(highs) - entry, digits)
            mae_points = round(entry - min(lows), digits)
        else:
            mfe_points = round(entry - min(lows), digits)
            mae_points = round(max(highs) - entry, digits)
    else:
        mfe_points = max(0.0, unrealized_points)
        mae_points = max(0.0, -unrealized_points)

    mfe_points = max(0.0, round(mfe_points, digits))
    mae_points = max(0.0, round(mae_points, digits))
    giveback = max(0.0, round(mfe_points - unrealized_points, digits))

    stop_loss = feedback["stop_loss"]
    take_profit = feedback["take_profit"]
    stop_buffer = None
    if stop_loss is not None:
        stop_buffer = round((exit_price - float(stop_loss)) if is_buy else (float(stop_loss) - exit_price), digits)
    tp_remaining = None
    if take_profit is not None:
        tp_remaining = round((float(take_profit) - exit_price) if is_buy else (exit_price - float(take_profit)), digits)
    remaining_rr = None
    if stop_buffer is not None and tp_remaining is not None and stop_buffer > 0:
        remaining_rr = round(tp_remaining / stop_buffer, 4)

    minutes_open = max(0.0, round((sent_at - opened_at).total_seconds() / 60.0, 2))

    return {
        "position_id": feedback["position_id"],
        "direction": direction,
        "volume": float(feedback["volume"]),
        "entry_price": entry,
        "reference_exit_price": exit_price,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "unrealized_points": unrealized_points,
        "unrealized_profit": float(feedback["unrealized_profit"]),
        "mfe_points": mfe_points,
        "mae_points": mae_points,
        "giveback_from_mfe_points": giveback,
        "stop_buffer_points": stop_buffer,
        "take_profit_remaining_points": tp_remaining,
        "remaining_reward_risk_ratio": remaining_rr,
        "minutes_open": minutes_open,
        "candles_since_open": len(overlapping),
        "daily_realized_points": float(feedback["daily_realized_points"]),
    }


def build_position_feedback_decision(candidate: dict, payload: dict) -> dict:
    """Assemble the response ``position_feedback`` object from a validated model candidate."""
    feedback = payload["position_feedback"]
    return {
        "action": candidate["action"],
        "position_id": feedback["position_id"],
        "direction": feedback["direction"],
        "reference_price": reference_exit_price(payload),
        "confidence": candidate["confidence"],
        "scenario": candidate["scenario"],
    }
