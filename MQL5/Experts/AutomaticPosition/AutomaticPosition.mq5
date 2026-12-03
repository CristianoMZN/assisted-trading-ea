#property strict
#property version   "1.01"
#property description "EA determinístico para testar estratégias técnicas sem LLM ou backend."

#include <Trade/Trade.mqh>

enum ENUM_AP_RISK_REWARD
  {
   AP_RR_1_1 = 1,  // Stop:TP = 1:1
   AP_RR_1_2 = 2,  // Stop:TP = 1:2
   AP_RR_1_3 = 3,  // Stop:TP = 1:3
   AP_RR_2_1 = 4   // Stop:TP = 2:1
  };

enum ENUM_AP_SIGNAL
  {
   AP_SIGNAL_NONE = 0,
   AP_SIGNAL_BUY = 1,
   AP_SIGNAL_SELL = -1
  };

input ENUM_TIMEFRAMES InpTimeframe = PERIOD_M5;          // Timeframe de análise
input int InpFastEmaPeriod = 20;                         // EMA curta
input int InpSlowEmaPeriod = 50;                         // EMA longa
input int InpRsiPeriod = 14;                             // Período RSI
input double InpBuyRsiMinimum = 50.0;                    // RSI mínimo para compra
input double InpBuyRsiMaximum = 70.0;                    // RSI máximo para compra
input double InpSellRsiMinimum = 30.0;                   // RSI mínimo para venda
input double InpSellRsiMaximum = 50.0;                   // RSI máximo para venda
input group "Contratos, stop e alvo";
input double InpVolume = 1.0;                            // Contratos/volume do símbolo
input double InpStopPriceUnits = 5.0;                    // Stop base editável em unidades de preço
input ENUM_AP_RISK_REWARD InpRiskReward = AP_RR_1_2;     // Stop:TP: 1:1, 1:2, 1:3 ou 2:1
input double InpRoundTripCostPerContract = 0.0;          // Custo de compra + venda por contrato, moeda da conta
input group "Proteções e execução";
input double InpDailyLossLimit = 0.0;                    // Limite diário de perda, 0 desativa
input ulong InpMagicNumber = 72512026;                   // Magic ID
input int InpDeviationPoints = 10;                       // Desvio máximo em pontos
input string InpLogFileName = "AutomaticPosition.log"; // Log em MQL5/Files

CTrade g_trade;
int g_fast_ema_handle = INVALID_HANDLE;
int g_slow_ema_handle = INVALID_HANDLE;
int g_rsi_handle = INVALID_HANDLE;
bool g_automation_enabled = true;
string g_status = "Inicializando";
string g_signal_text = "Sem sinal";
ENUM_AP_SIGNAL g_recommendation = AP_SIGNAL_NONE;
datetime g_last_auto_order_bar = 0;
double g_preview_entry = 0.0;
double g_preview_sl = 0.0;
double g_preview_tp = 0.0;
string g_label_name = "AP_STATUS";

string RiskRewardText()
  {
   switch(InpRiskReward)
     {
      case AP_RR_1_1: return "1:1";
      case AP_RR_1_3: return "1:3";
      case AP_RR_2_1: return "2:1";
      default:        return "1:2";
     }
  }

int StopMultiple()
  {
   return (InpRiskReward == AP_RR_2_1 ? 2 : 1);
  }

int TargetMultiple()
  {
   switch(InpRiskReward)
     {
      case AP_RR_1_1: return 1;
      case AP_RR_1_3: return 3;
      case AP_RR_2_1: return 1;
      default:        return 2;
     }
  }

double NormalizePriceToTick(const string symbol, const double price, const bool round_up)
  {
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   if(tick_size <= 0)
      return NormalizeDouble(price, digits);
   double ticks = price / tick_size;
   double aligned_ticks = (round_up ? MathCeil(ticks - 0.000000001) : MathFloor(ticks + 0.000000001));
   return NormalizeDouble(aligned_ticks * tick_size, digits);
  }

