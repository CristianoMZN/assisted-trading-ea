#ifndef ASSISTED_TRADING_EXECUTION_MQH
#define ASSISTED_TRADING_EXECUTION_MQH

#include "Types.mqh"
#include "ExecutionLevelMath.mqh"

bool HasPositionForSymbol(const string symbol)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionGetSymbol(i) == symbol)
         return true;
   return false;
  }

bool HasActiveOrderForSymbol(const string symbol)
  {
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong ticket = OrderGetTicket(i);
      if(ticket > 0 && OrderGetString(ORDER_SYMBOL) == symbol)
         return true;
     }
   return false;
  }

int CountPositionsForSymbol(const string symbol)
  {
   int count = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionGetSymbol(i) == symbol)
         count++;
   return count;
  }

// Selects the position on symbol whose POSITION_IDENTIFIER matches exactly.
// Only reads PositionGet* after a true return value.
bool SelectPositionByIdentifier(const string symbol, const ulong position_identifier)
  {
   if(position_identifier == 0 || StringLen(symbol) == 0)
      return false;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0)
         continue;
      if(PositionGetString(POSITION_SYMBOL) == symbol &&
         (ulong)PositionGetInteger(POSITION_IDENTIFIER) == position_identifier)
         return PositionSelectByTicket(ticket);
     }
   return false;
  }

bool AcquireExecutionLock(const string symbol, string &lock_name, double &lock_token)
  {
   string safe_symbol = symbol;
   StringReplace(safe_symbol, ".", "_");
   StringReplace(safe_symbol, "#", "_");
   lock_name = "ATEA_" + IntegerToString((long)AccountInfoInteger(ACCOUNT_LOGIN)) + "_" + StringSubstr(safe_symbol, 0, 30);
   if(!GlobalVariableCheck(lock_name) && !GlobalVariableTemp(lock_name) && !GlobalVariableCheck(lock_name))
      return false;
   double now = (double)TimeGMT();
   double observed = GlobalVariableGet(lock_name);
   if(observed > now)
      return false;
   lock_token = now + 1800.0 + (double)(GetTickCount() % 1000) / 1000.0;
   return GlobalVariableSetOnCondition(lock_name, lock_token, observed);
  }

void ReleaseExecutionLock(const string lock_name, const double lock_token)
  {
   if(StringLen(lock_name) > 0 && lock_token > 0 && GlobalVariableCheck(lock_name))
      GlobalVariableSetOnCondition(lock_name, 0.0, lock_token);
  }

bool IsPriceOnTick(const double price, const double tick_size)
  {
   if(tick_size <= 0)
      return false;
   double steps = price / tick_size;
   return (MathAbs(steps - MathRound(steps)) < 0.000001);
  }

