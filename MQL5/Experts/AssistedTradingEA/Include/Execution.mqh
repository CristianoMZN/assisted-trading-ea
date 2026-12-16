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

#endif
