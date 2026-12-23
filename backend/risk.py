"""Deterministic validation of model candidates against EA and broker limits."""

from __future__ import annotations

import math


ALLOWED_ENTRY_TYPES = ("MARKET", "LIMIT", "STOP")
PENDING_SWING_LOOKBACK_CANDLES = 12


class RiskValidationError(ValueError):
    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message


def _finite_positive(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _fail(code: str, message: str) -> None:
    raise RiskValidationError(code, message)


def _effective_stop_distance(stop_distance: float, tick_size: float) -> float:
    """Largest whole-tick distance <= the configured stop distance (min 1 tick).

    Mirrors the EA rule so the backend estimates match the levels the terminal
    will actually send; the configured risk is never exceeded.
    """
    ticks = math.floor(stop_distance / tick_size + 1e-9)
    if ticks < 1:
        ticks = 1
    return ticks * tick_size


def _floor_to_tick(value: float, tick_size: float, digits: int) -> float:
    return round(math.floor(value / tick_size + 1e-9) * tick_size, digits)


def _ceil_to_tick(value: float, tick_size: float, digits: int) -> float:
    return round(math.ceil(value / tick_size - 1e-9) * tick_size, digits)


def _swing_extremes(candles: list, bid: float, ask: float) -> tuple[float, float]:
    recent = candles[-min(PENDING_SWING_LOOKBACK_CANDLES, len(candles)):] if candles else []
    highs = [float(c["high"]) for c in recent
             if isinstance(c, dict) and _finite_positive(c.get("high"))]
    lows = [float(c["low"]) for c in recent
            if isinstance(c, dict) and _finite_positive(c.get("low"))]
    swing_high = max(highs) if highs else ask
    swing_low = min(lows) if lows else bid
    return swing_high, swing_low


def derive_pending_entry_price(
    entry_type: str,
    action: str,
    request: dict,
    technical_interpretation: dict | None = None,
) -> float:
    """Compute the pending-order trigger price deterministically on the tick grid.

    LIMIT anchors BUY at support and SELL at resistance (falling back to recent
    M5 swing low/high when the technical level is absent or on the wrong side).
    STOP anchors BUY above the recent swing high and SELL below the recent swing
    low. Every trigger respects `stops_level_points * point` plus one tick margin.
    """
    properties = request["symbol_properties"]
    tick_size = float(properties["tick_size"])
    point = float(properties["point"])
    digits = int(properties["digits"])
    stops_level_points = int(properties["stops_level_points"])
    minimum_distance = stops_level_points * point
    quote = request["current_quote"]
    bid = float(quote["bid"])
    ask = float(quote["ask"])
    swing_high, swing_low = _swing_extremes(request.get("candles") or [], bid, ask)

    technical = technical_interpretation if isinstance(technical_interpretation, dict) else {}
    if entry_type == "LIMIT":
        if action == "BUY":
            support = technical.get("support")
            anchor = float(support) if _finite_positive(support) and float(support) < ask else swing_low
            return _floor_to_tick(min(anchor, ask - minimum_distance - tick_size), tick_size, digits)
        resistance = technical.get("resistance")
        anchor = float(resistance) if _finite_positive(resistance) and float(resistance) > bid else swing_high
        return _ceil_to_tick(max(anchor, bid + minimum_distance + tick_size), tick_size, digits)

    if entry_type == "STOP":
        if action == "BUY":
            target = max(swing_high + tick_size, ask + minimum_distance + tick_size)
            return _ceil_to_tick(target, tick_size, digits)
        target = min(swing_low - tick_size, bid - minimum_distance - tick_size)
        return _floor_to_tick(target, tick_size, digits)

    _fail("invalid_direction", "Tipo de entrada não suportado para gatilho pendente.")


def _pending_trigger_allowed(entry_type: str, action: str, trigger: float, bid: float, ask: float,
                             minimum_distance: float) -> None:
    """Validate side and broker minimum distance of the trigger against the snapshot quote."""
    if entry_type == "LIMIT":
        if action == "BUY" and trigger >= ask:
            _fail("invalid_prices", "Buy Limit precisa ficar abaixo do preço de referência.")
        if action == "SELL" and trigger <= bid:
            _fail("invalid_prices", "Sell Limit precisa ficar acima do preço de referência.")
    else:
        if action == "BUY" and trigger <= ask:
            _fail("invalid_prices", "Buy Stop precisa ficar acima do preço de referência.")
        if action == "SELL" and trigger >= bid:
            _fail("invalid_prices", "Sell Stop precisa ficar abaixo do preço de referência.")

    reference_side = ask if action == "BUY" else bid
    distance = abs(trigger - reference_side)
    if distance + 1e-12 < minimum_distance:
        _fail("stop_level_violation", "Preço-gatilho viola a distância mínima do broker.")


def validate_operational_candidate(candidate: dict, request: dict,
                                   technical_interpretation: dict | None = None) -> dict:
    action = candidate.get("action")
    if action not in ("BUY", "SELL"):
        _fail("invalid_direction", "A direção proposta não é compatível com uma operação.")

    properties = request.get("symbol_properties", {})
    preferences = request.get("preferences", {})
    for name in ("point", "tick_size", "tick_value_loss", "tick_value_profit"):
        if not _finite_positive(properties.get(name)):
            _fail("symbol_properties_unavailable", "Propriedades de tick do símbolo indisponíveis.")
    point = float(properties["point"])
    tick_size = float(properties["tick_size"])
    tick_value_loss = float(properties["tick_value_loss"])
    tick_value_profit = float(properties["tick_value_profit"])
    stops_level_points = properties.get("stops_level_points")
    if isinstance(stops_level_points, bool) or not isinstance(stops_level_points, int) or stops_level_points < 0:
        _fail("symbol_properties_unavailable", "Distância mínima de stop do símbolo indisponível.")
    digits = properties.get("digits", 8)
    if isinstance(digits, bool) or not isinstance(digits, int) or not 0 <= digits <= 12:
        _fail("symbol_properties_unavailable", "Casas decimais do símbolo indisponíveis.")

    allowed_types = preferences.get("allowed_entry_types", ["MARKET"])
    if (not isinstance(allowed_types, list) or not allowed_types
            or any(item not in ALLOWED_ENTRY_TYPES for item in allowed_types)):
        _fail("risk_limit_unconfigured", "Tipos de ordem permitidos na configuração não são válidos.")
    entry_type = candidate.get("entry_type", "MARKET")
    if entry_type not in ALLOWED_ENTRY_TYPES or entry_type not in allowed_types:
        _fail("invalid_direction", "O tipo de entrada proposto não está habilitado nas preferências.")

    quote = request.get("current_quote", {})
    bid = quote.get("bid")
    ask = quote.get("ask")
    reference_price = ask if action == "BUY" else bid
    if not _finite_positive(reference_price):
        _fail("invalid_prices", "Cotação de referência do snapshot não contém preço positivo válido.")
    reference_price = float(reference_price)

    if entry_type == "MARKET":
        entry = reference_price
    else:
        entry = derive_pending_entry_price(entry_type, action, request, technical_interpretation)

    selected_rr = preferences.get("risk_reward")
    if selected_rr not in ("1:2", "1:3"):
        _fail("risk_limit_unconfigured", "Relação risco-retorno configurada não é válida.")
    target_multiple = 2.0 if selected_rr == "1:2" else 3.0

    stop_distance = preferences.get("stop_distance_points")
    if not _finite_positive(stop_distance):
        _fail("risk_limit_unconfigured", "Distância de stop configurada precisa ser positiva.")
    # The EA floors the configured distance to whole ticks (never exceeding the
    # configured risk); mirror that rule so the estimates match what executes.
    effective_distance = _effective_stop_distance(float(stop_distance), tick_size)

    if not _finite_positive(entry):
        _fail("invalid_prices", "Preço de entrada/gatilho derivado não é positivo válido.")

    if action == "BUY":
        stop = entry - effective_distance
        target = entry + effective_distance * target_multiple
    else:
        stop = entry + effective_distance
        target = entry - effective_distance * target_multiple
    if not _finite_positive(stop) or not _finite_positive(target):
        _fail("invalid_prices", "Stop ou alvo derivado não contém preço positivo válido.")

    for price in (reference_price, entry, stop, target):
        steps = price / tick_size
        if abs(steps - round(steps)) > 1e-6:
            _fail("off_tick", "Referência, entrada, stop ou alvo não respeita o tick size do símbolo.")

    minimum_distance = stops_level_points * point
    if entry_type != "MARKET":
        if not (_finite_positive(bid) and _finite_positive(ask)):
            _fail("invalid_prices", "Cotação bid/ask inválida para posicionar ordem pendente.")
        _pending_trigger_allowed(entry_type, action, entry, float(bid), float(ask), minimum_distance)

    reward_distance = abs(target - entry)
    if effective_distance + 1e-12 < minimum_distance or reward_distance + 1e-12 < minimum_distance:
        _fail("stop_level_violation", "Stop ou alvo viola a distância mínima do broker.")

    contracts = preferences.get("contracts")
    round_trip_cost = preferences.get("round_trip_cost_per_contract")
    if not _finite_positive(contracts):
        _fail("risk_limit_unconfigured", "Configure uma quantidade positiva.")
    if isinstance(round_trip_cost, bool) or not isinstance(round_trip_cost, (int, float)) or not math.isfinite(round_trip_cost) or round_trip_cost < 0:
        _fail("risk_limit_unconfigured", "Custo de ida e volta precisa ser um valor não negativo.")

    volume = float(contracts)
    cost = float(round_trip_cost) * volume
    gross_loss = effective_distance / tick_size * tick_value_loss * volume
    estimated_loss = gross_loss + cost
    gross_reward = reward_distance / tick_size * tick_value_profit * volume
    net_reward = gross_reward - cost
    if net_reward <= 0:
        _fail("net_return_non_positive", "Custos de ida e volta eliminam o retorno esperado.")

    return {
        "direction": action,
        "entry_type": entry_type,
        "entry_price": entry,
        "reference_price": reference_price,
        "risk_reward": selected_rr,
        "scenario": candidate["scenario"],
        "confidence": candidate["confidence"],
        "estimated_loss": estimated_loss,
        "net_expected_reward": net_reward,
    }