// Builds the executable plan from the live quote and the configured risk:
// entry is the current ask (BUY) / bid (SELL), the stop loss sits at the
// configured stop distance (floored to whole ticks) and the take profit at
// rr_multiple times that distance. The backend's decision supplies only the
// direction; every price here comes from the market at send time.
bool ValidateAndSendMarketOrder(const AnalysisData &analysis, const string symbol, const double volume,
                                const double stop_distance_points, const int rr_multiple,
                                const double round_trip_cost_per_contract,
                                const ulong magic, const int deviation_points,
                                const int max_quote_age_seconds, MqlTradeResult &result,
                                bool &ambiguous, string &error,
                                double &executed_entry, double &executed_sl, double &executed_tp)
  {
   ZeroMemory(result);
   ambiguous = false;
   error = "";
   executed_entry = 0.0;
   executed_sl = 0.0;
   executed_tp = 0.0;
   if(!analysis.valid || !analysis.actionable || analysis.fixture)
      {
       error = "Análise não pode ser executada";
       return false;
      }
   if(analysis.symbol != symbol || StringLen(symbol) == 0 ||
      !SymbolSelect(symbol, true) || SymbolInfoInteger(symbol, SYMBOL_SELECT) == 0)
      {
       error = "Símbolo da recomendação não corresponde ao símbolo negociável selecionado";
       return false;
      }
   if(TimeGMT() >= analysis.expires_at)
      {
       error = "Resposta do backend venceu antes do envio";
       return false;
      }
   if(HasPositionForSymbol(symbol) || HasActiveOrderForSymbol(symbol))
      {
       error = "Já existe posição ou ordem ativa neste símbolo";
       return false;
      }
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
      {
       error = "Negociação algorítmica não está habilitada no terminal/conta";
       return false;
      }
   if(!MathIsValidNumber(stop_distance_points) || stop_distance_points <= 0 ||
      !MathIsValidNumber(round_trip_cost_per_contract) || round_trip_cost_per_contract < 0 ||
      (rr_multiple != 2 && rr_multiple != 3))
      {
       error = "Configure stop, RR e custo válidos antes de ativar";
       return false;
      }

   double volume_min, volume_max, volume_step;
   if(!ReadSymbolVolumeLimits(symbol, volume_min, volume_max, volume_step, error))
      return false;
   if(volume < volume_min || volume > volume_max ||
      MathAbs((volume - volume_min) / volume_step - MathRound((volume - volume_min) / volume_step)) > 0.000001)
      {
       error = StringFormat("Quantidade inválida para %s: mínimo %s, máximo %s, passo %s",
                            symbol, DoubleToString(volume_min, 4), DoubleToString(volume_max, 4),
                            DoubleToString(volume_step, 4));
       return false;
      }

   MqlTick tick;
   if(!SymbolInfoTick(symbol, tick) || tick.bid <= 0 || tick.ask < tick.bid)
      {
       error = "Cotação atual indisponível ou inconsistente";
       return false;
      }
   datetime current_utc = TimeGMT();
   int server_utc_offset = (int)(TimeTradeServer() - current_utc);
   datetime tick_utc = tick.time - server_utc_offset;
   if(tick_utc <= 0 || current_utc - tick_utc > max_quote_age_seconds)
      {
       error = "Cotação ficou desatualizada antes do envio";
       return false;
      }
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   long stops_level = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
   if(tick_size <= 0 || point <= 0)
      {
       error = "Propriedades de preço do símbolo indisponíveis";
       return false;
      }

   bool buy = (analysis.direction == "BUY");
   double entry = (buy ? tick.ask : tick.bid);
   if(!MathIsValidNumber(entry) || entry <= 0)
      {
       error = "Cotação de execução inválida";
       return false;
      }
   double effective_distance = 0.0;
   ExecutionLevels(buy, entry, stop_distance_points, tick_size, rr_multiple,
                   executed_sl, executed_tp, effective_distance);
   executed_entry = entry;
   if(executed_sl <= 0 || executed_tp <= 0)
      {
       error = "Stop ou alvo derivados são inválidos para a cotação atual";
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }
   if(!IsPriceOnTick(executed_sl, tick_size) || !IsPriceOnTick(executed_tp, tick_size))
      {
       error = "Stop ou alvo derivados não respeitam o tick size do símbolo";
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }

   // Broker rule: SL/TP of a buy are validated against the Bid, of a sell
   // against the Ask (the closing side of the position).
   double minimum_distance = (double)stops_level * point;
   double closing_price = (buy ? tick.bid : tick.ask);
   bool level_violation = false;
   if(buy)
      level_violation = (closing_price - executed_sl < minimum_distance ||
                         executed_tp - closing_price < minimum_distance);
   else
      level_violation = (executed_sl - closing_price < minimum_distance ||
                         closing_price - executed_tp < minimum_distance);
   if(level_violation)
      {
       error = StringFormat("Stop/alvo derivados violam a distância mínima do broker (%s pontos)",
                            DoubleToString(minimum_distance, 2));
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }

   // Defensive invariant: the derived reward must equal rr_multiple x the
   // effective stop distance within one tick (exact by construction).
   double reward_distance = (buy ? executed_tp - entry : entry - executed_tp);
   if(MathAbs(reward_distance - effective_distance * rr_multiple) > tick_size)
      {
       error = "Relação risco-retorno derivada diverge do RR configurado";
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }

   double total_cost = round_trip_cost_per_contract * volume;
   double estimated_target_profit = 0.0;
   ENUM_ORDER_TYPE order_type = (buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   if(!OrderCalcProfit(order_type, symbol, volume, entry, executed_tp, estimated_target_profit))
      {
       error = StringFormat("Não foi possível estimar o retorno no alvo (%d)", GetLastError());
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }
   double net_expected_reward = estimated_target_profit - total_cost;
   if(net_expected_reward <= 0)
      {
       error = "Custos de ida e volta eliminam o retorno esperado";
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }

   MqlTradeRequest request;
   MqlTradeCheckResult check;
   ZeroMemory(request);
   ZeroMemory(check);
   request.action = TRADE_ACTION_DEAL;
   request.symbol = symbol;
   request.magic = magic;
   request.volume = volume;
   request.type = order_type;
   request.price = NormalizeDouble(entry, digits);
   request.sl = NormalizeDouble(executed_sl, digits);
   request.tp = NormalizeDouble(executed_tp, digits);
   request.deviation = deviation_points;
   request.comment = "AssistedTradingEA";
   long fill_mode = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
   long order_modes = SymbolInfoInteger(symbol, SYMBOL_ORDER_MODE);
   if((order_modes & SYMBOL_ORDER_MARKET) != SYMBOL_ORDER_MARKET ||
      (order_modes & SYMBOL_ORDER_SL) != SYMBOL_ORDER_SL ||
      (order_modes & SYMBOL_ORDER_TP) != SYMBOL_ORDER_TP)
      {
       error = "Símbolo não permite ordem a mercado protegida por SL e TP";
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }
   if((fill_mode & SYMBOL_FILLING_FOK) == SYMBOL_FILLING_FOK)
      request.type_filling = ORDER_FILLING_FOK;
   else if((fill_mode & SYMBOL_FILLING_IOC) == SYMBOL_FILLING_IOC)
      request.type_filling = ORDER_FILLING_IOC;
   else
      {
       error = "Broker não oferece política FOK/IOC para ordem a mercado";
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }
   if(!OrderCheck(request, check) || check.retcode != 0)
      {
       error = StringFormat("OrderCheck rejeitou a ordem (%u): %s", check.retcode, check.comment);
       executed_entry = 0.0;
       executed_sl = 0.0;
       executed_tp = 0.0;
       return false;
      }

   ResetLastError();
   bool sent = OrderSend(request, result);
   if(!sent)
      {
       ambiguous = true;
       error = StringFormat("OrderSend falhou (%d, retcode %u): %s", GetLastError(), result.retcode, result.comment);
       return false;
      }
   if(result.retcode != TRADE_RETCODE_DONE && result.retcode != TRADE_RETCODE_DONE_PARTIAL)
      {
       ambiguous = (result.retcode == TRADE_RETCODE_PLACED || result.retcode == TRADE_RETCODE_TIMEOUT ||
                    result.retcode == TRADE_RETCODE_CONNECTION);
       error = StringFormat("Servidor não confirmou execução (retcode %u): %s", result.retcode, result.comment);
       return false;
      }
   return true;
  }

bool IsPendingOrderType(const long order_type)
  {
   return (order_type == ORDER_TYPE_BUY_LIMIT || order_type == ORDER_TYPE_SELL_LIMIT ||
           order_type == ORDER_TYPE_BUY_STOP || order_type == ORDER_TYPE_SELL_STOP);
  }

string PendingOrderTypeLabel(const ENUM_ORDER_TYPE order_type)
  {
   if(order_type == ORDER_TYPE_BUY_LIMIT) return "BUY LIMIT";
   if(order_type == ORDER_TYPE_SELL_LIMIT) return "SELL LIMIT";
   if(order_type == ORDER_TYPE_BUY_STOP) return "BUY STOP";
   if(order_type == ORDER_TYPE_SELL_STOP) return "SELL STOP";
   return "";
  }

// Maps (direction, entry_type) strictly to a Limit or Stop pending order type.
// Never maps to a market order and never supports Stop Limit orders.
bool ResolvePendingOrderType(const string direction, const string entry_type,
                             ENUM_ORDER_TYPE &order_type, bool &buy, string &error)
  {
   error = "";
   buy = (direction == "BUY");
   if(direction != "BUY" && direction != "SELL")
     {
      error = "Direção inválida para ordem pendente";
      return false;
     }
   if(entry_type == "LIMIT")
      order_type = (buy ? ORDER_TYPE_BUY_LIMIT : ORDER_TYPE_SELL_LIMIT);
   else if(entry_type == "STOP")
      order_type = (buy ? ORDER_TYPE_BUY_STOP : ORDER_TYPE_SELL_STOP);
   else
     {
      error = "Tipo de entrada pendente deve ser LIMIT ou STOP (nunca converte para mercado)";
      return false;
     }
   return true;
  }

// Chooses pending order validity by SYMBOL_EXPIRATION_MODE:
// SPECIFIED (short expiration in server clock) -> DAY -> GTC.
bool ResolvePendingExpiration(const string symbol, const int expiration_minutes,
                              ENUM_ORDER_TYPE_TIME &type_time, datetime &expiration,
                              string &error)
  {
   type_time = ORDER_TIME_GTC;
   expiration = 0;
   error = "";
   if(expiration_minutes < 1 || expiration_minutes > 240)
     {
      error = "Expiração da ordem pendente deve ficar entre 1 e 240 minutos";
      return false;
     }
   long modes = SymbolInfoInteger(symbol, SYMBOL_EXPIRATION_MODE);
   if((modes & SYMBOL_EXPIRATION_SPECIFIED) == SYMBOL_EXPIRATION_SPECIFIED)
     {
      datetime server_now = TimeTradeServer();
      if(server_now <= 0)
        {
         error = "Horário do servidor indisponível para expiração da ordem pendente";
         return false;
        }
      type_time = ORDER_TIME_SPECIFIED;
      expiration = (datetime)(server_now + expiration_minutes * 60);
      return true;
     }
   if((modes & SYMBOL_EXPIRATION_DAY) == SYMBOL_EXPIRATION_DAY)
     {
      type_time = ORDER_TIME_DAY;
      expiration = 0;
      return true;
     }
   if((modes & SYMBOL_EXPIRATION_GTC) == SYMBOL_EXPIRATION_GTC)
     {
      type_time = ORDER_TIME_GTC;
      expiration = 0;
      return true;
     }
   error = "Símbolo não informa modo de expiração permitido para ordem pendente";
   return false;
  }

// Places a Limit or Stop pending order at the deterministic backend trigger
// (analysis.entry_price) revalidated against the live quote. SL/TP are derived
// from that same trigger via ExecutionLevels and attached to the order.
// Never converts a pending order to a market order and never moves its trigger.
bool ValidateAndSendPendingOrder(const AnalysisData &analysis, const string symbol, const double volume,
                                 const double stop_distance_points, const int rr_multiple,
                                 const double round_trip_cost_per_contract,
                                 const ulong magic, const int pending_expiration_minutes,
                                 const int max_quote_age_seconds, MqlTradeResult &result,
                                 bool &ambiguous, string &error,
                                 double &order_price_out, double &executed_sl, double &executed_tp,
                                 datetime &order_expiration_out)
  {
   ZeroMemory(result);
   ambiguous = false;
   error = "";
   order_price_out = 0.0;
   executed_sl = 0.0;
   executed_tp = 0.0;
   order_expiration_out = 0;
   if(!analysis.valid || !analysis.actionable || analysis.fixture || analysis.position_feedback)
     {
      error = "Análise não pode ser executada como ordem pendente";
      return false;
     }
   if(analysis.symbol != symbol || StringLen(symbol) == 0 ||
      !SymbolSelect(symbol, true) || SymbolInfoInteger(symbol, SYMBOL_SELECT) == 0)
     {
      error = "Símbolo da recomendação não corresponde ao símbolo negociável selecionado";
      return false;
     }
   if(TimeGMT() >= analysis.expires_at)
     {
      error = "Resposta do backend venceu antes do envio da ordem pendente";
      return false;
     }
   if(HasPositionForSymbol(symbol) || HasActiveOrderForSymbol(symbol))
     {
      error = "Já existe posição ou ordem ativa neste símbolo";
      return false;
     }
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
     {
      error = "Negociação algorítmica não está habilitada no terminal/conta";
      return false;
     }
   if(!MathIsValidNumber(stop_distance_points) || stop_distance_points <= 0 ||
      !MathIsValidNumber(round_trip_cost_per_contract) || round_trip_cost_per_contract < 0 ||
      (rr_multiple != 2 && rr_multiple != 3))
     {
      error = "Configure stop, RR e custo válidos antes de ativar";
      return false;
     }

   ENUM_ORDER_TYPE order_type;
   bool buy = false;
   if(!ResolvePendingOrderType(analysis.direction, analysis.entry_type, order_type, buy, error))
      return false;

   double volume_min, volume_max, volume_step;
   if(!ReadSymbolVolumeLimits(symbol, volume_min, volume_max, volume_step, error))
      return false;
   if(volume < volume_min || volume > volume_max ||
      MathAbs((volume - volume_min) / volume_step - MathRound((volume - volume_min) / volume_step)) > 0.000001)
     {
      error = StringFormat("Quantidade inválida para %s: mínimo %s, máximo %s, passo %s",
                           symbol, DoubleToString(volume_min, 4), DoubleToString(volume_max, 4),
                           DoubleToString(volume_step, 4));
      return false;
     }

   MqlTick tick;
   if(!SymbolInfoTick(symbol, tick) || tick.bid <= 0 || tick.ask < tick.bid)
     {
      error = "Cotação atual indisponível ou inconsistente";
      return false;
     }
   datetime current_utc = TimeGMT();
   int server_utc_offset = (int)(TimeTradeServer() - current_utc);
   datetime tick_utc = tick.time - server_utc_offset;
   if(tick_utc <= 0 || current_utc - tick_utc > max_quote_age_seconds)
     {
      error = "Cotação ficou desatualizada antes do envio da ordem pendente";
      return false;
     }
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   long stops_level = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
   long order_modes = SymbolInfoInteger(symbol, SYMBOL_ORDER_MODE);
   if(tick_size <= 0 || point <= 0)
     {
      error = "Propriedades de preço do símbolo indisponíveis";
      return false;
     }
   bool is_limit = (analysis.entry_type == "LIMIT");
   if((is_limit && (order_modes & SYMBOL_ORDER_LIMIT) != SYMBOL_ORDER_LIMIT) ||
      (!is_limit && (order_modes & SYMBOL_ORDER_STOP) != SYMBOL_ORDER_STOP) ||
      (order_modes & SYMBOL_ORDER_SL) != SYMBOL_ORDER_SL ||
      (order_modes & SYMBOL_ORDER_TP) != SYMBOL_ORDER_TP)
     {
      error = "Símbolo não permite este tipo de ordem pendente protegido por SL e TP";
      return false;
     }

   double order_price = NormalizeDouble(analysis.entry_price, digits);
   double minimum_distance = (double)stops_level * point;
   if(!PendingTriggerIsValid(buy, is_limit, order_price, tick.bid, tick.ask, minimum_distance, tick_size))
     {
      error = StringFormat("Preço-gatilho %s ficou inválido para a cotação viva (bid %s, ask %s): lado/stops_level; solicite nova análise",
                           DoubleToString(order_price, digits), DoubleToString(tick.bid, digits),
                           DoubleToString(tick.ask, digits));
      return false;
     }

   double effective_distance = 0.0;
   ExecutionLevels(buy, order_price, stop_distance_points, tick_size, rr_multiple,
                   executed_sl, executed_tp, effective_distance);
   if(executed_sl <= 0.0 || executed_tp <= 0.0 ||
      !IsPriceOnTick(executed_sl, tick_size) || !IsPriceOnTick(executed_tp, tick_size))
     {
      error = "Stop ou alvo derivados do gatilho são inválidos ou fora do tick";
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }
   bool sl_tp_violation = false;
   if(buy)
      sl_tp_violation = ((order_price - executed_sl) < minimum_distance - 1e-9 ||
                         (executed_tp - order_price) < minimum_distance - 1e-9);
   else
      sl_tp_violation = ((executed_sl - order_price) < minimum_distance - 1e-9 ||
                         (order_price - executed_tp) < minimum_distance - 1e-9);
   if(sl_tp_violation)
     {
      error = "Stop/alvo derivados do gatilho violam a distância mínima do broker";
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }

   double reward_distance = (buy ? executed_tp - order_price : order_price - executed_tp);
   if(MathAbs(reward_distance - effective_distance * rr_multiple) > tick_size)
     {
      error = "Relação risco-retorno derivada do gatilho diverge do RR configurado";
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }

   double total_cost = round_trip_cost_per_contract * volume;
   double estimated_target_profit = 0.0;
   ENUM_ORDER_TYPE profit_type = (buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   if(!OrderCalcProfit(profit_type, symbol, volume, order_price, executed_tp, estimated_target_profit))
     {
      error = StringFormat("Não foi possível estimar o retorno no alvo da ordem pendente (%d)", GetLastError());
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }
   if(estimated_target_profit - total_cost <= 0)
     {
      error = "Custos de ida e volta eliminam o retorno esperado";
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }

   ENUM_ORDER_TYPE_TIME type_time;
   datetime expiration = 0;
   if(!ResolvePendingExpiration(symbol, pending_expiration_minutes, type_time, expiration, error))
     {
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }

   MqlTradeRequest request;
   MqlTradeCheckResult check;
   ZeroMemory(request);
   ZeroMemory(check);
   request.action = TRADE_ACTION_PENDING;
   request.symbol = symbol;
   request.magic = magic;
   request.volume = volume;
   request.type = order_type;
   request.price = NormalizeDouble(order_price, digits);
   request.sl = NormalizeDouble(executed_sl, digits);
   request.tp = NormalizeDouble(executed_tp, digits);
   request.type_filling = ORDER_FILLING_RETURN;
   request.type_time = type_time;
   request.expiration = expiration;
   request.comment = "AssistedTradingEA";

   if(!OrderCheck(request, check) || check.retcode != 0)
     {
      error = StringFormat("OrderCheck rejeitou a ordem pendente (%u): %s", check.retcode, check.comment);
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }

   ResetLastError();
   bool sent = OrderSend(request, result);
   if(!sent)
     {
      ambiguous = true;
      error = StringFormat("OrderSend de ordem pendente falhou (%d, retcode %u): %s", GetLastError(), result.retcode, result.comment);
      executed_sl = 0.0;
      executed_tp = 0.0;
      return false;
     }
   if(result.retcode == TRADE_RETCODE_PLACED && result.order > 0)
     {
      order_price_out = order_price;
      executed_sl = request.sl;
      executed_tp = request.tp;
      order_expiration_out = expiration;
      return true;
     }
   if(result.retcode == TRADE_RETCODE_DONE || result.retcode == TRADE_RETCODE_DONE_PARTIAL)
     {
      order_price_out = (result.price > 0 ? result.price : order_price);
      order_expiration_out = expiration;
      return true;
     }
   ambiguous = (result.retcode == TRADE_RETCODE_PLACED || result.retcode == TRADE_RETCODE_TIMEOUT ||
                result.retcode == TRADE_RETCODE_CONNECTION);
   error = StringFormat("Servidor não confirmou colocação da ordem pendente (retcode %u): %s", result.retcode, result.comment);
   executed_sl = 0.0;
   executed_tp = 0.0;
   return false;
  }

// Cancels ONLY pending orders placed by this EA (matching symbol and Magic) of
// types BUY_LIMIT, SELL_LIMIT, BUY_STOP or SELL_STOP. Never closes positions,
// never removes position SL/TP and never touches manual/other-Magic orders.
int CancelEaPendingOrders(const string symbol, const ulong magic, int &failed_count, string &detail)
  {
   failed_count = 0;
   detail = "";
   int cancelled = 0;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0)
         continue;
      if(OrderGetString(ORDER_SYMBOL) != symbol)
         continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC) != magic)
         continue;
      long order_type = OrderGetInteger(ORDER_TYPE);
      if(!IsPendingOrderType(order_type))
         continue;

      MqlTradeRequest request;
      MqlTradeResult result;
      ZeroMemory(request);
      ZeroMemory(result);
      request.action = TRADE_ACTION_REMOVE;
      request.order = ticket;
      ResetLastError();
      bool sent = OrderSend(request, result);
      if(sent && result.retcode == TRADE_RETCODE_DONE)
        {
         cancelled++;
         continue;
        }
      failed_count++;
      if(StringLen(detail) > 0)
         detail += "; ";
      detail += StringFormat("order=%I64u retcode=%u (%s) erro=%d",
                             ticket, result.retcode, result.comment, GetLastError());
     }
   return cancelled;
  }