bool CalculateTradeLevels(const ENUM_AP_SIGNAL signal, double &entry, double &sl,
                          double &tp, string &error)
  {
   error = "";
   MqlTick tick;
   double point = SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   double tick_size = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   long stops_level = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL);
   if(signal == AP_SIGNAL_NONE || point <= 0 || tick_size <= 0 ||
      !SymbolInfoTick(_Symbol, tick) || tick.ask <= 0 || tick.bid <= 0)
     {
      error = "Cotação ou propriedades de preço do símbolo indisponíveis";
      return false;
     }
   if(stops_level < 0)
     {
      error = "StopsLevel do símbolo indisponível";
      return false;
     }

   bool buy = (signal == AP_SIGNAL_BUY);
   entry = (buy ? tick.ask : tick.bid);
   double requested_base_stop_distance = InpStopPriceUnits;
   double base_stop_ticks = MathCeil(requested_base_stop_distance / tick_size - 0.000000001);
   base_stop_ticks = MathMax(1.0, base_stop_ticks);
   double executable_base_stop_distance = base_stop_ticks * tick_size;
   double executable_stop_distance = executable_base_stop_distance * StopMultiple();
   sl = NormalizePriceToTick(_Symbol,
                             entry + (buy ? -executable_stop_distance : executable_stop_distance),
                             !buy);
   double actual_stop_distance = (buy ? entry - sl : sl - entry);
   double effective_base_stop_distance = actual_stop_distance / StopMultiple();
   double target_distance = effective_base_stop_distance * TargetMultiple();
   tp = NormalizePriceToTick(_Symbol,
                             entry + (buy ? target_distance : -target_distance),
                             buy);

   if(sl <= 0 || tp <= 0 ||
      (buy && (sl >= entry || tp <= entry)) || (!buy && (sl <= entry || tp >= entry)))
     {
      error = "SL/TP inválido após alinhamento ao tick do símbolo";
      return false;
     }

   // Stops level é expresso em pontos MT5. Valida os preços finais contra o lado
   // de fechamento da cotação, sem trocar silenciosamente a distância configurada.
   double minimum_distance = (double)stops_level * point;
   double sl_distance_from_close = (buy ? tick.bid - sl : sl - tick.ask);
   double tp_distance_from_close = (buy ? tp - tick.bid : tick.ask - tp);
   if(sl_distance_from_close + tick_size * 0.000000001 < minimum_distance ||
      tp_distance_from_close + tick_size * 0.000000001 < minimum_distance)
     {
      error = StringFormat("SL/TP não respeitam o StopsLevel do broker (mínimo %s; distância SL %s; TP %s)",
                           DoubleToString(minimum_distance, _Digits),
                           DoubleToString(sl_distance_from_close, _Digits),
                           DoubleToString(tp_distance_from_close, _Digits));
      return false;
     }
   return true;
  }

bool WriteEvent(const string event_name, const string detail)
  {
   ResetLastError();
   int file = FileOpen(InpLogFileName, FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI |
                       FILE_SHARE_READ | FILE_SHARE_WRITE, 0, CP_UTF8);
   if(file == INVALID_HANDLE)
     {
      Print("AutomaticPosition: falha ao abrir log, erro ", GetLastError());
      return false;
     }
   FileSeek(file, 0, SEEK_END);
   string line = StringFormat("%s|%s|%s|%s|volume=%s|stop_price_units=%s|rr=%s\r\n",
                              TimeToString(TimeTradeServer(), TIME_DATE | TIME_SECONDS),
                              _Symbol, event_name, detail, DoubleToString(InpVolume, 4),
                              DoubleToString(InpStopPriceUnits, 2), RiskRewardText());
   bool ok = (FileWriteString(file, line) > 0);
   FileFlush(file);
   FileClose(file);
   return ok;
  }

void UpdatePanel()
  {
   string recommendation = (g_recommendation == AP_SIGNAL_BUY ? "COMPRA" :
                            (g_recommendation == AP_SIGNAL_SELL ? "VENDA" : "SEM POSIÇÃO"));
   string levels = (g_recommendation == AP_SIGNAL_NONE ? "Níveis: —" :
                    StringFormat("Entrada ref. %s | SL %s | TP %s",
                                 DoubleToString(g_preview_entry, _Digits),
                                 DoubleToString(g_preview_sl, _Digits),
                                 DoubleToString(g_preview_tp, _Digits)));
   string text = StringFormat("AutomaticPosition | %s %s\nAutomação: %s · análise em cada atualização de cotação\nEstratégia: cruzamento EMA %d/%d + RSI %d\nContratos: %s | Stop: %s unidades de preço | RR %s | Custo ida e volta: %s\nRecomendação: %s · %s\n%s\n%s · %s",
                              _Symbol, EnumToString(InpTimeframe),
                              (g_automation_enabled ? "LIGADA" : "DESLIGADA"),
                              InpFastEmaPeriod, InpSlowEmaPeriod, InpRsiPeriod,
                              DoubleToString(InpVolume, 2), DoubleToString(InpStopPriceUnits, 1), RiskRewardText(),
                              DoubleToString(InpRoundTripCostPerContract, 2),
                              recommendation, levels, g_status, g_signal_text);
   ObjectSetString(0, g_label_name, OBJPROP_TEXT, text);
   ChartRedraw();
  }

