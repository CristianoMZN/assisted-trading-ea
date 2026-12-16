"""Deterministic validation of model candidates against EA and broker limits."""

from __future__ import annotations

import math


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


def validate_operational_candidate(candidate: dict, request: dict) -> dict:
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

    quote = request.get("current_quote", {})
    entry = quote.get("ask") if action == "BUY" else quote.get("bid")
    if not _finite_positive(entry):
        _fail("invalid_prices", "Cotação de referência do snapshot não contém preço positivo válido.")
    entry = float(entry)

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

    if action == "BUY":
        stop = entry - effective_distance
        target = entry + effective_distance * target_multiple
    else:
        stop = entry + effective_distance
        target = entry - effective_distance * target_multiple
    if not _finite_positive(stop) or not _finite_positive(target):
        _fail("invalid_prices", "Stop ou alvo derivado não contém preço positivo válido.")

    for price in (entry, stop, target):
        steps = price / tick_size
        if abs(steps - round(steps)) > 1e-6:
            _fail("off_tick", "Entrada, stop ou alvo não respeita o tick size do símbolo.")

    minimum_distance = stops_level_points * point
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
        "entry_type": "MARKET",
        "reference_price": entry,
        "risk_reward": selected_rr,
        "scenario": candidate["scenario"],
        "confidence": candidate["confidence"],
        "estimated_loss": estimated_loss,
        "net_expected_reward": net_reward,
    }