// Short summary of an active pending order on symbol for the Início tab.
// Returns "" when no pending order is active on the symbol.
string ActivePendingOrderSummary(const string symbol)
  {
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0 || OrderGetString(ORDER_SYMBOL) != symbol)
         continue;
      ENUM_ORDER_TYPE order_type = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      if(!IsPendingOrderType(order_type))
         continue;
      int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
      double price = OrderGetDouble(ORDER_PRICE_OPEN);
      double vol = OrderGetDouble(ORDER_VOLUME_CURRENT);
      datetime expiration = (datetime)OrderGetInteger(ORDER_TIME_EXPIRATION);
      string label = PendingOrderTypeLabel(order_type);
      string exp_text = (expiration > 0 ? TimeToString(expiration, TIME_MINUTES) : "dia/GTC");
      return StringFormat("%s %s · vol %s · exp %s (serv.)",
                          label, DoubleToString(price, digits), DoubleToString(vol, 2), exp_text);
     }
   return "";
  }

// Returns true when any open position managed by this Magic on symbol lacks
// SL/TP (or has inverted SL/TP ordering). Independent of g_analysis lifetime,
// so positions opened by pending orders are checked whenever they appear.
bool ManagedPositionProtectionMissing(const string symbol, const ulong magic, string &detail)
  {
   detail = "";
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != symbol ||
         (ulong)PositionGetInteger(POSITION_MAGIC) != magic)
         continue;
      double sl = PositionGetDouble(POSITION_SL);
      double tp = PositionGetDouble(POSITION_TP);
      bool buy_pos = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      bool missing = (!MathIsValidNumber(sl) || !MathIsValidNumber(tp) || sl <= 0.0 || tp <= 0.0 ||
                      (buy_pos && sl >= tp) || (!buy_pos && sl <= tp));
      if(missing)
        {
         detail = StringFormat("ticket=%I64u sl=%s tp=%s",
                               ticket, DoubleToString(sl, 4), DoubleToString(tp, 4));
         return true;
        }
     }
   return false;
  }

