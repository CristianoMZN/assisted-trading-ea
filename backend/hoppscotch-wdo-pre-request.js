// Synthetic WDO transport test. Paste into Hoppscotch > Pre-request Script.
// The raw JSON request body must contain only: <<freshMarketSnapshot>>
// Edit these inputs before pressing Send. A new snapshot is generated on every Send.
const input = {
  windowMinutes: 24 * 60, // 24 horas; use 7 * 24 * 60 para 7 dias
  brokerSymbol: "WDOZ26",
  bid: 5422.0,
  ask: 5422.5,
  tickSize: 0.5,
  point: 0.01,
  tickValueLoss: 0.5,
  tickValueProfit: 0.5,
  stopsLevelPoints: 0,
  digits: 1,
  riskReward: "1:2",
  entryStrictness: null, // null usa o padrão do backend; informe um inteiro de 0 a 100
  stopDistancePoints: 10.0, // pontos de mercado: 1 ponto = 1.0 unidade de preço
  roundTripCostPerContract: 1.5,
  contracts: 1.0,
};

if (!Number.isInteger(input.windowMinutes) || input.windowMinutes < 24 * 60 ||
    input.windowMinutes > 7 * 24 * 60 || input.windowMinutes % 5 !== 0) {
  throw new Error("A janela M5 deve ficar entre 24 horas e 7 dias, em passos de 5 minutos");
}

if (input.entryStrictness !== null &&
    (!Number.isInteger(input.entryStrictness) || input.entryStrictness < 0 || input.entryStrictness > 100)) {
  throw new Error("O rigor de entrada deve ser um inteiro de 0 a 100");
}

if (!(typeof input.brokerSymbol === "string" && input.brokerSymbol.length > 0 &&
      [input.bid, input.ask, input.tickSize, input.point, input.tickValueLoss,
       input.tickValueProfit, input.stopDistancePoints,
       input.roundTripCostPerContract, input.contracts].every(Number.isFinite) &&
      input.bid > 0 && input.ask >= input.bid && input.tickSize > 0 && input.point > 0 &&
      input.tickValueLoss > 0 && input.tickValueProfit > 0 && input.stopDistancePoints > 0 &&
       input.roundTripCostPerContract >= 0 && input.contracts > 0 &&
      Number.isInteger(input.stopsLevelPoints) && input.stopsLevelPoints >= 0 &&
      Number.isInteger(input.digits) && input.digits >= 0 && input.digits <= 12 &&
      (input.riskReward === "1:2" || input.riskReward === "1:3"))) {
  throw new Error("Parâmetros de símbolo, cotação ou risco inválidos no script de teste");
}

const now = new Date();
const iso = (milliseconds) => new Date(milliseconds).toISOString();
const minute = 60_000;
const tick = input.tickSize;
const base = Math.round(input.ask / tick) * tick;
const candleCount = input.windowMinutes / 5;
const requestId = typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
  ? crypto.randomUUID()
  : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (digit) => {
      const value = Math.floor(Math.random() * 16);
      return (digit === "x" ? value : (value & 3) | 8).toString(16);
    });

const candles = Array.from({ length: candleCount }, (_, index) => {
  const close = base + (index - candleCount + 1) * tick;
  return {
    timestamp: iso(now.getTime() - (candleCount - index) * 5 * minute),
    open: close - tick,
    high: close + tick,
    low: close - 2 * tick,
    close,
    tick_volume: 100,
    real_volume: null,
    buy_volume: null,
    sell_volume: null,
  };
});

const snapshot = {
  schema_version: "1.5",
  message_type: "market_snapshot",
  request_id: requestId,
  sent_at: now.toISOString(),
  instrument: { logical_symbol: "WDO", broker_symbol: input.brokerSymbol },
  symbol_properties: {
    point: input.point,
    tick_size: tick,
    tick_value_loss: input.tickValueLoss,
    tick_value_profit: input.tickValueProfit,
    stops_level_points: input.stopsLevelPoints,
    digits: input.digits,
  },
  timeframe: "M5",
  window: {
    from: iso(now.getTime() - input.windowMinutes * minute),
    to: now.toISOString(),
  },
  server_utc_offset_seconds: -10800,
  history_first_available_at: iso(now.getTime() - (input.windowMinutes + 5) * minute),
  current_quote: {
    timestamp: now.toISOString(),
    bid: input.bid,
    ask: input.ask,
    last: input.ask,
    volume: 1,
    volume_real: null,
    flags: 6,
  },
  tick_flow: {
    from: iso(now.getTime() - minute),
    to: now.toISOString(),
    classification_available: false,
    buy_volume: null,
    sell_volume: null,
  },
  candles,
  terminal_indicators: {
    source: "synthetic",
    timeframe: "M5",
    definitions: {
      ema_9: "iMA(MODE_EMA, PRICE_CLOSE, 9)",
      ema_20: "iMA(MODE_EMA, PRICE_CLOSE, 20)",
      ema_50: "iMA(MODE_EMA, PRICE_CLOSE, 50)",
      rsi_14: "iRSI(PRICE_CLOSE, 14)",
      atr_14: "iATR(14)",
      daily_vwap: "Daily_VWAP: typical price weighted by tick_volume (minimum 1), reset by broker server day",
    },
    values: candles.slice(-288).map(({ timestamp }) => ({
      timestamp,
      ema_9: null,
      ema_20: null,
      ema_50: null,
      rsi_14: null,
      atr_14: null,
      daily_vwap: null,
    })),
  },
  unavailable_fields: [
    "real_volume", "buy_volume", "sell_volume",
    "terminal_indicators.ema_9", "terminal_indicators.ema_20",
    "terminal_indicators.ema_50", "terminal_indicators.rsi_14",
    "terminal_indicators.atr_14", "terminal_indicators.daily_vwap",
  ],
  preferences: {
    ...(input.entryStrictness === null ? {} : { entry_strictness: input.entryStrictness }),
    risk_reward: input.riskReward,
    stop_distance_points: input.stopDistancePoints,
    round_trip_cost_per_contract: input.roundTripCostPerContract,
    contracts: input.contracts,
  },
};

pw.env.set("freshMarketSnapshot", JSON.stringify(snapshot));
