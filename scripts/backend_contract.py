"""Small, dependency-free validation helpers for backend contract v1 fixtures."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from uuid import UUID


VERSION = "1.5"
MIN_WINDOW_MINUTES = 24 * 60
MAX_WINDOW_MINUTES = 7 * 24 * 60
TERMINAL_INDICATOR_DEFINITIONS = {
    "ema_9": "iMA(MODE_EMA, PRICE_CLOSE, 9)",
    "ema_20": "iMA(MODE_EMA, PRICE_CLOSE, 20)",
    "ema_50": "iMA(MODE_EMA, PRICE_CLOSE, 50)",
    "rsi_14": "iRSI(PRICE_CLOSE, 14)",
    "atr_14": "iATR(14)",
    "daily_vwap": "Daily_VWAP: typical price weighted by tick_volume (minimum 1), reset by broker server day",
}


class ContractError(ValueError):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def _timestamp(value: object, field: str) -> datetime:
    _require(isinstance(value, str), f"{field} must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractError(f"{field} must be a valid ISO-8601 timestamp") from exc
    _require(parsed.tzinfo is not None, f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _object(value: object, field: str) -> dict:
    _require(isinstance(value, dict), f"{field} must be an object")
    return value


def _required(obj: dict, fields: tuple[str, ...], context: str) -> None:
    missing = [field for field in fields if field not in obj]
    _require(not missing, f"{context} missing required fields: {', '.join(missing)}")


def _instrument(value: object, context: str) -> dict:
    instrument = _object(value, f"{context}.instrument")
    _required(instrument, ("logical_symbol", "broker_symbol"), f"{context}.instrument")
    _require(instrument["logical_symbol"] in ("WIN", "WDO"), f"{context}.instrument.logical_symbol is unsupported")
    _require(isinstance(instrument["broker_symbol"], str) and instrument["broker_symbol"], f"{context}.instrument.broker_symbol is required")
    return instrument


def _preferences(value: object) -> dict:
    preferences = _object(value, "preferences")
    _required(preferences, ("risk_reward", "stop_distance_points", "round_trip_cost_per_contract", "contracts"), "preferences")
    _require(preferences["risk_reward"] in ("1:2", "1:3"), "preferences.risk_reward must be 1:2 or 1:3")
    for name in ("stop_distance_points", "round_trip_cost_per_contract", "contracts"):
        number = preferences[name]
        _require(isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number), f"preferences.{name} must be a finite number")
        _require(number >= 0, f"preferences.{name} must be non-negative")
    _require(preferences["stop_distance_points"] > 0, "preferences.stop_distance_points must be positive")
    _require(preferences["contracts"] > 0, "preferences.contracts must be positive")
    if "entry_strictness" in preferences:
        strictness = preferences["entry_strictness"]
        _require(type(strictness) is int and 0 <= strictness <= 100,
                 "preferences.entry_strictness must be an integer from 0 through 100")
    if "allowed_entry_types" in preferences:
        allowed = preferences["allowed_entry_types"]
        _require(isinstance(allowed, list) and 1 <= len(allowed) <= 3,
                 "preferences.allowed_entry_types must be a non-empty array of MARKET, LIMIT, STOP")
        _require(all(isinstance(item, str) and item in ("MARKET", "LIMIT", "STOP") for item in allowed),
                 "preferences.allowed_entry_types items must be MARKET, LIMIT or STOP")
        _require(len(set(allowed)) == len(allowed),
                 "preferences.allowed_entry_types must not contain duplicate items")
    return preferences


def _symbol_properties(value: object) -> dict:
    properties = _object(value, "symbol_properties")
    _required(properties, ("point", "tick_size", "tick_value_loss", "tick_value_profit", "stops_level_points", "digits"), "symbol_properties")
    for name in ("point", "tick_size", "tick_value_loss", "tick_value_profit"):
        number = properties[name]
        _require(isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number) and number > 0, f"symbol_properties.{name} must be a finite positive number")
    _require(isinstance(properties["stops_level_points"], int) and not isinstance(properties["stops_level_points"], bool) and properties["stops_level_points"] >= 0, "symbol_properties.stops_level_points must be a non-negative integer")
    _require(isinstance(properties["digits"], int) and not isinstance(properties["digits"], bool) and 0 <= properties["digits"] <= 12, "symbol_properties.digits must be an integer from 0 through 12")
    return properties


def validate_request(payload: object) -> None:
    request = _object(payload, "request")
    _required(request, ("schema_version", "message_type", "request_id", "sent_at", "instrument", "symbol_properties", "timeframe", "window", "server_utc_offset_seconds", "history_first_available_at", "tick_flow", "candles", "terminal_indicators", "unavailable_fields", "preferences"), "request")
    _require(request["schema_version"] == VERSION, "unsupported schema_version")
    _require(request["message_type"] == "market_snapshot", "message_type must be market_snapshot")
    try:
        UUID(request["request_id"])
    except (ValueError, TypeError, AttributeError) as exc:
        raise ContractError("request_id must be a UUID") from exc
    sent_at = _timestamp(request["sent_at"], "sent_at")
    _instrument(request["instrument"], "request")
    _symbol_properties(request["symbol_properties"])
    _preferences(request["preferences"])
    _require(request["timeframe"] == "M5", "timeframe must be M5")

    window = _object(request["window"], "window")
    _required(window, ("from", "to"), "window")
    start = _timestamp(window["from"], "window.from")
    end = _timestamp(window["to"], "window.to")
    _require(timedelta(minutes=MIN_WINDOW_MINUTES) <= end - start <= timedelta(minutes=MAX_WINDOW_MINUTES),
             "window must cover between 24 hours and 7 days")
    _require(timedelta(0) <= sent_at - end <= timedelta(minutes=5),
             "window.to must be no later than sent_at and at most 5 minutes earlier")
    _require(isinstance(request["server_utc_offset_seconds"], int), "server_utc_offset_seconds must be an integer")
    history_first = _timestamp(request["history_first_available_at"], "history_first_available_at")
    _require(history_first <= start, "available history must reach the beginning of the requested window")

    if "current_quote" in request:
        quote = _object(request["current_quote"], "current_quote")
        _required(quote, ("timestamp", "bid", "ask", "last", "volume", "volume_real", "flags"), "current_quote")
        quote_time = _timestamp(quote["timestamp"], "current_quote.timestamp")
        _require(timedelta(0) <= sent_at - quote_time <= timedelta(minutes=5), "current_quote timestamp must be current and within the polling window")
        _require(all(isinstance(quote[name], (int, float)) and math.isfinite(quote[name]) for name in ("bid", "ask", "last")), "current quote prices must be finite numbers")
        _require(quote["bid"] >= 0 and quote["ask"] >= quote["bid"] and quote["last"] >= 0, "current quote prices are inconsistent")
        _require(isinstance(quote["volume"], int) and quote["volume"] >= 0, "current quote volume must be non-negative integer")
        _require(quote["volume_real"] is None or (isinstance(quote["volume_real"], (int, float)) and quote["volume_real"] >= 0), "current quote volume_real must be non-negative or null")
        _require(isinstance(quote["flags"], int), "current quote flags must be an integer")

    flow = _object(request["tick_flow"], "tick_flow")
    _required(flow, ("from", "to", "classification_available", "buy_volume", "sell_volume"), "tick_flow")
    flow_start = _timestamp(flow["from"], "tick_flow.from")
    flow_end = _timestamp(flow["to"], "tick_flow.to")
    _require(flow_end == sent_at and timedelta(seconds=60) <= flow_end - flow_start <= timedelta(minutes=5), "tick_flow must cover the preceding 1–5 minutes")
    _require(isinstance(flow["classification_available"], bool), "tick_flow.classification_available must be boolean")
    if flow["classification_available"]:
        _require(all(isinstance(flow[name], (int, float)) and flow[name] >= 0 for name in ("buy_volume", "sell_volume")), "classified tick volumes must be non-negative numbers")
    else:
        _require(flow["buy_volume"] is None and flow["sell_volume"] is None, "unclassified tick volumes must be null")

    candles = request["candles"]
    _require(isinstance(candles, list) and candles, "candles must be a non-empty array")
    previous = None
    for index, raw in enumerate(candles):
        candle = _object(raw, f"candles[{index}]")
        fields = ("timestamp", "open", "high", "low", "close", "tick_volume", "real_volume", "buy_volume", "sell_volume")
        _required(candle, fields, f"candles[{index}]")
        stamp = _timestamp(candle["timestamp"], f"candles[{index}].timestamp")
        _require(start <= stamp <= end, f"candles[{index}] timestamp is outside window")
        _require(previous is None or stamp > previous, "candles must be strictly ordered by timestamp")
        previous = stamp
        prices = [candle[name] for name in ("open", "high", "low", "close")]
        _require(all(isinstance(price, (int, float)) and math.isfinite(price) for price in prices), f"candles[{index}] prices must be finite numbers")
        opening, high, low, close = prices
        _require(low <= min(opening, close) <= max(opening, close) <= high, f"candles[{index}] OHLC values are inconsistent")
        for name in ("tick_volume", "real_volume", "buy_volume", "sell_volume"):
            value = candle[name]
            _require(value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 0), f"candles[{index}].{name} must be a non-negative integer or null")
    unavailable = request["unavailable_fields"]
    _require(isinstance(unavailable, list) and all(isinstance(item, str) for item in unavailable), "unavailable_fields must be an array of strings")
    if "position_feedback" in request:
        _position_feedback(request["position_feedback"], sent_at)

    terminal = _object(request["terminal_indicators"], "terminal_indicators")
    _required(terminal, ("source", "timeframe", "definitions", "values"), "terminal_indicators")
    _require(terminal["source"] in ("MetaTrader5", "synthetic"),
             "terminal_indicators.source must be MetaTrader5 or synthetic")
    _require(terminal["timeframe"] == "M5", "terminal_indicators.timeframe must be M5")
    definitions = _object(terminal["definitions"], "terminal_indicators.definitions")
    _required(definitions, ("ema_9", "ema_20", "ema_50", "rsi_14", "atr_14", "daily_vwap"), "terminal_indicators.definitions")
    _require(definitions == TERMINAL_INDICATOR_DEFINITIONS,
             "terminal_indicators.definitions must match supported MetaTrader indicator parameters")
    values = terminal["values"]
    _require(isinstance(values, list) and 1 <= len(values) <= 288,
             "terminal_indicators.values must contain 1 to 288 closed M5 rows")
    candle_by_stamp = {_timestamp(candle["timestamp"], f"candles[{i}].timestamp"): i
                       for i, candle in enumerate(candles)}
    previous_indicator_stamp = None
    for index, raw in enumerate(values):
        row = _object(raw, f"terminal_indicators.values[{index}]")
        fields = ("timestamp", "ema_9", "ema_20", "ema_50", "rsi_14", "atr_14", "daily_vwap")
        _required(row, fields, f"terminal_indicators.values[{index}]")
        stamp = _timestamp(row["timestamp"], f"terminal_indicators.values[{index}].timestamp")
        _require(stamp in candle_by_stamp, f"terminal_indicators.values[{index}] must align with a candle timestamp")
        _require(stamp + timedelta(minutes=5) <= sent_at,
                 f"terminal_indicators.values[{index}] must describe a closed M5 candle")
        _require(previous_indicator_stamp is None or stamp > previous_indicator_stamp,
                 "terminal indicator timestamps must be strictly ordered")
        previous_indicator_stamp = stamp
        for name in fields[1:]:
            value = row[name]
            _require(value is None or (
                isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            ), f"terminal_indicators.values[{index}].{name} must be finite or null")
            if value is not None and name == "rsi_14":
                _require(0 <= value <= 100, f"terminal_indicators.values[{index}].rsi_14 must be between 0 and 100")
            if value is not None and name in ("ema_9", "ema_20", "ema_50", "atr_14", "daily_vwap"):
                _require(value >= 0, f"terminal_indicators.values[{index}].{name} must be non-negative")
    _require(previous_indicator_stamp == _timestamp(candles[-1]["timestamp"], "candles[-1].timestamp"),
             "terminal indicator series must end at the latest closed candle")
    if "forming_candle" in request:
        _forming_candle(request["forming_candle"], start, sent_at,
                        _timestamp(candles[-1]["timestamp"], "candles[-1].timestamp"))


def _validate_indicator_values(container: dict, context: str) -> None:
    for name in ("ema_9", "ema_20", "ema_50", "rsi_14", "atr_14", "daily_vwap"):
        value = container[name]
        _require(value is None or (
            isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        ), f"{context}.{name} must be finite or null")
        if value is not None and name == "rsi_14":
            _require(0 <= value <= 100, f"{context}.{name} must be between 0 and 100")
        if value is not None and name != "rsi_14":
            _require(value >= 0, f"{context}.{name} must be non-negative")


def _forming_candle(value: object, start: datetime, sent_at: datetime,
                    last_candle_stamp: datetime) -> None:
    forming = _object(value, "forming_candle")
    _required(forming, (
        "timestamp", "open", "high", "low", "close", "tick_volume", "real_volume",
        "buy_volume", "sell_volume", "indicators",
    ), "forming_candle")
    stamp = _timestamp(forming["timestamp"], "forming_candle.timestamp")
    _require(start <= stamp <= sent_at, "forming_candle.timestamp is outside window or after sent_at")
    _require(stamp > last_candle_stamp, "forming_candle.timestamp must be after latest closed candle")
    _require(stamp + timedelta(minutes=5) > sent_at, "forming_candle must describe an open candle still forming at sent_at")
    prices = [forming[name] for name in ("open", "high", "low", "close")]
    _require(all(isinstance(price, (int, float)) and not isinstance(price, bool) and math.isfinite(price)
                 for price in prices), "forming_candle prices must be finite numbers")
    opening, high, low, close = prices
    _require(low <= min(opening, close) <= max(opening, close) <= high, "forming_candle OHLC values are inconsistent")
    for name in ("tick_volume", "real_volume", "buy_volume", "sell_volume"):
        item = forming[name]
        _require(item is None or (isinstance(item, int) and not isinstance(item, bool) and item >= 0),
                 f"forming_candle.{name} must be a non-negative integer or null")
    indicators = _object(forming["indicators"], "forming_candle.indicators")
    _required(indicators, ("ema_9", "ema_20", "ema_50", "rsi_14", "atr_14", "daily_vwap"),
              "forming_candle.indicators")
    _validate_indicator_values(indicators, "forming_candle.indicators")


def _position_feedback(value: object, sent_at: datetime) -> dict:
    feedback = _object(value, "position_feedback")
    fields = (
        "position_id", "direction", "volume", "entry_price", "stop_loss",
        "take_profit", "opened_at", "unrealized_profit", "daily_realized_points",
    )
    _required(feedback, fields, "position_feedback")
    position_id = feedback["position_id"]
    _require(
        isinstance(position_id, str) and 1 <= len(position_id) <= 20
        and position_id.isascii() and position_id.isdigit() and int(position_id) > 0,
        "position_feedback.position_id must be a positive decimal integer string",
    )
    _require(feedback["direction"] in ("BUY", "SELL"), "position_feedback.direction must be BUY or SELL")
    for name in ("volume", "entry_price"):
        number = feedback[name]
        _require(isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number) and number > 0,
                 f"position_feedback.{name} must be a finite positive number")
    for name in ("stop_loss", "take_profit"):
        level = feedback[name]
        _require(level is None or (
            isinstance(level, (int, float)) and not isinstance(level, bool) and math.isfinite(level) and level > 0
        ), f"position_feedback.{name} must be a finite positive number or null")
    opened_at = _timestamp(feedback["opened_at"], "position_feedback.opened_at")
    _require(opened_at <= sent_at, "position_feedback.opened_at must be no later than sent_at")
    for name in ("unrealized_profit", "daily_realized_points"):
        number = feedback[name]
        _require(isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number),
                 f"position_feedback.{name} must be a finite number")
    return feedback


def validate_response(
    payload: object,
    *,
    now: datetime,
    expected_request_id: str,
    expected_instrument: dict,
    tick_size: float,
    expected_position_feedback: dict | None = None,
    expected_entry_types: list | None = None,
) -> None:
    response = _object(payload, "response")
    _required(response, ("schema_version", "message_type", "request_id", "created_at", "expires_at", "instrument", "status", "decision", "reason_code", "reason", "sources"), "response")
    _require(response["schema_version"] == VERSION, "unsupported schema_version")
    _require(response["message_type"] == "analysis_response", "message_type must be analysis_response")
    _require(response["request_id"] == expected_request_id, "response request_id does not match request")
    created = _timestamp(response["created_at"], "created_at")
    expires = _timestamp(response["expires_at"], "expires_at")
    current = now.astimezone(timezone.utc)
    _require(created <= current < expires, "response is not current")
    _require(expires > created, "expires_at must follow created_at")
    actual_instrument = _instrument(response["instrument"], "response")
    _require(actual_instrument == expected_instrument, "response instrument does not match request")

    sources = response["sources"]
    _require(isinstance(sources, list), "sources must be an array")
    for index, raw in enumerate(sources):
        source = _object(raw, f"sources[{index}]")
        _required(source, ("type", "status", "source", "observed_at", "valid_until", "summary"), f"sources[{index}]")
        _timestamp(source["observed_at"], f"sources[{index}].observed_at")
        _timestamp(source["valid_until"], f"sources[{index}].valid_until")

    if response["status"] == "no_signal":
        _require(response.get("position_feedback") is None, "no_signal response must not include position_feedback")
        _require(response["decision"] is None, "no_signal response must have decision=null")
        _require(isinstance(response["reason_code"], str) and response["reason_code"].strip() and response["reason_code"].replace("_", "").isalnum() and response["reason_code"] == response["reason_code"].lower(), "no_signal reason_code must be stable snake_case text")
        _require(isinstance(response["reason"], str) and response["reason"].strip(), "no_signal reason must be non-empty text")
        return

    if expected_position_feedback is not None:
        _require(response["status"] == "position_feedback",
                 "position feedback response status must be position_feedback or no_signal")
        _require(response["decision"] is None, "position_feedback response must have decision=null")
        _require(response["reason_code"] is None and response["reason"] is None,
                 "position_feedback response must not include a no_signal reason")
        review = _object(response.get("position_feedback"), "position_feedback")
        _required(review, ("action", "position_id", "direction", "reference_price", "confidence", "scenario"),
                  "position_feedback")
        _require(review["action"] in ("HOLD", "CLOSE"), "position_feedback.action must be HOLD or CLOSE")
        _require(review["position_id"] == expected_position_feedback["position_id"],
                 "position_feedback.position_id does not match request")
        _require(review["direction"] in ("BUY", "SELL") and review["direction"] == expected_position_feedback["direction"],
                 "position_feedback.direction does not match position")
        _require(review["confidence"] in ("low", "medium", "high"), "position_feedback.confidence is unsupported")
        scenario = review["scenario"]
        _require(isinstance(scenario, str) and scenario.strip() and len(scenario) <= 240,
                 "position_feedback.scenario must be non-empty text up to 240 characters")
        reference = review["reference_price"]
        _require(isinstance(reference, (int, float)) and not isinstance(reference, bool)
                 and math.isfinite(reference) and reference > 0,
                 "position_feedback.reference_price must be a finite positive number")
        _require(isinstance(tick_size, (int, float)) and tick_size > 0, "tick_size must be positive")
        reference_steps = reference / tick_size
        _require(abs(reference_steps - round(reference_steps)) <= 1e-6,
                 "position_feedback.reference_price must respect the tick size")
        return

    _require(response.get("position_feedback") is None, "non-feedback response must not include position_feedback")
    _require(response["status"] == "actionable", "status must be actionable or no_signal")
    _require(response["reason_code"] is None and response["reason"] is None, "actionable response must not include a no_signal reason")
    decision = _object(response["decision"], "decision")
    _required(decision, ("direction", "entry_type", "entry_price", "reference_price", "risk_reward", "scenario", "confidence", "estimated_loss", "net_expected_reward"), "decision")
    _require(decision["direction"] in ("BUY", "SELL"), "direction must be BUY or SELL")
    _require(decision["entry_type"] in ("MARKET", "LIMIT", "STOP"), "entry_type must be MARKET, LIMIT or STOP")
    if expected_entry_types is not None:
        _require(decision["entry_type"] in expected_entry_types,
                 "decision.entry_type must belong to the request allowed_entry_types")
    _require(decision["risk_reward"] in ("1:2", "1:3"), "risk_reward must be 1:2 or 1:3")
    _require(decision["confidence"] in ("low", "medium", "high"), "confidence is unsupported")
    entry = decision["reference_price"]
    _require(isinstance(entry, (int, float)) and math.isfinite(entry) and entry > 0, "decision.reference_price must be a finite positive number")
    _require(isinstance(tick_size, (int, float)) and tick_size > 0, "tick_size must be positive")
    entry_steps = entry / tick_size
    _require(abs(entry_steps - round(entry_steps)) <= 1e-6, "reference_price must respect the tick size")
    entry_price = decision["entry_price"]
    _require(isinstance(entry_price, (int, float)) and not isinstance(entry_price, bool)
             and math.isfinite(entry_price) and entry_price > 0,
             "decision.entry_price must be a finite positive number")
    price_steps = entry_price / tick_size
    _require(abs(price_steps - round(price_steps)) <= 1e-6, "entry_price must respect the tick size")
    scenario = decision["scenario"]
    _require(isinstance(scenario, str) and scenario.strip() and len(scenario) <= 240, "scenario must be non-empty text up to 240 characters")
    for name in ("estimated_loss", "net_expected_reward"):
        value = decision[name]
        _require(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value), f"decision.{name} must be a finite number")
    _require(decision["net_expected_reward"] > 0, "net_expected_reward must be positive")