// Closes the exact reviewed position at market. Uses a TRADE_ACTION_DEAL order
// with request.position set to the current POSITION_TICKET and the remaining
// POSITION_VOLUME re-read immediately before sending. Never opens, increases,
// reverses or modifies SL/TP of the position, and never attaches SL/TP to the
// closing deal.
bool SendReviewedPositionExit(const string symbol, const ulong expected_position_identifier,
                                  const string expected_direction, const ulong magic,
                                  const int deviation_points, const int max_quote_age_seconds,
                                  MqlTradeResult &result, bool &ambiguous, string &error,
                                  double &executed_price, double &executed_volume)
  {
   ZeroMemory(result);
   ambiguous = false;
   error = "";
   executed_price = 0.0;
   executed_volume = 0.0;
   if(expected_position_identifier == 0 || StringLen(symbol) == 0 ||
      (expected_direction != "BUY" && expected_direction != "SELL"))
     {
      error = "Identificador ou direção da posição inválido para fechamento";
      return false;
     }
   if(!SymbolSelect(symbol, true) || SymbolInfoInteger(symbol, SYMBOL_SELECT) == 0)
     {
      error = "Símbolo do fechamento não está selecionado/disponível";
      return false;
     }
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
     {
      error = "Negociação algorítmica não está habilitada no terminal/conta";
      return false;
     }
   if(!SelectPositionByIdentifier(symbol, expected_position_identifier))
     {
      error = "Posição revisada não está mais aberta (position_id não encontrado)";
      return false;
     }

   ulong position_ticket = (ulong)PositionGetInteger(POSITION_TICKET);
   string position_direction = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL");
   double volume = PositionGetDouble(POSITION_VOLUME);
   if(position_ticket == 0 || position_direction != expected_direction ||
      !MathIsValidNumber(volume) || volume <= 0.0)
     {
      error = "Posição mudou de direção, volume ou ticket desde a revisão; fechamento cancelado";
      return false;
     }

   MqlTick tick;
   if(!SymbolInfoTick(symbol, tick) || tick.bid <= 0 || tick.ask < tick.bid)
     {
      error = "Cotação atual indisponível ou inconsistente para fechamento";
      return false;
     }
   datetime current_utc = TimeGMT();
   int server_utc_offset = (int)(TimeTradeServer() - current_utc);
   datetime tick_utc = tick.time - server_utc_offset;
   if(tick_utc <= 0 || current_utc - tick_utc > max_quote_age_seconds)
     {
      error = "Cotação ficou desatualizada antes do fechamento";
      return false;
     }
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   long order_modes = SymbolInfoInteger(symbol, SYMBOL_ORDER_MODE);
   long fill_mode = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
   if((order_modes & SYMBOL_ORDER_MARKET) != SYMBOL_ORDER_MARKET)
     {
      error = "Símbolo não permite ordem a mercado para saída da posição";
      return false;
     }

   bool close_buy_position = (position_direction == "BUY");
   ENUM_ORDER_TYPE order_type = (close_buy_position ? ORDER_TYPE_SELL : ORDER_TYPE_BUY);
   double price = NormalizeDouble((close_buy_position ? tick.bid : tick.ask), digits);
   if(price <= 0.0 || !MathIsValidNumber(price))
     {
      error = "Preço de saída a mercado inválido";
      return false;
     }

   MqlTradeRequest request;
   MqlTradeCheckResult check;
   ZeroMemory(request);
   ZeroMemory(check);
   request.action = TRADE_ACTION_DEAL;
   request.symbol = symbol;
   request.position = position_ticket;
   request.magic = magic;
   request.volume = volume;
   request.type = order_type;
   request.price = price;
   request.deviation = deviation_points;
   request.comment = "FeedbackPosicao";
   if((fill_mode & SYMBOL_FILLING_FOK) == SYMBOL_FILLING_FOK)
      request.type_filling = ORDER_FILLING_FOK;
   else if((fill_mode & SYMBOL_FILLING_IOC) == SYMBOL_FILLING_IOC)
      request.type_filling = ORDER_FILLING_IOC;
   else
     {
      error = "Broker não oferece política FOK/IOC para fechamento a mercado";
      return false;
     }

   if(!OrderCheck(request, check) || check.retcode != 0)
     {
      error = StringFormat("OrderCheck rejeitou o fechamento (%u): %s", check.retcode, check.comment);
      return false;
     }

   ResetLastError();
   bool sent = OrderSend(request, result);
   if(!sent)
     {
      ambiguous = true;
      error = StringFormat("OrderSend de fechamento falhou (%d, retcode %u): %s", GetLastError(), result.retcode, result.comment);
      return false;
     }
   if(result.retcode != TRADE_RETCODE_DONE && result.retcode != TRADE_RETCODE_DONE_PARTIAL)
     {
      ambiguous = (result.retcode == TRADE_RETCODE_PLACED || result.retcode == TRADE_RETCODE_TIMEOUT ||
                   result.retcode == TRADE_RETCODE_CONNECTION);
      error = StringFormat("Servidor não confirmou fechamento (retcode %u): %s", result.retcode, result.comment);
      return false;
     }
   executed_price = result.price;
   executed_volume = result.volume;
   return true;
  }

#endif
