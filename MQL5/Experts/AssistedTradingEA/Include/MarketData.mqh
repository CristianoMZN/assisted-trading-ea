#ifndef ASSISTED_TRADING_MARKET_DATA_MQH
#define ASSISTED_TRADING_MARKET_DATA_MQH

int g_market_ema_9_handle = INVALID_HANDLE;
int g_market_ema_20_handle = INVALID_HANDLE;
int g_market_ema_50_handle = INVALID_HANDLE;
int g_market_rsi_14_handle = INVALID_HANDLE;
int g_market_atr_14_handle = INVALID_HANDLE;
int g_market_daily_vwap_handle = INVALID_HANDLE;
string g_market_indicator_symbol = "";

string JsonEscape(const string value)
  {
   string escaped = "";
   for(int i = 0; i < StringLen(value); i++)
     {
      string ch = StringSubstr(value, i, 1);
      if(ch == "\\") escaped += "\\\\";
      else if(ch == "\"") escaped += "\\\"";
      else if(ch == "\n") escaped += "\\n";
      else if(ch == "\r") escaped += "\\r";
      else if(ch == "\t") escaped += "\\t";
      else escaped += ch;
     }
   return escaped;
  }

string UtcIso8601(const datetime value)
  {
   MqlDateTime parts;
   TimeToStruct(value, parts);
   return StringFormat("%04d-%02d-%02dT%02d:%02d:%02dZ", parts.year, parts.mon, parts.day,
                       parts.hour, parts.min, parts.sec);
  }

string NewRequestId()
  {
   MathSrand((int)(GetTickCount() + TimeLocal()));
   uint a = (uint)TimeGMT();
   uint b = (uint)GetTickCount();
   uint c = (uint)MathRand();
   uint d = (uint)MathRand();
   uint e = (uint)MathRand();
   return StringFormat("%08X-%04X-4%03X-%04X-%08X%04X", a, (ushort)(b & 0xFFFF),
                        (ushort)(c & 0x0FFF), (ushort)(d & 0x3FFF), e, (ushort)MathRand());
  }

void ReleaseMarketIndicatorHandles()
  {
   if(g_market_ema_9_handle != INVALID_HANDLE) IndicatorRelease(g_market_ema_9_handle);
   if(g_market_ema_20_handle != INVALID_HANDLE) IndicatorRelease(g_market_ema_20_handle);
   if(g_market_ema_50_handle != INVALID_HANDLE) IndicatorRelease(g_market_ema_50_handle);
   if(g_market_rsi_14_handle != INVALID_HANDLE) IndicatorRelease(g_market_rsi_14_handle);
   if(g_market_atr_14_handle != INVALID_HANDLE) IndicatorRelease(g_market_atr_14_handle);
   if(g_market_daily_vwap_handle != INVALID_HANDLE) IndicatorRelease(g_market_daily_vwap_handle);
   g_market_ema_9_handle = INVALID_HANDLE;
   g_market_ema_20_handle = INVALID_HANDLE;
   g_market_ema_50_handle = INVALID_HANDLE;
   g_market_rsi_14_handle = INVALID_HANDLE;
   g_market_atr_14_handle = INVALID_HANDLE;
   g_market_daily_vwap_handle = INVALID_HANDLE;
   g_market_indicator_symbol = "";
  }

void EnsureMarketIndicatorHandles(const string symbol)
  {
   if(g_market_indicator_symbol != symbol)
     {
      ReleaseMarketIndicatorHandles();
      g_market_indicator_symbol = symbol;
     }
   if(g_market_ema_9_handle == INVALID_HANDLE)
      g_market_ema_9_handle = iMA(symbol, PERIOD_M5, 9, 0, MODE_EMA, PRICE_CLOSE);
   if(g_market_ema_20_handle == INVALID_HANDLE)
      g_market_ema_20_handle = iMA(symbol, PERIOD_M5, 20, 0, MODE_EMA, PRICE_CLOSE);
   if(g_market_ema_50_handle == INVALID_HANDLE)
      g_market_ema_50_handle = iMA(symbol, PERIOD_M5, 50, 0, MODE_EMA, PRICE_CLOSE);
   if(g_market_rsi_14_handle == INVALID_HANDLE)
      g_market_rsi_14_handle = iRSI(symbol, PERIOD_M5, 14, PRICE_CLOSE);
   if(g_market_atr_14_handle == INVALID_HANDLE)
      g_market_atr_14_handle = iATR(symbol, PERIOD_M5, 14);
   if(g_market_daily_vwap_handle == INVALID_HANDLE)
      g_market_daily_vwap_handle = iCustom(symbol, PERIOD_M5, "Daily_VWAP");
  }