bool ValidateSettings(string &error)
  {
   error = "";
   if(InpFastEmaPeriod < 2 || InpSlowEmaPeriod <= InpFastEmaPeriod)
      error = "EMA longa deve ser maior que EMA curta; períodos devem ser válidos";
   else if(InpRsiPeriod < 2 || InpBuyRsiMinimum < 0 || InpBuyRsiMaximum > 100 ||
           InpBuyRsiMinimum >= InpBuyRsiMaximum || InpSellRsiMinimum < 0 ||
           InpSellRsiMaximum > 100 || InpSellRsiMinimum >= InpSellRsiMaximum)
      error = "Parâmetros do RSI inválidos";
   else if(!MathIsValidNumber(InpVolume) || InpVolume <= 0)
      error = "Volume precisa ser positivo";
   else if(!MathIsValidNumber(InpStopPriceUnits) || InpStopPriceUnits <= 0)
      error = "Stop fixo precisa ser positivo";
   else if(!MathIsValidNumber(InpRoundTripCostPerContract) || InpRoundTripCostPerContract < 0)
      error = "Custo de ida e volta não pode ser negativo";
   else if(!MathIsValidNumber(InpDailyLossLimit) || InpDailyLossLimit < 0)
      error = "Limite diário não pode ser negativo";
   else if(InpDeviationPoints < 0)
      error = "Desvio não pode ser negativo";
   return (StringLen(error) == 0);
  }

bool ValidateVolume(string &error)
  {
   double minimum = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maximum = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(minimum <= 0 || maximum < minimum || step <= 0)
     {
      error = "Limites de volume do símbolo indisponíveis";
      return false;
     }
   if(InpVolume < minimum || InpVolume > maximum ||
      MathAbs((InpVolume - minimum) / step - MathRound((InpVolume - minimum) / step)) > 0.000001)
     {
      error = StringFormat("Volume inválido: mínimo %s, máximo %s, passo %s",
                           DoubleToString(minimum, 4), DoubleToString(maximum, 4), DoubleToString(step, 4));
      return false;
     }
   return true;
  }

double CalculateDailyPnl()
  {
   MqlDateTime now_parts;
   TimeToStruct(TimeTradeServer(), now_parts);
   now_parts.hour = 0;
   now_parts.min = 0;
   now_parts.sec = 0;
   datetime day_start = StructToTime(now_parts);
   double pnl = 0.0;
   if(HistorySelect(day_start, TimeTradeServer()))
     {
      for(int i = 0; i < HistoryDealsTotal(); i++)
        {
         ulong ticket = HistoryDealGetTicket(i);
         if(ticket > 0 && (ulong)HistoryDealGetInteger(ticket, DEAL_MAGIC) == InpMagicNumber)
            pnl += HistoryDealGetDouble(ticket, DEAL_PROFIT) + HistoryDealGetDouble(ticket, DEAL_SWAP) +
                   HistoryDealGetDouble(ticket, DEAL_COMMISSION) + HistoryDealGetDouble(ticket, DEAL_FEE);
        }
     }
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket > 0 && (ulong)PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         pnl += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
     }
   return pnl;
  }

ENUM_AP_SIGNAL ReadSignal(string &description, datetime &signal_bar,
                          double &fast_previous, double &fast_current,
                          double &slow_current, double &rsi_current)
  {
   description = "Sem cruzamento confirmado";
   double fast[3], slow[3], rsi[3];
   MqlRates bars[3];
   if(CopyBuffer(g_fast_ema_handle, 0, 1, 2, fast) != 2 ||
      CopyBuffer(g_slow_ema_handle, 0, 1, 2, slow) != 2 ||
      CopyBuffer(g_rsi_handle, 0, 1, 1, rsi) != 1 ||
      CopyRates(_Symbol, InpTimeframe, 1, 2, bars) != 2)
     {
      description = "Histórico insuficiente para calcular indicadores";
      return AP_SIGNAL_NONE;
     }
   // CopyBuffer/CopyRates com start=1 devolvem candle fechado mais antigo no índice 0.
   fast_previous = fast[0];
   fast_current = fast[1];
   slow_current = slow[1];
   rsi_current = rsi[0];
   signal_bar = bars[1].time;
   bool bullish_cross = (bars[0].close <= fast[0] && bars[1].close > fast[1]);
   bool bearish_cross = (bars[0].close >= fast[0] && bars[1].close < fast[1]);
   if(bullish_cross && fast_current > slow_current && rsi_current >= InpBuyRsiMinimum &&
      rsi_current <= InpBuyRsiMaximum)
     {
      description = StringFormat("Compra: cruzou EMA curta acima; tendência alta; RSI %.1f", rsi_current);
      return AP_SIGNAL_BUY;
     }
   if(bearish_cross && fast_current < slow_current && rsi_current >= InpSellRsiMinimum &&
      rsi_current <= InpSellRsiMaximum)
     {
      description = StringFormat("Venda: cruzou EMA curta abaixo; tendência baixa; RSI %.1f", rsi_current);
      return AP_SIGNAL_SELL;
     }
   return AP_SIGNAL_NONE;
  }