bool CopyMarketIndicatorValues(const int handle, const int start_shift, const int count,
                               double &values[])
  {
   if(count <= 0)
      return false;
   ArrayResize(values, count);
   ArraySetAsSeries(values, false);
   ArrayInitialize(values, EMPTY_VALUE);
   if(handle == INVALID_HANDLE || start_shift < 0)
      return false;
   ResetLastError();
   return (CopyBuffer(handle, 0, start_shift, count, values) == count);
  }

bool MarketIndicatorValueAvailable(const double value, const string indicator)
  {
   if(!MathIsValidNumber(value) || value == EMPTY_VALUE)
      return false;
   if(indicator == "rsi_14")
      return (value >= 0.0 && value <= 100.0);
   if(indicator == "atr_14")
      return (value >= 0.0);
   return (value > 0.0);
  }

string MarketIndicatorJson(const double value, const bool copied, const int index,
                           const string indicator)
  {
   if(!copied || index < 0 || !MarketIndicatorValueAvailable(value, indicator))
      return "null";
   return DoubleToString(value, 8);
  }

// Serializes the optional position_feedback object for contract 1.5. Requires
// exactly one open position on symbol matching expected_position_identifier
// and zero active orders on symbol; never serializes daily_loss_limit.
bool BuildPositionFeedbackJson(const string symbol, const double daily_realized_points,
                               const ulong expected_position_identifier, const datetime to_time,
                               const int server_utc_offset, string &fragment, string &error)
  {
   fragment = "";
   if(expected_position_identifier == 0 || !MathIsValidNumber(daily_realized_points))
     {
      error = "Identificador ou realizado diário inválido para feedback de posição";
      return false;
     }
   int matches = 0;
   ulong selected_ticket = 0;
   ulong found_identifier = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0)
         continue;
      if(PositionGetString(POSITION_SYMBOL) != symbol)
         continue;
      matches++;
      selected_ticket = ticket;
      found_identifier = (ulong)PositionGetInteger(POSITION_IDENTIFIER);
     }
   if(matches != 1 || selected_ticket == 0 || found_identifier != expected_position_identifier)
     {
      error = "Posição para feedback mudou ou não é única no símbolo; captura cancelada";
      return false;
     }
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong order_ticket = OrderGetTicket(i);
      if(order_ticket > 0 && OrderGetString(ORDER_SYMBOL) == symbol)
        {
         error = "Existe ordem ativa no símbolo; feedback de posição não enviado";
         return false;
        }
     }
   if(!PositionSelectByTicket(selected_ticket))
     {
      error = "Não foi possível selecionar a posição para feedback de posição";
      return false;
     }

   string direction = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL");
   double volume = PositionGetDouble(POSITION_VOLUME);
   double entry_price = PositionGetDouble(POSITION_PRICE_OPEN);
   double sl = PositionGetDouble(POSITION_SL);
   double tp = PositionGetDouble(POSITION_TP);
   double profit = PositionGetDouble(POSITION_PROFIT);
   datetime opened_utc = (datetime)PositionGetInteger(POSITION_TIME) - server_utc_offset;
   if(!MathIsValidNumber(volume) || volume <= 0.0 || !MathIsValidNumber(entry_price) || entry_price <= 0.0 ||
      !MathIsValidNumber(profit) || opened_utc <= 0 || opened_utc > to_time)
     {
      error = "Dados da posição aberta inconsistentes para feedback de posição";
      return false;
     }
   string sl_text = (sl > 0.0 && MathIsValidNumber(sl) ? DoubleToString(sl, 8) : "null");
   string tp_text = (tp > 0.0 && MathIsValidNumber(tp) ? DoubleToString(tp, 8) : "null");
   fragment = ",\"position_feedback\":{\"position_id\":\"" + IntegerToString((long)found_identifier) +
              "\",\"direction\":\"" + direction + "\",\"volume\":" + DoubleToString(volume, 8) +
              ",\"entry_price\":" + DoubleToString(entry_price, 8) +
              ",\"stop_loss\":" + sl_text + ",\"take_profit\":" + tp_text +
              ",\"opened_at\":\"" + UtcIso8601(opened_utc) + "\"" +
              ",\"unrealized_profit\":" + DoubleToString(profit, 2) +
              ",\"daily_realized_points\":" + DoubleToString(daily_realized_points, 8) + "}";
   return true;
  }