bool HasManagedPosition()
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket > 0 && (ulong)PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         return true;
     }
   return false;
  }

bool BuildPreviewPrices(const ENUM_AP_SIGNAL signal, double &entry, double &sl, double &tp)
  {
   string error;
   return CalculateTradeLevels(signal, entry, sl, tp, error);
  }

bool SendSignal(const ENUM_AP_SIGNAL signal, const string description)
  {
   if(signal == AP_SIGNAL_NONE)
      return false;
   if(PositionSelect(_Symbol) || HasManagedPosition())
     {
      g_status = "Entrada ignorada: já existe posição neste símbolo";
      WriteEvent("entry_blocked_position_exists", description);
      return false;
     }
   string volume_error;
   if(!ValidateVolume(volume_error))
     {
      g_status = volume_error;
      WriteEvent("entry_blocked_volume", volume_error);
      return false;
     }
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick) || tick.ask <= 0 || tick.bid <= 0)
     {
      g_status = "Cotação indisponível";
      WriteEvent("entry_blocked_quote", g_status);
      return false;
     }
   double entry = 0.0, sl = 0.0, tp = 0.0;
   string levels_error;
   if(!CalculateTradeLevels(signal, entry, sl, tp, levels_error))
     {
      g_status = levels_error;
      WriteEvent("entry_blocked_stop_level", g_status);
      return false;
     }
   bool buy = (signal == AP_SIGNAL_BUY);
   double estimated_loss = 0.0;
   double estimated_profit = 0.0;
   ENUM_ORDER_TYPE order_type = (buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   if(!OrderCalcProfit(order_type, _Symbol, InpVolume, entry, sl, estimated_loss) ||
      !OrderCalcProfit(order_type, _Symbol, InpVolume, entry, tp, estimated_profit))
     {
      g_status = "MT5 não conseguiu estimar risco e retorno";
      WriteEvent("entry_blocked_profit_calc", g_status);
      return false;
     }
   double total_cost = InpRoundTripCostPerContract * InpVolume;
   double net_reward = estimated_profit - total_cost;
   g_preview_entry = entry;
   g_preview_sl = sl;
   g_preview_tp = tp;
   g_trade.SetExpertMagicNumber(InpMagicNumber);
   g_trade.SetDeviationInPoints((ulong)InpDeviationPoints);
   g_trade.SetTypeFillingBySymbol(_Symbol);
   bool sent = (buy ? g_trade.Buy(InpVolume, _Symbol, 0.0, sl, tp, "AutomaticPosition") :
                      g_trade.Sell(InpVolume, _Symbol, 0.0, sl, tp, "AutomaticPosition"));
   uint retcode = g_trade.ResultRetcode();
   if(!sent || (retcode != TRADE_RETCODE_DONE && retcode != TRADE_RETCODE_DONE_PARTIAL &&
                retcode != TRADE_RETCODE_PLACED))
     {
      g_status = "Ordem rejeitada: " + g_trade.ResultRetcodeDescription();
      WriteEvent("entry_rejected", StringFormat("%s; retcode=%u", description, retcode));
      return false;
     }
   g_status = StringFormat("%s enviada · entrada %s · SL %s · TP %s · contratos %s · perda estimada %s · retorno líquido estimado %s",
                            (buy ? "Compra" : "Venda"), DoubleToString(entry, _Digits),
                            DoubleToString(sl, _Digits), DoubleToString(tp, _Digits),
                            DoubleToString(InpVolume, 2),
                            DoubleToString(MathAbs(estimated_loss) + total_cost, 2),
                            DoubleToString(net_reward, 2));
   WriteEvent("entry_sent", StringFormat("%s; entry=%s; sl=%s; tp=%s; contracts=%s; cost=%s; net_reward=%s; order=%I64u",
                                         description, DoubleToString(entry, _Digits), DoubleToString(sl, _Digits),
                                         DoubleToString(tp, _Digits), DoubleToString(InpVolume, 2),
                                         DoubleToString(total_cost, 2),
                                         DoubleToString(net_reward, 2), g_trade.ResultOrder()));
   return true;
  }