bool BuildMarketSnapshot(const string symbol, const int poll_interval_seconds, const int window_hours,
                         const double contracts,
                         const string risk_reward_preference, const double stop_distance_points,
                         const double round_trip_cost, const int entry_types_mask,
                         string &request_id, string &body, string &error,
                         const bool include_position_feedback = false,
                         const double daily_realized_points = 0.0,
                         const ulong expected_position_identifier = 0)
  {
   error = "";
   if(!MathIsValidNumber(stop_distance_points) || stop_distance_points <= 0)
     {
      error = "Configure um stop positivo antes de consultar o backend";
      return false;
     }
   if(!MathIsValidNumber(round_trip_cost) || round_trip_cost < 0 ||
      !MathIsValidNumber(contracts) || contracts <= 0)
     {
      error = "Custo por contrato ou quantidade inválida";
      return false;
     }
   if(risk_reward_preference != "1:2" && risk_reward_preference != "1:3")
     {
      error = "A relação risco-retorno deve ser 1:2 ou 1:3";
      return false;
     }
   if(!IsValidEntryTypesMask(entry_types_mask))
     {
      error = "Selecione ao menos um tipo de ordem válido (MERCADO, LIMIT ou STOP)";
      return false;
     }
   if(!ValidateSnapshotWindowHours(window_hours, error))
      return false;
   // Contract requires tick_flow to span 60-300 seconds ending at sent_at, even
   // when the operator selects a 30-second polling interval.
   int flow_seconds = (poll_interval_seconds < 60 ? 60 : (poll_interval_seconds > 300 ? 300 : poll_interval_seconds));
   request_id = NewRequestId();
   datetime to_time = TimeGMT();
   datetime from_time = to_time - window_hours * 60 * 60;
   int server_utc_offset = (int)(TimeTradeServer() - TimeGMT());
   datetime from_server_time = from_time + server_utc_offset;
   datetime to_server_time = to_time + server_utc_offset;
   string position_feedback_json = "";
   if(include_position_feedback &&
      !BuildPositionFeedbackJson(symbol, daily_realized_points, expected_position_identifier,
                                 to_time, server_utc_offset, position_feedback_json, error))
      return false;
   if(!SymbolSelect(symbol, true))
     {
      error = "Símbolo não disponível no terminal: " + symbol;
      return false;
     }
   if(!SeriesInfoInteger(symbol, PERIOD_M5, SERIES_SYNCHRONIZED))
     {
      error = "Histórico M5 ainda não sincronizado para " + symbol;
      return false;
     }
   EnsureMarketIndicatorHandles(symbol);
   long first_history_time = 0;
   if(!SeriesInfoInteger(symbol, PERIOD_M5, SERIES_FIRSTDATE, first_history_time) ||
      first_history_time == 0 || first_history_time > (long)from_server_time)
     {
      error = "Histórico M5 não cobre o início da janela configurada";
      return false;
     }

   MqlRates rates[];
   ArraySetAsSeries(rates, false);
   int copied = CopyRates(symbol, PERIOD_M5, from_server_time, to_server_time, rates);
   if(copied <= 0)
     {
      error = StringFormat("Sem candles M5 para a janela solicitada (erro %d)", GetLastError());
      return false;
     }
   int closed_count = 0;
   datetime previous_bar_time = 0;
   for(int i = 0; i < copied; i++)
     {
      if(rates[i].time < from_server_time || rates[i].time + 300 > to_server_time)
         continue;
      if(previous_bar_time > 0 && rates[i].time <= previous_bar_time)
        {
         error = "Candles retornados fora da ordem temporal";
         return false;
        }
      if(!MathIsValidNumber(rates[i].open) || !MathIsValidNumber(rates[i].high) ||
         !MathIsValidNumber(rates[i].low) || !MathIsValidNumber(rates[i].close) ||
         rates[i].low > MathMin(rates[i].open, rates[i].close) ||
         rates[i].high < MathMax(rates[i].open, rates[i].close))
        {
         error = "Candles OHLC inconsistentes na janela solicitada";
         return false;
        }
      rates[closed_count] = rates[i];
      previous_bar_time = rates[i].time;
      closed_count++;
     }
   copied = closed_count;
   if(copied <= 0)
     {
      error = "Nenhum candle M5 fechado válido dentro da janela configurada";
      return false;
     }

   MqlTick current_quote;
   if(!SymbolInfoTick(symbol, current_quote) || current_quote.bid <= 0 || current_quote.ask < current_quote.bid)
     {
      error = "Cotação bid/ask atual indisponível ou inconsistente";
      return false;
     }
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   double tick_value_loss = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
   double tick_value_profit = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE_PROFIT);
   long stops_level_points = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   if(point <= 0 || tick_size <= 0 || tick_value_loss <= 0 || tick_value_profit <= 0 ||
      stops_level_points < 0 || digits < 0 || contracts <= 0)
     {
      error = "Propriedades de tick/risco ou quantidade indisponíveis para o símbolo";
      return false;
     }
   datetime quote_utc_time = current_quote.time - server_utc_offset;
   if(quote_utc_time <= 0 || to_time - quote_utc_time > flow_seconds)
     {
      error = "Última cotação está desatualizada para a janela de polling";
      return false;
     }

   datetime flow_from_utc = to_time - flow_seconds;
   datetime flow_from_server = flow_from_utc + server_utc_offset;
   MqlTick trade_ticks[];
   double buy_volume = 0.0;
   double sell_volume = 0.0;
   bool directional_volume_available = false;
   int copied_ticks = CopyTicksRange(symbol, trade_ticks, COPY_TICKS_TRADE,
                                     (ulong)flow_from_server * 1000, (ulong)to_server_time * 1000);
   if(copied_ticks > 0)
     {
      for(int tick_index = 0; tick_index < copied_ticks; tick_index++)
        {
         double volume = (trade_ticks[tick_index].volume_real > 0 ? trade_ticks[tick_index].volume_real : (double)trade_ticks[tick_index].volume);
         if((trade_ticks[tick_index].flags & TICK_FLAG_BUY) != 0)
           {
            buy_volume += volume;
            directional_volume_available = true;
           }
         if((trade_ticks[tick_index].flags & TICK_FLAG_SELL) != 0)
           {
            sell_volume += volume;
            directional_volume_available = true;
           }
        }
     }

   string logical = LogicalSymbolName();
   string sent_at = UtcIso8601(to_time);
   string quote_real_volume = (current_quote.volume_real > 0 ? DoubleToString(current_quote.volume_real, 8) : "null");
    body = "{\"schema_version\":\"1.5\",\"message_type\":\"market_snapshot\",\"request_id\":\"" +
          request_id + "\",\"sent_at\":\"" + sent_at + "\",\"instrument\":{\"logical_symbol\":\"" +
          logical + "\",\"broker_symbol\":\"" + JsonEscape(symbol) + "\"},\"symbol_properties\":{" +
          "\"point\":" + DoubleToString(point, 10) + ",\"tick_size\":" + DoubleToString(tick_size, 10) +
          ",\"tick_value_loss\":" + DoubleToString(tick_value_loss, 8) +
          ",\"tick_value_profit\":" + DoubleToString(tick_value_profit, 8) +
          ",\"stops_level_points\":" + IntegerToString((int)stops_level_points) +
          ",\"digits\":" + IntegerToString(digits) + "},\"timeframe\":\"M5\",\"window\":{\"from\":\"" +
          UtcIso8601(from_time) + "\",\"to\":\"" + sent_at + "\"},\"server_utc_offset_seconds\":" + IntegerToString(server_utc_offset) +
          ",\"history_first_available_at\":\"" + UtcIso8601((datetime)first_history_time - server_utc_offset) + "\"" +
          ",\"current_quote\":{\"timestamp\":\"" + UtcIso8601(quote_utc_time) + "\",\"bid\":" + DoubleToString(current_quote.bid, 8) +
          ",\"ask\":" + DoubleToString(current_quote.ask, 8) + ",\"last\":" + DoubleToString(current_quote.last, 8) +
          ",\"volume\":" + IntegerToString(current_quote.volume) + ",\"volume_real\":" + quote_real_volume +
          ",\"flags\":" + IntegerToString((int)current_quote.flags) + "}" +
          ",\"tick_flow\":{\"from\":\"" + UtcIso8601(flow_from_utc) + "\",\"to\":\"" + sent_at +
          "\",\"classification_available\":" + (directional_volume_available ? "true" : "false") +
          ",\"buy_volume\":" + (directional_volume_available ? DoubleToString(buy_volume, 4) : "null") +
          ",\"sell_volume\":" + (directional_volume_available ? DoubleToString(sell_volume, 4) : "null") + "},\"candles\":[";

    int written = 0;
    bool has_real_volume = false;
    for(int i = 0; i < copied; i++)
     {
       datetime candle_utc_time = rates[i].time - server_utc_offset;
       if(!MathIsValidNumber(rates[i].open) || !MathIsValidNumber(rates[i].high) ||
         !MathIsValidNumber(rates[i].low) || !MathIsValidNumber(rates[i].close) ||
         rates[i].low > MathMin(rates[i].open, rates[i].close) ||
         rates[i].high < MathMax(rates[i].open, rates[i].close))
        {
         error = "Candles OHLC inconsistentes na janela solicitada";
         return false;
        }
       if(written > 0)
         body += ",";
      string real_volume = "null";
      if(rates[i].real_volume > 0)
        {
         real_volume = IntegerToString(rates[i].real_volume);
         has_real_volume = true;
        }
      body += StringFormat("{\"timestamp\":\"%s\",\"open\":%s,\"high\":%s,\"low\":%s,\"close\":%s,\"tick_volume\":%s,\"real_volume\":%s,\"buy_volume\":null,\"sell_volume\":null}",
                           UtcIso8601(candle_utc_time), DoubleToString(rates[i].open, 8),
                           DoubleToString(rates[i].high, 8), DoubleToString(rates[i].low, 8),
                           DoubleToString(rates[i].close, 8), IntegerToString(rates[i].tick_volume),
                           real_volume);
       written++;
      }
   if(written == 0)
     {
      error = "Nenhum candle M5 válido dentro da janela configurada";
      return false;
     }

    int indicator_count = MathMin(written, 288);
    int indicator_start = written - indicator_count;
    int indicator_shifts[];
    ArrayResize(indicator_shifts, indicator_count);
    int latest_shift = -1;
    int oldest_shift = -1;
    for(int indicator_index = 0; indicator_index < indicator_count; indicator_index++)
      {
       int candle_index = indicator_start + indicator_index;
       int shift = iBarShift(symbol, PERIOD_M5, rates[candle_index].time, true);
       indicator_shifts[indicator_index] = shift;
       if(shift < 0)
          continue;
       if(oldest_shift < 0 || shift > oldest_shift)
          oldest_shift = shift;
       if(latest_shift < 0 || shift < latest_shift)
          latest_shift = shift;
      }
    int buffer_count = (oldest_shift >= latest_shift && latest_shift >= 0
                        ? oldest_shift - latest_shift + 1 : 0);
    if(buffer_count <= 0)
       buffer_count = 1;
    double ema_9_values[];
    double ema_20_values[];
    double ema_50_values[];
    double rsi_14_values[];
    double atr_14_values[];
    double daily_vwap_values[];
    bool ema_9_copied = CopyMarketIndicatorValues(g_market_ema_9_handle, latest_shift,
                                                   buffer_count, ema_9_values);
    bool ema_20_copied = CopyMarketIndicatorValues(g_market_ema_20_handle, latest_shift,
                                                    buffer_count, ema_20_values);
    bool ema_50_copied = CopyMarketIndicatorValues(g_market_ema_50_handle, latest_shift,
                                                    buffer_count, ema_50_values);
    bool rsi_14_copied = CopyMarketIndicatorValues(g_market_rsi_14_handle, latest_shift,
                                                    buffer_count, rsi_14_values);
    bool atr_14_copied = CopyMarketIndicatorValues(g_market_atr_14_handle, latest_shift,
                                                    buffer_count, atr_14_values);
    bool daily_vwap_copied = CopyMarketIndicatorValues(g_market_daily_vwap_handle, latest_shift,
                                                        buffer_count, daily_vwap_values);
    body += "],\"terminal_indicators\":{\"source\":\"MetaTrader5\",\"timeframe\":\"M5\",\"definitions\":{" +
            "\"ema_9\":\"iMA(MODE_EMA, PRICE_CLOSE, 9)\"," +
            "\"ema_20\":\"iMA(MODE_EMA, PRICE_CLOSE, 20)\"," +
            "\"ema_50\":\"iMA(MODE_EMA, PRICE_CLOSE, 50)\"," +
            "\"rsi_14\":\"iRSI(PRICE_CLOSE, 14)\"," +
            "\"atr_14\":\"iATR(14)\"," +
            "\"daily_vwap\":\"Daily_VWAP: typical price weighted by tick_volume (minimum 1), reset by broker server day\"}," +
            "\"values\":[";
    for(int indicator_index = 0; indicator_index < indicator_count; indicator_index++)
      {
       if(indicator_index > 0)
          body += ",";
       int candle_index = indicator_start + indicator_index;
       int shift = indicator_shifts[indicator_index];
       int buffer_index = (shift >= 0 ? oldest_shift - shift : -1);
       int safe_buffer_index = (buffer_index >= 0 ? buffer_index : 0);
       body += "{\"timestamp\":\"" + UtcIso8601(rates[candle_index].time - server_utc_offset) +
               "\",\"ema_9\":" + MarketIndicatorJson(ema_9_values[safe_buffer_index], ema_9_copied, buffer_index, "ema_9") +
               ",\"ema_20\":" + MarketIndicatorJson(ema_20_values[safe_buffer_index], ema_20_copied, buffer_index, "ema_20") +
               ",\"ema_50\":" + MarketIndicatorJson(ema_50_values[safe_buffer_index], ema_50_copied, buffer_index, "ema_50") +
               ",\"rsi_14\":" + MarketIndicatorJson(rsi_14_values[safe_buffer_index], rsi_14_copied, buffer_index, "rsi_14") +
               ",\"atr_14\":" + MarketIndicatorJson(atr_14_values[safe_buffer_index], atr_14_copied, buffer_index, "atr_14") +
               ",\"daily_vwap\":" + MarketIndicatorJson(daily_vwap_values[safe_buffer_index], daily_vwap_copied, buffer_index, "daily_vwap") +
               "}";
      }
    int last_indicator_index = indicator_count - 1;
    int last_buffer_index = (indicator_shifts[last_indicator_index] >= 0
                             ? oldest_shift - indicator_shifts[last_indicator_index] : -1);
    int safe_last_buffer_index = (last_buffer_index >= 0 ? last_buffer_index : 0);
    body += "]},\"unavailable_fields\":[\"buy_volume\",\"sell_volume\"";
    if(!has_real_volume)
       body += ",\"real_volume\"";
    if(!ema_9_copied || last_buffer_index < 0 ||
       !MarketIndicatorValueAvailable(ema_9_values[safe_last_buffer_index], "ema_9"))
       body += ",\"terminal_indicators.ema_9\"";
    if(!ema_20_copied || last_buffer_index < 0 ||
       !MarketIndicatorValueAvailable(ema_20_values[safe_last_buffer_index], "ema_20"))
       body += ",\"terminal_indicators.ema_20\"";
    if(!ema_50_copied || last_buffer_index < 0 ||
       !MarketIndicatorValueAvailable(ema_50_values[safe_last_buffer_index], "ema_50"))
       body += ",\"terminal_indicators.ema_50\"";
    if(!rsi_14_copied || last_buffer_index < 0 ||
       !MarketIndicatorValueAvailable(rsi_14_values[safe_last_buffer_index], "rsi_14"))
       body += ",\"terminal_indicators.rsi_14\"";
    if(!atr_14_copied || last_buffer_index < 0 ||
       !MarketIndicatorValueAvailable(atr_14_values[safe_last_buffer_index], "atr_14"))
       body += ",\"terminal_indicators.atr_14\"";
    if(!daily_vwap_copied || last_buffer_index < 0 ||
       !MarketIndicatorValueAvailable(daily_vwap_values[safe_last_buffer_index], "daily_vwap"))
       body += ",\"terminal_indicators.daily_vwap\"";
   body += "],\"preferences\":{\"risk_reward\":\"" + JsonEscape(risk_reward_preference) +
           "\",\"stop_distance_points\":" + DoubleToString(stop_distance_points, 8) +
           ",\"round_trip_cost_per_contract\":" + DoubleToString(round_trip_cost, 8) +
           ",\"contracts\":" + DoubleToString(contracts, 8) +
           ",\"allowed_entry_types\":" + AllowedEntryTypesJson(entry_types_mask) + "}" +
           position_feedback_json + "}";
   return true;
  }

#endif