int OnInit()
  {
   string error;
   if(!ValidateSettings(error))
     {
      Print("AutomaticPosition: ", error);
      return INIT_PARAMETERS_INCORRECT;
     }
   g_fast_ema_handle = iMA(_Symbol, InpTimeframe, InpFastEmaPeriod, 0, MODE_EMA, PRICE_CLOSE);
   g_slow_ema_handle = iMA(_Symbol, InpTimeframe, InpSlowEmaPeriod, 0, MODE_EMA, PRICE_CLOSE);
   g_rsi_handle = iRSI(_Symbol, InpTimeframe, InpRsiPeriod, PRICE_CLOSE);
   if(g_fast_ema_handle == INVALID_HANDLE || g_slow_ema_handle == INVALID_HANDLE || g_rsi_handle == INVALID_HANDLE)
     {
      Print("AutomaticPosition: falha ao criar indicadores, erro ", GetLastError());
      return INIT_FAILED;
     }
   g_trade.SetExpertMagicNumber(InpMagicNumber);
   g_trade.SetDeviationInPoints((ulong)InpDeviationPoints);
   g_automation_enabled = true;
   g_status = "Automação ativa; aguardando atualização de cotação";
   ObjectCreate(0, g_label_name, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, g_label_name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, g_label_name, OBJPROP_XDISTANCE, 12);
   ObjectSetInteger(0, g_label_name, OBJPROP_YDISTANCE, 22);
   ObjectSetInteger(0, g_label_name, OBJPROP_COLOR, clrWhite);
   ObjectSetInteger(0, g_label_name, OBJPROP_FONTSIZE, 10);
   ObjectSetString(0, g_label_name, OBJPROP_FONT, "Arial");
   UpdatePanel();
   WriteEvent("initialized", StringFormat("timeframe=%s; ema_fast=%d; ema_slow=%d; rsi=%d; contracts=%s; stop_price_units=%s; rr=%s",
                                           EnumToString(InpTimeframe), InpFastEmaPeriod,
                                           InpSlowEmaPeriod, InpRsiPeriod, DoubleToString(InpVolume, 2),
                                           DoubleToString(InpStopPriceUnits, 2), RiskRewardText()));
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   if(g_fast_ema_handle != INVALID_HANDLE) IndicatorRelease(g_fast_ema_handle);
   if(g_slow_ema_handle != INVALID_HANDLE) IndicatorRelease(g_slow_ema_handle);
   if(g_rsi_handle != INVALID_HANDLE) IndicatorRelease(g_rsi_handle);
   ObjectDelete(0, g_label_name);
  }

void OnTick()
  {
   // Executa a análise a cada atualização de cotação recebida pelo gráfico.
   if(!g_automation_enabled)
      return;
   if(InpDailyLossLimit > 0)
     {
      double daily_pnl = CalculateDailyPnl();
      if(daily_pnl <= -InpDailyLossLimit)
        {
         g_automation_enabled = false;
         g_status = "Limite diário atingido; automação desligada e SL/TP existentes mantidos";
         WriteEvent("daily_loss_limit_reached", DoubleToString(daily_pnl, 2));
         UpdatePanel();
         return;
        }
     }
   if(PositionSelect(_Symbol) || HasManagedPosition())
     {
      g_status = "Automação pausada: já existe uma posição aberta";
      UpdatePanel();
      return;
     }
   double fast_previous = 0.0, fast_current = 0.0, slow_current = 0.0, rsi_current = 0.0;
   datetime signal_bar = 0;
   string description;
   ENUM_AP_SIGNAL signal = ReadSignal(description, signal_bar, fast_previous, fast_current,
                                      slow_current, rsi_current);
   g_signal_text = description;
   g_recommendation = signal;
   g_preview_entry = 0.0;
   g_preview_sl = 0.0;
   g_preview_tp = 0.0;
   if(signal != AP_SIGNAL_NONE)
      BuildPreviewPrices(signal, g_preview_entry, g_preview_sl, g_preview_tp);
   if(signal == AP_SIGNAL_NONE)
      g_status = "Automação analisou o gráfico; sem entrada";
   else if(signal_bar > 0 && signal_bar == g_last_auto_order_bar)
      g_status = "Sinal repetido no mesmo candle; a estratégia foi recalculada sem duplicar a tentativa";
   else
     {
      g_last_auto_order_bar = signal_bar;
      WriteEvent("automatic_signal_detected", StringFormat("%s; signal_bar=%s",
                                                            description, TimeToString(signal_bar)));
      SendSignal(signal, description);
     }
   UpdatePanel();
  }

