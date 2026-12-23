#property strict
#property version   "1.00"
#property description "Captura dados M5, consulta backend FastAPI e executa decisões após ativação manual."

#include "Include/Config.mqh"
#include "Include/Types.mqh"
#include "Include/MarketData.mqh"
#include "Include/BackendClient.mqh"
#include "Include/Panel.mqh"
#include "Include/AuditLog.mqh"
#include "Include/DailyRisk.mqh"
#include "Include/Execution.mqh"

AnalysisData g_analysis;
const bool AUTO_START_ENABLED = true;
string g_symbol = "";
string g_status = "Inicializando";
string g_last_request_id = "";
bool g_automation_enabled = false;
bool g_execution_blocked = false;
bool g_execution_pending = false;
bool g_analysis_in_progress = false;
bool g_manual_execution_pending = false;
ulong g_pending_order_ticket = 0;
ulong g_pending_deal_ticket = 0;
string g_execution_lock_name = "";
double g_execution_lock_token = 0.0;
double g_contracts = 0.0;
int g_poll_interval_seconds = 60;
int g_snapshot_window_hours = 24;
string g_risk_reward_preference = "1:2";
double g_stop_distance_points = 0.0;
double g_round_trip_cost_per_contract = 0.0;
double g_daily_loss_limit = 0.0;
bool g_position_feedback_enabled = false;
int g_allowed_entry_types_mask = ENTRY_TYPE_MASK_MARKET;
int g_pending_expiration_minutes = 15;
bool g_daily_pending_cancel_done = false;
bool g_pending_is_close = false;
ulong g_close_position_identifier = 0;
string g_close_expected_direction = "";
double g_daily_realized_pnl = 0.0;
double g_daily_floating_pnl = 0.0;
double g_daily_total_pnl = 0.0;
bool g_daily_limit_reached = false;
string g_daily_close_failure = "";
datetime g_daily_trade_day = 0;
double g_daily_baseline = 0.0;
bool g_history_confirmed = false;
bool g_tester_snapshot_done = false;
datetime g_tester_last_attempt = 0;

void ExportTesterSnapshot()
  {
   if(g_tester_snapshot_done)
      return;
   datetime now = TimeTradeServer();
   if(now <= 0 || (g_tester_last_attempt > 0 && now - g_tester_last_attempt < 60))
      return;
   g_tester_last_attempt = now;
   string request_id, body, error;
   if(!BuildMarketSnapshot(g_symbol, InpPollingIntervalSeconds, g_snapshot_window_hours,
                            InpInitialContracts, InpRiskRewardPreference, InpStopDistancePoints,
                           InpRoundTripCostPerContract, ParseAllowedEntryTypesMask(InpAllowedEntryTypes),
                           request_id, body, error))
     {
      Print("Snapshot de teste indisponível: ", error);
      return;
     }
   string filename = "AssistedTradingEA_snapshot_" + request_id + ".json";
   if(FileIsExist(filename))
     {
      Print("Snapshot de teste não gravado: arquivo já existe: ", filename);
      return;
     }
   ResetLastError();
   int handle = FileOpen(filename, FILE_WRITE | FILE_TXT | FILE_ANSI, 0, CP_UTF8);
   if(handle == INVALID_HANDLE)
     {
      Print("Falha ao abrir arquivo de snapshot de teste: ", GetLastError());
      return;
     }
   uint written = FileWriteString(handle, body);
   FileClose(handle);
   if(written == 0)
     {
      Print("Falha ao gravar snapshot de teste: ", filename);
      return;
     }
   g_tester_snapshot_done = true;
   Print("Snapshot de teste gravado no diretório MQL5/Files do agente: ", filename);
  }

string DailyBlockGlobalName()
  {
   return StringFormat("ATEA_MKT1_%I64u_%I64u_%s",
                       (ulong)AccountInfoInteger(ACCOUNT_LOGIN), InpMagicNumber, g_symbol);
  }

string LegacyDailyPointsName()
  {
   return StringFormat("ATEA_PTS_%I64u_%I64u_%s",
                       (ulong)AccountInfoInteger(ACCOUNT_LOGIN), InpMagicNumber, g_symbol);
  }

string LegacyDailyMarkerName()
  {
   return StringFormat("ATEA_DAILY_%I64u_%I64u",
                       (ulong)AccountInfoInteger(ACCOUNT_LOGIN), InpMagicNumber);
  }

bool LoadDailyBlock(const datetime trading_day)
  {
   string name = DailyBlockGlobalName();
   if(!GlobalVariableCheck(name) || !GlobalVariableCheck(name + "_base") ||
      !GlobalVariableCheck(name + "_block"))
     {
      g_execution_blocked = true;
      return true;
     }
   datetime stored_day = (datetime)GlobalVariableGet(name);
   if(stored_day <= 0 || stored_day > trading_day)
     {
      g_execution_blocked = true;
      return true;
     }
   g_daily_baseline = GlobalVariableGet(name + "_base");
   double blocked = GlobalVariableGet(name + "_block");
   if(!MathIsValidNumber(g_daily_baseline) || (blocked != 0.0 && blocked != 1.0))
     {
      g_execution_blocked = true;
      return true;
     }
   if(stored_day < trading_day)
     {
      g_daily_baseline = 0.0;
      g_daily_limit_reached = (blocked == 1.0);
      // The rollover never re-enables automation after a daily block.
      if(blocked == 1.0)
         g_automation_enabled = false;
      if(!PersistDailyBlock(trading_day))
         g_execution_blocked = true;
     }
   return (blocked == 1.0);
  }

bool PersistDailyBlock(const datetime trading_day)
  {
   string name = DailyBlockGlobalName();
   // Invalidate the commit marker first so an interrupted write fails closed.
   if(GlobalVariableSet(name, 0.0) <= 0)
      return false;
   ResetLastError();
   GlobalVariablesFlush();
   if(GetLastError() != 0)
      return false;
   if(GlobalVariableSet(name + "_base", g_daily_baseline) <= 0 ||
      GlobalVariableSet(name + "_block", g_daily_limit_reached ? 1.0 : 0.0) <= 0 ||
      GlobalVariableSet(name, (double)trading_day) <= 0)
      return false;
   ResetLastError();
   GlobalVariablesFlush();
   return (GetLastError() == 0);
  }

bool MigrateLegacyDailyState(const datetime trading_day, bool &found, string &error)
  {
   found = false;
   error = "";
   string legacy_points = LegacyDailyPointsName();
   string legacy_marker = LegacyDailyMarkerName();
   bool has_points_marker = GlobalVariableCheck(legacy_points);
   bool has_points_base = GlobalVariableCheck(legacy_points + "_base");
   bool has_points_block = GlobalVariableCheck(legacy_points + "_block");
   bool has_old_marker = GlobalVariableCheck(legacy_marker);
   bool legacy_marker_blocks = false;
   found = (has_points_marker || has_points_base || has_points_block || has_old_marker);
   if(!found)
      return true;

   if(has_old_marker)
     {
      datetime old_day = (datetime)GlobalVariableGet(legacy_marker);
      if(old_day <= 0 || old_day > trading_day)
        {
         error = "Marco diário legado inválido; execução permanece bloqueada";
         return false;
        }
      legacy_marker_blocks = (old_day == trading_day);
     }

   g_daily_baseline = 0.0;
   g_daily_limit_reached = false;
   if(has_points_marker || has_points_base || has_points_block)
     {
      if(!has_points_marker || !has_points_base || !has_points_block)
        {
         error = "Estado legado de risco diário incompleto; confira a trava antes de operar";
         return false;
        }
      datetime old_day = (datetime)GlobalVariableGet(legacy_points);
      double old_baseline = GlobalVariableGet(legacy_points + "_base");
      double old_block = GlobalVariableGet(legacy_points + "_block");
      if(old_day <= 0 || old_day > trading_day || !MathIsValidNumber(old_baseline) ||
         (old_block != 0.0 && old_block != 1.0))
        {
         error = "Estado legado de risco diário inválido; execução permanece bloqueada";
         return false;
        }
      if(old_block == 1.0)
         g_daily_limit_reached = true;
      else if(old_day == trading_day && MathAbs(old_baseline) > 0.00000001 && !legacy_marker_blocks)
        {
         error = "Marco legado em pontos SYMBOL_POINT não pode ser convertido com segurança";
         return false;
        }
     }

   if(legacy_marker_blocks)
      g_daily_limit_reached = true;

   if(!PersistDailyBlock(trading_day))
     {
      error = "Não foi possível gravar o estado de risco diário versionado";
      return false;
     }
   return true;
  }

bool ValidateRiskPreferences(string &error)
  {
   error = "";
   if(g_risk_reward_preference != "1:2" && g_risk_reward_preference != "1:3")
     {
      error = "RR deve ser 1:2 ou 1:3";
      return false;
     }
   if(!MathIsValidNumber(g_stop_distance_points) || g_stop_distance_points <= 0)
     {
      error = "Configure stop positivo em pontos";
      return false;
     }
   if(!MathIsValidNumber(g_round_trip_cost_per_contract) || g_round_trip_cost_per_contract < 0)
     {
      error = "Custo de ida e volta não pode ser negativo";
      return false;
     }
   if(!MathIsValidNumber(g_daily_loss_limit) || g_daily_loss_limit <= 0)
     {
      error = "Configure perda máxima diária positiva";
      return false;
     }
   if(!IsValidEntryTypesMask(g_allowed_entry_types_mask))
     {
      error = "Selecione ao menos um tipo de ordem válido (MERCADO, LIMIT ou STOP)";
      return false;
     }
   if(!ValidatePendingExpirationMinutes(g_pending_expiration_minutes, error))
      return false;
   if(!ValidateSnapshotWindowHours(g_snapshot_window_hours, error))
      return false;
   return true;
  }

bool RecordEvent(const string event_name, const string request_id, const string detail)
  {
   if(WriteAuditEvent(InpLogFileName, event_name, g_symbol, request_id, detail))
      return true;
   g_execution_blocked = true;
   g_automation_enabled = false;
   PanelSetAutomation(false);
   g_status = "Falha no registro local; novas operações automáticas bloqueadas";
   Print(g_status, " (", GetLastError(), ")");
   return false;
  }

void UpdateDailyRisk()
  {
   if(!g_history_confirmed)
     {
      g_automation_enabled = false;
      g_status = "Confira o histórico no terminal e confirme no painel";
      return;
     }
   datetime trading_day = TradingDayStart();
   if(trading_day <= 0)
     {
      g_execution_blocked = true;
      g_status = "Data de negociação indisponível · execução bloqueada";
      return;
     }
   if(g_daily_trade_day != trading_day)
     {
      g_daily_trade_day = trading_day;
      g_daily_limit_reached = LoadDailyBlock(trading_day);
      g_daily_pending_cancel_done = false;
      g_daily_close_failure = "";
      if(g_execution_blocked)
        {
         g_automation_enabled = false;
         PanelSetAutomation(false);
         g_status = "Estado diário inconsistente ou indisponível";
         return;
        }
     }
   string calculation_error;
   if(!CalculateDailyPnl(g_symbol, InpMagicNumber, g_daily_realized_pnl, g_daily_floating_pnl,
                          g_daily_total_pnl, calculation_error))
     {
      g_execution_blocked = true;
      g_automation_enabled = false;
      PanelSetAutomation(false);
      g_status = "Apuração diária indisponível · execução bloqueada";
      RecordEvent("daily_pnl_error", "", calculation_error);
      return;
     }
   if(g_daily_loss_limit <= 0)
      return;
   if(g_daily_total_pnl - g_daily_baseline <= -g_daily_loss_limit && !g_daily_limit_reached)
     {
      g_daily_limit_reached = true;
      g_daily_pending_cancel_done = false;
      if(!PersistDailyBlock(trading_day))
        {
         g_execution_blocked = true;
         g_status = "Limite diário atingido · falha ao persistir bloqueio";
         RecordEvent("daily_loss_state_persist_failed", "", DailyBlockGlobalName());
        }
      RecordEvent("daily_loss_limit_reached", "",
                  StringFormat("day=%s; realized=%.2f; floating=%.2f; total=%.2f",
                               TimeToString(trading_day, TIME_DATE), g_daily_realized_pnl,
                               g_daily_floating_pnl, g_daily_total_pnl));
     }
   if(!g_daily_limit_reached)
      return;

   // Daily loss lock never closes positions or removes SL/TP, but cancels this
   // EA's own resting pending orders so they cannot open positions after the lock.
   if(!g_daily_pending_cancel_done && StringLen(g_symbol) > 0)
     {
      int failed_cancel = 0;
      string cancel_detail = "";
      int cancelled_orders = CancelEaPendingOrders(g_symbol, InpMagicNumber, failed_cancel, cancel_detail);
      if(cancelled_orders > 0 || failed_cancel > 0)
        {
         RecordEvent(failed_cancel == 0 ? "daily_pending_orders_cancelled" : "daily_pending_orders_cancel_failed",
                     "", StringFormat("cancelled=%d; failed=%d; %s", cancelled_orders, failed_cancel, cancel_detail));
        }
      if(failed_cancel > 0)
        {
         g_execution_blocked = true;
         g_status = "Limite diário atingido · FALHA ao cancelar ordem pendente do EA; cancele manualmente no MT5";
        }
      else
         g_daily_pending_cancel_done = true;
     }

   g_automation_enabled = false;
   PanelSetAutomation(false);
   if(g_daily_pending_cancel_done && !g_execution_blocked)
      g_status = StringFormat("Limite diário atingido · %.2f pontos-contrato · automação suspensa", g_daily_total_pnl);
  }

bool ResolveConfiguredSymbol(string &symbol, string &error)
  {
   symbol = ConfiguredSymbol();
   error = "";
   string expected = LogicalSymbolName();
   string normalized = symbol;
   StringToUpper(normalized);
   if(StringFind(normalized, expected) < 0)
     {
      error = "Mapeie " + expected + " para o nome negociável correspondente do broker";
      return false;
     }
   ResetLastError();
   if(!SymbolSelect(symbol, true) || SymbolInfoInteger(symbol, SYMBOL_SELECT) == 0)
     {
      error = StringFormat("Símbolo configurado '%s' não está disponível no MT5 (erro %d)",
                           symbol, GetLastError());
      return false;
     }
   return true;
  }

bool ValidateConfiguredVolume(const double volume, string &error)
  {
   error = "";
   double min_volume, max_volume, step;
   if(!ReadSymbolVolumeLimits(g_symbol, min_volume, max_volume, step, error))
      return false;
   if(!MathIsValidNumber(volume) || volume <= 0 || volume < min_volume || volume > max_volume ||
      MathAbs((volume - min_volume) / step - MathRound((volume - min_volume) / step)) > 0.000001)
     {
      error = StringFormat("Quantidade deve respeitar mínimo %s, máximo %s e passo %s para %s",
                           DoubleToString(min_volume, 4), DoubleToString(max_volume, 4),
                           DoubleToString(step, 4), g_symbol);
      return false;
     }
   return true;
  }

bool CanEnableAutomation(string &error)
  {
   if(g_execution_blocked || !g_history_confirmed)
     {
      error = "Execução bloqueada; confira o histórico e o estado local";
      return false;
     }
   if(InpUseFixture)
     {
      error = "Fixture de teste não pode habilitar execução automática";
      return false;
     }
   if(StringLen(InpBackendUrl) == 0 ||
      (StringFind(InpBackendUrl, "http://") != 0 && StringFind(InpBackendUrl, "https://") != 0))
     {
      error = "Configure a URL da REST API FastAPI";
      return false;
     }
   if(!ValidatePollIntervalSeconds(g_poll_interval_seconds, error))
      return false;
   if(!ValidateSnapshotWindowHours(g_snapshot_window_hours, error))
      return false;
   if(InpHttpTimeoutMs < 250 || InpHttpTimeoutMs > 30000)
     {
      error = "Timeout HTTP deve ficar entre 250 e 30000 ms";
      return false;
     }
   if(InpDeviationPoints < 0)
     {
      error = "Desvio de preço não pode ser negativo";
      return false;
     }
   if(StringLen(g_symbol) == 0 || !SymbolSelect(g_symbol, true) || SymbolInfoInteger(g_symbol, SYMBOL_SELECT) == 0)
     {
      error = "Símbolo negociável não está selecionado/disponível";
      return false;
     }
   if(HasActiveOrderForSymbol(g_symbol))
     {
      error = "Existe ordem ativa no símbolo";
      return false;
     }
   if(HasPositionForSymbol(g_symbol) && !g_position_feedback_enabled)
     {
      error = "Existe posição ou ordem ativa no símbolo";
      return false;
     }
   if(HasPositionForSymbol(g_symbol) && CountPositionsForSymbol(g_symbol) != 1)
     {
      error = "Feedback de posição exige posição única no símbolo";
      return false;
     }
   if(!ValidateRiskPreferences(error))
      return false;
   if(!ValidateConfiguredVolume(g_contracts, error))
      return false;
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
     {
      error = "Ative negociação algorítmica no terminal e na conta";
      return false;
     }
   return true;
  }

void UpdatePanel()
  {
   if(g_analysis.valid && !g_analysis.fixture && g_analysis.expires_at > 0 && TimeGMT() >= g_analysis.expires_at)
     {
      bool expired_feedback = g_analysis.position_feedback;
      g_analysis.valid = false;
      g_analysis.actionable = false;
      g_analysis.position_feedback = false;
      g_analysis.close_position = false;
      g_status = (expired_feedback ? "Revisão de feedback expirada · aguardando nova revisão" :
                  "Análise expirada · solicite uma nova análise");
     }
   bool has_position = (StringLen(g_symbol) > 0 && HasPositionForSymbol(g_symbol));
   if(g_analysis.valid && g_analysis.position_feedback && !has_position)
     {
      ZeroMemory(g_analysis);
      if(!g_execution_pending)
         g_status = "Posição encerrada · polling de entrada segue as travas";
     }
   bool position_open = (StringLen(g_symbol) > 0 && (has_position || HasActiveOrderForSymbol(g_symbol)));
   string active_order_summary = (StringLen(g_symbol) > 0 ? ActivePendingOrderSummary(g_symbol) : "");
   PanelUpdate(g_symbol, g_status, g_analysis, g_automation_enabled, g_poll_interval_seconds,
               g_snapshot_window_hours, g_contracts, position_open, (g_execution_blocked || !g_history_confirmed),
               g_daily_realized_pnl, g_daily_floating_pnl, g_daily_total_pnl,
               g_daily_loss_limit, g_daily_limit_reached, g_daily_close_failure,
               g_analysis_in_progress, g_execution_pending,
               (!InpUseFixture && StringLen(InpBackendUrl) > 0 && !g_daily_limit_reached),
               g_stop_distance_points, g_risk_reward_preference, g_history_confirmed,
               g_position_feedback_enabled, active_order_summary);
  }

void InvalidateAnalysisForChangedSettings()
  {
   if(g_execution_pending)
     {
      // Preserve request_id and effective SL/TP for OnTradeTransaction.
      g_analysis.valid = false;
      g_analysis.actionable = false;
     }
   else
      ZeroMemory(g_analysis);
  }

void BuildFixtureAnalysis()
  {
   ZeroMemory(g_analysis);
   string symbol_error;
   if(!ResolveConfiguredSymbol(g_symbol, symbol_error))
     {
      g_status = symbol_error;
      return;
     }
   g_analysis.valid = true;
   g_analysis.fixture = true;
   g_analysis.request_id = "FIXTURE-ONLY";
   g_analysis.symbol = g_symbol;
   g_analysis.direction = "NONE";
   g_analysis.created_at = TimeGMT();
   g_analysis.expires_at = g_analysis.created_at + 60;
   g_analysis.sources_summary = "fixture local identificada";
   if(InpFixtureNoSignal)
     {
      g_analysis.actionable = false;
      g_analysis.scenario = "Fixture sem sinal; não representa análise ao vivo";
      g_analysis.confidence = "low";
      g_status = "FIXTURE DE TESTE · sem sinal · nenhuma ordem será enviada";
      return;
     }
   MqlTick tick;
   double tick_size = SymbolInfoDouble(g_symbol, SYMBOL_TRADE_TICK_SIZE);
   int digits = (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS);
   if(!SymbolInfoTick(g_symbol, tick) || tick_size <= 0)
     {
      g_analysis.valid = false;
      g_status = "Fixture indisponível: cotação ausente";
      return;
     }
   g_analysis.actionable = true;
   g_analysis.direction = "BUY";
   g_analysis.entry_type = "MARKET";
   g_analysis.reference_price = NormalizeDouble(tick.ask, digits);
   g_analysis.entry_price = g_analysis.reference_price;
   g_analysis.risk_reward = "1:2";
   g_analysis.scenario = "Exemplo local para validar interface; não representa análise ao vivo";
   g_analysis.confidence = "low";
   g_status = "FIXTURE DE TESTE · nenhuma ordem será enviada";
  }

bool ApplyCurrentAnalysis(const bool manual)
  {
   string source = (manual ? "manual" : "automatic");
   // The daily result may have changed during the backend request or since
   // the last timer. Recheck before any manual or automatic order.
   UpdateDailyRisk();
   if(g_execution_blocked || !g_history_confirmed || g_daily_limit_reached || (!manual && !g_automation_enabled))
     {
      g_status = "Aplicação bloqueada pela apuração diária ou estado da automação";
      UpdatePanel();
      return false;
     }
   string preference_error;
   if(!ValidateRiskPreferences(preference_error) || !ValidateConfiguredVolume(g_contracts, preference_error))
     {
      g_status = "Aplicação bloqueada: " + preference_error;
      UpdatePanel();
      return false;
     }
   if(manual && (g_automation_enabled || g_analysis_in_progress || g_execution_pending ||
                 g_execution_blocked || g_daily_limit_reached || HasPositionForSymbol(g_symbol) || HasActiveOrderForSymbol(g_symbol)))
     {
      g_status = (g_daily_limit_reached ? "Aplicação manual bloqueada: limite diário atingido" :
                  "Aplicação manual bloqueada: automação, exposição ou execução pendente");
      RecordEvent("manual_apply_blocked", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   if(TimeGMT() >= g_analysis.expires_at)
     {
      g_status = "Aplicação bloqueada: recomendação expirada; solicite uma nova análise";
      if(manual) RecordEvent("manual_apply_blocked", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   if(!g_analysis.valid || !g_analysis.actionable || g_analysis.position_feedback || g_analysis.fixture || g_analysis.symbol != g_symbol ||
      g_analysis.request_id == "")
     {
      g_status = (!g_analysis.valid || !g_analysis.actionable ? "Aplicação bloqueada: recomendação sem sinal ou inválida" :
                  "Aplicação bloqueada: símbolo da recomendação mudou ou identificador ausente");
      if(manual)
         RecordEvent("manual_apply_blocked", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   if(!IsEntryTypeAllowedInMask(g_allowed_entry_types_mask, g_analysis.entry_type))
     {
      g_status = "Aplicação bloqueada: tipo de entrada da recomendação não está habilitado";
      if(manual)
         RecordEvent("manual_apply_blocked", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   if(manual && !RecordEvent("manual_apply_requested", g_analysis.request_id,
                              StringFormat("direction=%s; entry_type=%s; volume=%s; stop_distance=%s pts; rr=%s",
                                           g_analysis.direction, g_analysis.entry_type, DoubleToString(g_contracts, 4),
                                           DoubleToString(g_stop_distance_points, 2),
                                           g_analysis.risk_reward)))
     {
      UpdatePanel();
      return false;
     }
   if(HasPositionForSymbol(g_symbol) || HasActiveOrderForSymbol(g_symbol))
     {
      g_status = "Posição/ordem ativa; recomendação não aplicada";
      if(manual) RecordEvent("manual_apply_blocked", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   MqlTradeResult result;
   bool ambiguous;
   string execution_error;
   string lock_name;
   double lock_token = 0.0;
   if(!AcquireExecutionLock(g_symbol, lock_name, lock_token))
     {
      g_status = "Outra instância está processando uma ordem para este símbolo";
      RecordEvent(manual ? "manual_apply_blocked" : "execution_lock_unavailable", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   // Revalidate daily risk and exposure immediately before order submission.
   UpdateDailyRisk();
   if(g_execution_blocked || !g_history_confirmed || g_daily_limit_reached || (!manual && !g_automation_enabled) ||
      (manual && g_automation_enabled) || g_execution_pending ||
      HasPositionForSymbol(g_symbol) || HasActiveOrderForSymbol(g_symbol))
     {
      ReleaseExecutionLock(lock_name, lock_token);
      g_status = "Aplicação manual bloqueada: o estado operacional mudou antes do envio";
      RecordEvent("manual_apply_blocked", g_analysis.request_id, g_status);
      UpdatePanel();
      return false;
     }
   int rr_multiple = (g_risk_reward_preference == "1:3" ? 3 : 2);
   bool is_pending_entry = (g_analysis.entry_type != "MARKET");
   int max_quote_age = (g_poll_interval_seconds > 60 ? g_poll_interval_seconds : 60);
   string planned_request_id = g_analysis.request_id;
   string planned_type_label = (g_analysis.direction == "BUY" ?
                                (g_analysis.entry_type == "LIMIT" ? "BUY LIMIT" : (g_analysis.entry_type == "STOP" ? "BUY STOP" : "BUY")) :
                                (g_analysis.entry_type == "LIMIT" ? "SELL LIMIT" : (g_analysis.entry_type == "STOP" ? "SELL STOP" : "SELL")));
   bool sent = false;
   datetime pending_expiration = 0;
   if(!is_pending_entry)
      sent = ValidateAndSendMarketOrder(g_analysis, g_symbol, g_contracts, g_stop_distance_points,
                                        rr_multiple, g_round_trip_cost_per_contract,
                                        InpMagicNumber, InpDeviationPoints, max_quote_age,
                                        result, ambiguous, execution_error,
                                        g_analysis.execution_entry, g_analysis.execution_sl, g_analysis.execution_tp);
   else
      sent = ValidateAndSendPendingOrder(g_analysis, g_symbol, g_contracts, g_stop_distance_points,
                                         rr_multiple, g_round_trip_cost_per_contract,
                                         InpMagicNumber, g_pending_expiration_minutes, max_quote_age,
                                         result, ambiguous, execution_error,
                                         g_analysis.execution_entry, g_analysis.execution_sl, g_analysis.execution_tp,
                                         pending_expiration);
   if(!sent)
     {
      if(ambiguous)
        {
         g_execution_blocked = true;
         g_execution_lock_name = lock_name;
         g_execution_lock_token = lock_token;
         if(is_pending_entry)
           {
            g_automation_enabled = false;
            PanelSetAutomation(false);
           }
        }
      else
         ReleaseExecutionLock(lock_name, lock_token);
      g_status = (ambiguous ? "Resultado da ordem ambíguo: " : "Ordem bloqueada/rejeitada: ") + execution_error;
      string failed_event = (manual ? (ambiguous ? "manual_order_ambiguous" : "manual_order_rejected") :
                             (ambiguous ? "order_result_ambiguous" : "order_not_executed"));
      RecordEvent(failed_event, planned_request_id,
                  execution_error + "; entry_type=" + (is_pending_entry ? g_analysis.entry_type : "MARKET") +
                  "; retcode=" + IntegerToString((int)result.retcode));
      UpdatePanel();
      return false;
     }
   if(is_pending_entry && HasActiveOrderForSymbol(g_symbol) && result.deal == 0)
     {
      // Pending order accepted and resting on the broker server: placement is
      // confirmed now (retcode PLACED with order ticket). Do not wait for a deal
      // that may never happen; active-order guard pauses new entries meanwhile.
      double placed_sl = g_analysis.execution_sl;
      double placed_tp = g_analysis.execution_tp;
      double placed_trigger = (result.price > 0 ? result.price : g_analysis.execution_entry);
      ReleaseExecutionLock(lock_name, lock_token);
      g_execution_pending = false;
      g_manual_execution_pending = false;
      g_pending_order_ticket = 0;
      g_pending_deal_ticket = 0;
      ZeroMemory(g_analysis);
      string exp_text = (pending_expiration > 0 ? TimeToString(pending_expiration, TIME_MINUTES) : "dia/GTC");
      bool logged_pending = RecordEvent(manual ? "manual_pending_order_placed" : "pending_order_placed", planned_request_id,
                                        StringFormat("source=%s; type=%s; order=%I64u; volume=%s; trigger=%s; SL=%s; TP=%s; expiration=%s",
                                                     source, planned_type_label, result.order, DoubleToString(g_contracts, 4),
                                                     DoubleToString(placed_trigger, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                     DoubleToString(placed_sl, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                     DoubleToString(placed_tp, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                     exp_text));
      if(logged_pending && !g_execution_blocked)
         g_status = StringFormat("Ordem pendente colocada: %s · aguarda gatilho/expiração (%s)", planned_type_label, exp_text);
      UpdatePanel();
      return logged_pending;
     }
   g_status = StringFormat("Ordem enviada · retcode %u · deal %I64u", result.retcode, result.deal);
   bool logged_order = RecordEvent(manual ? "manual_order_accepted" : "order_executed", g_analysis.request_id,
                                    StringFormat("source=%s; direction=%s; volume=%s; entry=%s; SL=%s; TP=%s; drift=%+.2f; retcode=%u; order=%I64u; deal=%I64u; %s",
                                                 source, g_analysis.direction, DoubleToString(g_contracts, 4),
                                                 DoubleToString(g_analysis.execution_entry, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                 DoubleToString(g_analysis.execution_sl, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                 DoubleToString(g_analysis.execution_tp, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                 g_analysis.execution_entry - g_analysis.reference_price,
                                                 result.retcode, result.order, result.deal, result.comment));
   g_execution_pending = true;
   g_manual_execution_pending = manual;
   g_execution_lock_name = lock_name;
   g_execution_lock_token = lock_token;
   g_pending_order_ticket = result.order;
   g_pending_deal_ticket = result.deal;
   if(logged_order)
      g_status = "Ordem aceita; aguardando confirmação da transação";
   UpdatePanel();
   return true;
  }

bool ApplyReviewedPositionExit(const bool manual)
  {
   string source = (manual ? "manual" : "automatic");
   UpdateDailyRisk();
   if(!g_analysis.valid || !g_analysis.position_feedback || !g_analysis.close_position ||
      g_analysis.fixture || g_analysis.symbol != g_symbol || g_analysis.position_identifier == 0 ||
      (g_analysis.direction != "BUY" && g_analysis.direction != "SELL") || g_analysis.request_id == "")
     {
      g_status = "Fechamento bloqueado: recomendação de saída inválida ou não é CLOSE";
      UpdatePanel();
      return false;
     }
   if(g_execution_blocked || !g_history_confirmed || g_daily_limit_reached || g_execution_pending ||
      (!manual && !g_automation_enabled) || (manual && g_automation_enabled))
     {
      g_status = "Fechamento bloqueado: estado da automação, trava diária ou execução não permite";
      UpdatePanel();
      return false;
     }
   if(TimeGMT() >= g_analysis.expires_at)
     {
      g_status = "Fechamento bloqueado: recomendação de feedback expirada";
      UpdatePanel();
      return false;
     }
   if(InpUseFixture || StringLen(InpBackendUrl) == 0)
     {
      g_status = "Fechamento indisponível na fixture ou sem URL de backend";
      UpdatePanel();
      return false;
     }

   ulong target_identifier = g_analysis.position_identifier;
   string expected_direction = g_analysis.direction;
   string request_id = g_analysis.request_id;

   string lock_name;
   double lock_token = 0.0;
   if(!AcquireExecutionLock(g_symbol, lock_name, lock_token))
     {
      g_status = "Outra instância está processando uma ordem para este símbolo";
      RecordEvent(manual ? "manual_close_blocked" : "close_lock_unavailable", request_id, g_status);
      UpdatePanel();
      return false;
     }

   // Revalidate exposure, daily lock, automation and position identity right before send.
   UpdateDailyRisk();
   if(g_execution_blocked || !g_history_confirmed || g_daily_limit_reached || g_execution_pending ||
      (!manual && !g_automation_enabled) || (manual && g_automation_enabled) ||
      HasActiveOrderForSymbol(g_symbol) || CountPositionsForSymbol(g_symbol) != 1 ||
      !SelectPositionByIdentifier(g_symbol, target_identifier))
     {
      ReleaseExecutionLock(lock_name, lock_token);
      g_status = "Fechamento cancelado: estado ou posição mudou antes do envio";
      RecordEvent(manual ? "manual_close_blocked" : "close_state_changed", request_id, g_status);
      UpdatePanel();
      return false;
     }
   string live_direction = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL");
   double live_volume = PositionGetDouble(POSITION_VOLUME);
   if(live_direction != expected_direction || TimeGMT() >= g_analysis.expires_at)
     {
      ReleaseExecutionLock(lock_name, lock_token);
      g_status = (live_direction != expected_direction ? "Fechamento cancelado: direção da posição mudou" :
                  "Fechamento cancelado: recomendação expirou antes do envio");
      RecordEvent(manual ? "manual_close_blocked" : "close_pre_send_invalid", request_id, g_status);
      UpdatePanel();
      return false;
     }

   // Never send a closing order whose intent could not be written to local audit.
   if(!RecordEvent("close_requested", request_id,
                   StringFormat("source=%s; position_id=%I64u; direction=%s; volume=%s; ref=%s",
                                source, target_identifier, expected_direction,
                                DoubleToString(live_volume, 4),
                                DoubleToString(g_analysis.reference_price, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)))))
     {
      ReleaseExecutionLock(lock_name, lock_token);
      UpdatePanel();
      return false;
     }

   MqlTradeResult result;
   bool ambiguous;
   string execution_error;
   double executed_price = 0.0;
   double executed_volume = 0.0;
   bool sent = SendReviewedPositionExit(g_symbol, target_identifier, expected_direction,
                                        InpMagicNumber, InpDeviationPoints,
                                        (g_poll_interval_seconds > 60 ? g_poll_interval_seconds : 60),
                                        result, ambiguous, execution_error, executed_price, executed_volume);
   if(!sent)
     {
      ReleaseExecutionLock(lock_name, lock_token);
      g_analysis.valid = false;
      g_analysis.position_feedback = false;
      g_analysis.close_position = false;
      if(ambiguous)
        {
         // Ambiguous close stops automation and blocks further operations until checked.
         g_execution_blocked = true;
         g_automation_enabled = false;
         PanelSetAutomation(false);
         RecordEvent(manual ? "manual_close_ambiguous" : "close_ambiguous", request_id,
                     execution_error + "; retcode=" + IntegerToString((int)result.retcode));
         g_status = "Fechamento ambíguo: confira a posição no terminal; automação/ordens bloqueadas";
        }
      else
        {
         RecordEvent(manual ? "manual_close_rejected" : "close_rejected", request_id,
                     execution_error + "; retcode=" + IntegerToString((int)result.retcode));
         if(!g_execution_blocked)
            g_status = "Fechamento bloqueado/rejeitado: " + execution_error;
        }
      UpdatePanel();
      return false;
     }

   ZeroMemory(g_analysis);
   g_execution_pending = true;
   g_pending_is_close = true;
   g_close_position_identifier = target_identifier;
   g_close_expected_direction = expected_direction;
   g_manual_execution_pending = manual;
   g_execution_lock_name = lock_name;
   g_execution_lock_token = lock_token;
   g_pending_order_ticket = result.order;
   g_pending_deal_ticket = result.deal;
   bool logged_accept = RecordEvent(manual ? "manual_close_accepted" : "close_order_accepted", request_id,
                                    StringFormat("source=%s; position_id=%I64u; direction=%s; volume=%s; price=%s; retcode=%u; order=%I64u; deal=%I64u; %s",
                                                 source, target_identifier, expected_direction, DoubleToString(executed_volume, 4),
                                                 DoubleToString(executed_price, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                                 result.retcode, result.order, result.deal, result.comment));
   if(logged_accept && !g_execution_blocked)
      g_status = "Saída aceita pelo servidor · aguardando confirmação da posição";
   UpdatePanel();
   return true;
  }

void RunAnalysis(const bool manual)
  {
   // Do not start even a backend query using a stale daily-risk snapshot.
   UpdateDailyRisk();
   int open_positions = (StringLen(g_symbol) > 0 ? CountPositionsForSymbol(g_symbol) : 0);
   bool active_order = (StringLen(g_symbol) > 0 && HasActiveOrderForSymbol(g_symbol));
   bool review_mode = (open_positions == 1 && !active_order && g_position_feedback_enabled);
   if(manual)
     {
      if(g_automation_enabled || g_analysis_in_progress || g_execution_pending || active_order ||
         (open_positions > 0 && !review_mode))
        {
         if(g_automation_enabled)
            g_status = "Análise manual indisponível com automação ligada";
         else if(g_analysis_in_progress)
            g_status = "Análise manual já está em andamento";
         else if(g_execution_pending)
            g_status = "Análise manual indisponível: execução pendente";
         else if(active_order)
            g_status = "Análise manual indisponível: ordem ativa no símbolo";
         else if(open_positions > 1)
            g_status = "Análise manual indisponível: múltiplas posições no símbolo";
         else
            g_status = "Análise manual indisponível: posição ou ordem ativa";
         UpdatePanel();
         return;
        }
      if(InpUseFixture || StringLen(InpBackendUrl) == 0)
        {
         g_status = (InpUseFixture ? "Análise manual indisponível na fixture de teste" :
                     "Análise manual indisponível: configure a URL do backend");
         UpdatePanel();
         return;
        }
     }
   else if(!g_automation_enabled)
      return;
   if(g_daily_limit_reached)
     {
      g_automation_enabled = false;
      g_status = "Limite diário atingido · novas consultas e ordens suspensas";
      PanelSetAutomation(false);
      UpdatePanel();
      return;
     }
   if(g_execution_blocked || !g_history_confirmed)
     {
      g_status = "Execução bloqueada; verifique ordem/posição antes de reiniciar o EA";
      UpdatePanel();
      return;
     }
   if(g_execution_pending)
     {
      g_status = "Aguardando confirmação da transação do servidor; polling pausado";
      UpdatePanel();
      return;
     }
   if(g_analysis_in_progress)
     {
      g_status = "Consulta já está em andamento";
      UpdatePanel();
      return;
     }
   if(active_order)
     {
      g_status = (open_positions == 0 ? "Ordem pendente ativa no símbolo; polling pausado" :
                                        "Ordem ativa no símbolo; polling pausado");
      UpdatePanel();
      return;
     }
   if(open_positions > 1)
     {
      g_status = (g_position_feedback_enabled ? "Múltiplas posições no símbolo; feedback pausado" :
                  "Posição/ordem ativa; polling pausado");
      UpdatePanel();
      return;
     }
   if(open_positions == 1 && !review_mode)
     {
      g_status = "Posição/ordem ativa; polling pausado";
      UpdatePanel();
      return;
     }
   string volume_error;
   if(!ValidateConfiguredVolume(g_contracts, volume_error))
     {
      g_status = volume_error;
      UpdatePanel();
      return;
     }
   string entry_config_error;
   if(!IsValidEntryTypesMask(g_allowed_entry_types_mask))
      entry_config_error = "Selecione ao menos um tipo de ordem válido (MERCADO, LIMIT ou STOP)";
   else if(!ValidatePendingExpirationMinutes(g_pending_expiration_minutes, entry_config_error))
      entry_config_error = "Expiração de ordem pendente inválida (InpPendingOrderExpirationMinutes)";
   if(StringLen(entry_config_error) > 0)
     {
      g_status = entry_config_error;
      g_automation_enabled = false;
      PanelSetAutomation(false);
      UpdatePanel();
      return;
     }
   if(!ValidateSnapshotWindowHours(g_snapshot_window_hours, entry_config_error))
     {
      g_status = entry_config_error;
      g_automation_enabled = false;
      PanelSetAutomation(false);
      UpdatePanel();
      return;
     }

   if(InpUseFixture)
     {
      BuildFixtureAnalysis();
      UpdatePanel();
      return;
     }

   ulong review_identifier = 0;
   string review_direction = "";
   if(review_mode)
     {
      for(int i = PositionsTotal() - 1; i >= 0; i--)
        {
         ulong ticket = PositionGetTicket(i);
         if(ticket > 0 && PositionGetString(POSITION_SYMBOL) == g_symbol)
           {
            review_identifier = (ulong)PositionGetInteger(POSITION_IDENTIFIER);
            review_direction = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "BUY" : "SELL");
            break;
           }
        }
      if(review_identifier == 0)
        {
         g_status = "Posição para feedback não encontrada antes da captura";
         UpdatePanel();
         return;
        }
     }

   g_analysis_in_progress = true;
   ZeroMemory(g_analysis);
   g_status = (review_mode ? (manual ? "Feedback manual pendente · aguardando backend" : "Feedback de posição pendente · aguardando backend") :
               (manual ? "Análise manual pendente · aguardando backend" : "Consulta automática pendente"));
   UpdatePanel();
   string body;
   string build_error;
   if(!BuildMarketSnapshot(g_symbol, g_poll_interval_seconds, g_snapshot_window_hours, g_contracts,
                           g_risk_reward_preference, g_stop_distance_points, g_round_trip_cost_per_contract,
                           g_allowed_entry_types_mask,
                           g_last_request_id, body, build_error, review_mode, g_daily_realized_pnl, review_identifier))
     {
      ZeroMemory(g_analysis);
      g_analysis_in_progress = false;
      g_status = "Erro de captura: " + build_error;
      RecordEvent(manual ? "manual_capture_error" : "capture_error", g_last_request_id, build_error);
      UpdatePanel();
      return;
     }
   // Persist the complete request before HTTP, including for errors/no_signal.
   if(!RecordEvent("request_snapshot", g_last_request_id, body))
     {
      g_analysis_in_progress = false;
      UpdatePanel();
      return;
     }
   if(!RecordEvent(manual ? "manual_analysis_requested" : "snapshot_sent", g_last_request_id,
                    "POST snapshot M5/" + IntegerToString(g_snapshot_window_hours) +
                    "h; mode=" + (review_mode ? "position_feedback" : "entry") +
                    "; payload_chars=" + IntegerToString(StringLen(body))))
     {
      g_analysis_in_progress = false;
      UpdatePanel();
      return;
     }

    string response;
    string http_error;
    string http_diagnostic;
    int http_status;
    if(!PostMarketSnapshot(InpBackendUrl, InpHttpTimeoutMs, g_last_request_id, body,
                           response, http_status, http_diagnostic, http_error))
      {
       ZeroMemory(g_analysis);
       g_analysis_in_progress = false;
       g_status = "Erro do backend: " + http_error;
       RecordEvent(manual ? "manual_backend_error" : "backend_error", g_last_request_id,
                   http_error + "; " + http_diagnostic);
       UpdatePanel();
       return;
      }
    if(!RecordEvent(manual ? "manual_backend_response" : "backend_response", g_last_request_id,
                    "HTTP " + IntegerToString(http_status) + "; " + http_diagnostic + "; response=" + response))
     {
      g_analysis_in_progress = false;
      UpdatePanel();
      return;
     }

   string parse_error;
   double tick_size = SymbolInfoDouble(g_symbol, SYMBOL_TRADE_TICK_SIZE);
   if(!ParseAnalysisResponse(response, g_last_request_id, g_symbol, tick_size, g_analysis, parse_error,
                             review_mode, review_identifier, review_direction))
     {
      ZeroMemory(g_analysis);
      g_analysis_in_progress = false;
      g_status = "Erro de resposta: " + parse_error;
      RecordEvent(manual ? "manual_response_rejected" : "response_rejected", g_last_request_id, parse_error);
      UpdatePanel();
      return;
     }
   g_analysis_in_progress = false;
   if(g_analysis.actionable && !IsEntryTypeAllowedInMask(g_allowed_entry_types_mask, g_analysis.entry_type))
     {
      ZeroMemory(g_analysis);
      g_status = "Resposta rejeitada: tipo de entrada fora dos tipos permitidos na boleta";
      RecordEvent(manual ? "manual_response_rejected" : "response_rejected", g_last_request_id,
                  "decision.entry_type not in configured allowed_entry_types");
      UpdatePanel();
      return;
     }
   if(!g_analysis.actionable && !g_analysis.position_feedback)
     {
      g_status = (review_mode ? "Feedback sem saída · " : "Sem sinal · ") +
                 g_analysis.reason_code + ": " + g_analysis.reason;
      RecordEvent(manual ? "manual_no_signal" : "no_signal", g_last_request_id, g_analysis.sources_summary);
      UpdatePanel();
      return;
     }

   if(!RecordEvent("decision_payload", g_last_request_id, "request=" + body + "; response=" + response))
     {
      UpdatePanel();
      return;
     }

   if(g_analysis.position_feedback)
     {
      if(!review_mode || !HasPositionForSymbol(g_symbol))
        {
         ZeroMemory(g_analysis);
         g_status = "Posição revisada não está mais aberta; resultado de feedback descartado";
         UpdatePanel();
         return;
        }
      if(!g_analysis.close_position)
        {
         string hold_scenario = g_analysis.scenario;
         if(RecordEvent("position_feedback_hold", g_last_request_id,
                        "position_id=" + IntegerToString((long)review_identifier) + "; direction=" + review_direction))
            g_status = "Feedback: manter posição · " + hold_scenario;
         UpdatePanel();
         return;
        }
      if(manual)
        {
         g_status = "Feedback: sair recomendado · clique em FECHAR POSIÇÃO para confirmar";
         UpdatePanel();
         return;
        }
      ApplyReviewedPositionExit(false);
      return;
     }

   if(manual)
     {
      g_status = (g_analysis.entry_type == "MARKET"
                  ? "Recomendação pronta · revise os níveis e aplique para enviar ordem"
                  : "Ordem pendente recomendada · confira gatilho/SL/TP e clique em COLOCAR ORDEM PENDENTE");
      UpdatePanel();
      return;
     }
   if(HasPositionForSymbol(g_symbol) || HasActiveOrderForSymbol(g_symbol))
     {
      g_status = "Posição/ordem apareceu durante consulta; entrada descartada";
      RecordEvent("entry_skipped_position_open", g_last_request_id, "position guard");
      UpdatePanel();
      return;
     }
   ApplyCurrentAnalysis(false);
  }

int OnInit()
  {
   g_snapshot_window_hours = InpSnapshotWindowHours;
   if(MQLInfoInteger(MQL_TESTER))
     {
      if(MQLInfoInteger(MQL_OPTIMIZATION))
        {
         Print("Exportação de snapshot requer teste individual, sem otimização");
         return INIT_FAILED;
        }
      string tester_interval_error;
      if(!ValidatePollIntervalSeconds(InpPollingIntervalSeconds, tester_interval_error))
        {
         Print("Snapshot de teste: intervalo deve ser de 30 a 300 segundos");
         return INIT_FAILED;
        }
      string tester_symbol_error;
      if(!ResolveConfiguredSymbol(g_symbol, tester_symbol_error))
        {
         Print("Snapshot de teste: ", tester_symbol_error);
         return INIT_FAILED;
        }
      g_tester_snapshot_done = false;
      g_tester_last_attempt = 0;
      Print("Strategy Tester: somente exportação de snapshot; sem backend ou ordens");
      return INIT_SUCCEEDED;
     }
   Print("AssistedTradingEA iniciado: interface por abas sem rolagem; compilado em ",
         TimeToString(__DATETIME__, TIME_DATE|TIME_MINUTES|TIME_SECONDS));
   g_automation_enabled = false;
   g_execution_blocked = false;
   g_execution_pending = false;
   g_pending_order_ticket = 0;
   g_pending_deal_ticket = 0;
   g_contracts = InpInitialContracts;
   g_poll_interval_seconds = InpPollingIntervalSeconds;
   g_snapshot_window_hours = InpSnapshotWindowHours;
   g_risk_reward_preference = InpRiskRewardPreference;
   g_stop_distance_points = InpStopDistancePoints;
   g_round_trip_cost_per_contract = InpRoundTripCostPerContract;
   g_daily_loss_limit = InpDailyLossLimit;
   g_position_feedback_enabled = InpPositionFeedbackEnabled;
   g_allowed_entry_types_mask = ParseAllowedEntryTypesMask(InpAllowedEntryTypes);
   g_pending_expiration_minutes = InpPendingOrderExpirationMinutes;
   g_daily_pending_cancel_done = false;
   g_pending_is_close = false;
   g_close_position_identifier = 0;
   g_close_expected_direction = "";
   string symbol_error;
   if(!ResolveConfiguredSymbol(g_symbol, symbol_error))
      g_status = symbol_error;
   else
      g_status = "Automação desligada · aguardando ativação manual";
   if(StringLen(g_symbol) > 0 && HasActiveOrderForSymbol(g_symbol))
     {
      g_execution_blocked = true;
      g_status = "Ordem ativa detectada na inicialização; confira o estado antes de reiniciar automação";
     }
   string interval_init_error;
   if(!ValidatePollIntervalSeconds(g_poll_interval_seconds, interval_init_error))
      g_status = interval_init_error;
   string window_init_error;
   if(!ValidateSnapshotWindowHours(g_snapshot_window_hours, window_init_error))
      g_status = window_init_error;
   string entry_types_init_error;
   if(!IsValidEntryTypesMask(g_allowed_entry_types_mask))
      g_status = "InpAllowedEntryTypes inválido: use MARKET, LIMIT e/ou STOP separados por vírgula (ao menos 1)";
   else if(!ValidatePendingExpirationMinutes(g_pending_expiration_minutes, entry_types_init_error))
      g_status = entry_types_init_error;
   PanelCreate(g_contracts, g_poll_interval_seconds, g_snapshot_window_hours, g_automation_enabled,
                g_risk_reward_preference, g_stop_distance_points,
                g_round_trip_cost_per_contract, g_daily_loss_limit,
                g_position_feedback_enabled, g_allowed_entry_types_mask);
    string daily_name = DailyBlockGlobalName();
    bool state_exists = GlobalVariableCheck(daily_name);
    bool state_partial = GlobalVariableCheck(daily_name + "_base") || GlobalVariableCheck(daily_name + "_block");
    g_history_confirmed = state_exists;
    if(!state_exists && state_partial)
      {
       g_execution_blocked = true;
       g_status = "Estado diário incompleto; execução bloqueada para conferência";
      }
    else if(!state_exists)
      {
       bool legacy_state_found;
       string migration_error;
       if(!MigrateLegacyDailyState(TradingDayStart(), legacy_state_found, migration_error))
         {
          g_execution_blocked = true;
          g_history_confirmed = legacy_state_found;
          g_status = migration_error;
         }
       else if(legacy_state_found)
          g_history_confirmed = true;
      }
   UpdateDailyRisk();
   UpdatePanel();
   if(!EventSetTimer(g_poll_interval_seconds < 30 ? 30 : (g_poll_interval_seconds > 300 ? 300 : g_poll_interval_seconds)))
     {
      g_status = "Não foi possível iniciar o timer";
      UpdatePanel();
      return INIT_FAILED;
     }
   if(AUTO_START_ENABLED && !g_daily_limit_reached)
     {
      string enable_error;
      if(CanEnableAutomation(enable_error))
        {
         g_automation_enabled = true;
         g_status = "Automação ativa · primeira consulta no próximo intervalo";
        }
      else
         g_status = "Automação inicial bloqueada: " + enable_error;
      UpdatePanel();
     }
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   if(!MQLInfoInteger(MQL_TESTER))
     {
      EventKillTimer();
      PanelRemove();
     }
   ReleaseMarketIndicatorHandles();
  }

void OnTick()
  {
   if(MQLInfoInteger(MQL_TESTER))
     {
      ExportTesterSnapshot();
      return;
     }
   // A coleta e o polling ocorrem somente pelo timer, nunca a cada tick.
  }

void OnTimer()
  {
   if(MQLInfoInteger(MQL_TESTER))
      return;
   UpdateDailyRisk();
   if(InpUseFixture)
     {
      BuildFixtureAnalysis();
      UpdatePanel();
      return;
     }
   if(g_automation_enabled)
      RunAnalysis(false);
   UpdatePanel();
  }

void OnChartEvent(const int id, const long &lparam, const double &dparam, const string &sparam)
  {
   if(MQLInfoInteger(MQL_TESTER))
      return;
   if(PanelHandleNavigationEvent(id, lparam, dparam, sparam))
     {
      if(g_panel_action_message != "")
        {
         g_status = g_panel_action_message;
         g_panel_action_message = "";
         UpdatePanel();
        }
      return;
     }
   if(id == CHARTEVENT_OBJECT_CLICK && sparam == "ATEA_CONFIRM_HISTORY")
      {
       ObjectSetInteger(0, sparam, OBJPROP_STATE, false);
       string name = DailyBlockGlobalName();
       string history_error;
       datetime day = TradingDayStart();
       history_error = "";
       if(g_execution_blocked)
          history_error = "estado local bloqueado; reinicie somente após conferir a trava";
       else if(g_history_confirmed)
          history_error = "histórico já foi confirmado nesta instância";
       else if(GlobalVariableCheck(name) || GlobalVariableCheck(name + "_base") ||
               GlobalVariableCheck(name + "_block"))
          history_error = "estado diário já existe ou está incompleto";
       else if(StringLen(g_symbol) == 0)
          history_error = "símbolo negociável indisponível";
       else if(HasPositionForSymbol(g_symbol) || HasActiveOrderForSymbol(g_symbol))
          history_error = "existe posição ou ordem ativa no símbolo";
       else if(day <= 0)
          history_error = "horário do servidor indisponível";
       else if(!CalculateDailyPnl(g_symbol, InpMagicNumber, g_daily_realized_pnl,
                                  g_daily_floating_pnl, g_daily_total_pnl, history_error))
         {
          if(StringLen(history_error) == 0)
             history_error = "histórico necessário indisponível";
         }
       if(StringLen(history_error) > 0)
         {
          g_status = "Confirmação bloqueada: " + history_error;
          UpdatePanel();
          return;
         }
      if(!PersistDailyBlock(day))
        {
         g_execution_blocked = true;
         g_status = "Falha ao persistir confirmação do histórico";
         UpdatePanel();
         return;
        }
       g_history_confirmed = true;
       UpdateDailyRisk();
       if(g_execution_blocked)
          g_status = "Histórico confirmado, mas execução bloqueada: confira o estado diário";
       else if(g_daily_limit_reached)
          g_status = "Histórico confirmado, mas o limite diário está atingido";
       else if(AUTO_START_ENABLED)
         {
          string enable_error;
          if(CanEnableAutomation(enable_error))
            {
             g_automation_enabled = true;
             g_status = "Histórico confirmado · automação ativa";
            }
          else
             g_status = "Histórico confirmado · automação não ativada: " + enable_error;
         }
       else
          g_status = "Histórico confirmado · automação desligada";
      UpdatePanel();
      return;
     }
   double requested_volume = g_contracts;
   int requested_interval = g_poll_interval_seconds;
   int requested_window_hours = g_snapshot_window_hours;
   string requested_risk_reward = g_risk_reward_preference;
   double requested_stop_distance = g_stop_distance_points;
   double requested_cost = g_round_trip_cost_per_contract;
   double requested_daily_loss = g_daily_loss_limit;
   bool was_enabled = g_automation_enabled;
   bool requested_feedback = g_position_feedback_enabled;
   int requested_entry_types_mask = g_allowed_entry_types_mask;
   bool entry_types_min_blocked = false;
   bool manual_analysis_requested = false;
   bool manual_apply_requested = false;
   if(!PanelHandleChartEvent(id, sparam, g_automation_enabled, requested_volume, requested_interval,
                             requested_window_hours, requested_risk_reward, requested_stop_distance,
                             requested_cost, requested_daily_loss, requested_feedback,
                             requested_entry_types_mask, entry_types_min_blocked,
                             manual_analysis_requested, manual_apply_requested))
      return;
   if(entry_types_min_blocked)
     {
      bool logged_min_block = RecordEvent("entry_types_change_rejected", g_last_request_id, "minimum_one_type_required");
      if(logged_min_block && !g_execution_blocked)
         g_status = "Pelo menos um tipo de ordem deve permanecer habilitado";
      UpdatePanel();
      return;
     }
   if(id == CHARTEVENT_OBJECT_CLICK &&
      (sparam == "ATEA_ENTRY_MARKET" || sparam == "ATEA_ENTRY_LIMIT" || sparam == "ATEA_ENTRY_STOP"))
     {
      if(requested_entry_types_mask != g_allowed_entry_types_mask &&
         IsValidEntryTypesMask(requested_entry_types_mask))
        {
         g_allowed_entry_types_mask = requested_entry_types_mask;
         PanelSetEntryTypes(g_allowed_entry_types_mask);
         InvalidateAnalysisForChangedSettings();
         if(RecordEvent("entry_types_changed", g_last_request_id,
                        "allowed_entry_types=" + EntryTypesMaskCsv(g_allowed_entry_types_mask)) &&
            !g_execution_blocked)
            g_status = "Tipos de ordem permitidos atualizados · solicite nova análise";
        }
      UpdatePanel();
      return;
     }
   if(manual_analysis_requested)
     {
      if(g_automation_enabled)
        {
         g_status = "Análise manual indisponível com automação ligada";
         UpdatePanel();
         return;
        }
      if((HasPositionForSymbol(g_symbol) || HasActiveOrderForSymbol(g_symbol)) && !g_position_feedback_enabled)
        {
         g_status = "Análise manual indisponível enquanto houver posição ou ordem ativa";
         UpdatePanel();
         return;
        }
      RunAnalysis(true);
      return;
     }
   if(manual_apply_requested)
     {
      if(g_analysis.valid && g_analysis.position_feedback)
         ApplyReviewedPositionExit(true);
      else
         ApplyCurrentAnalysis(true);
      return;
     }
   if(id == CHARTEVENT_OBJECT_CLICK && sparam == "ATEA_POSITION_FEEDBACK" &&
      requested_feedback != g_position_feedback_enabled)
     {
      g_position_feedback_enabled = requested_feedback;
      PanelSetPositionFeedback(g_position_feedback_enabled);
      InvalidateAnalysisForChangedSettings();
      if(RecordEvent("position_feedback_changed", g_last_request_id,
                     "enabled=" + (g_position_feedback_enabled ? "true" : "false")))
         g_status = (g_position_feedback_enabled
                     ? "Feedback de posição ligado · revisa posição aberta sem abrir novas entradas"
                     : "Feedback de posição desligado · polling pausa com posição aberta");
      UpdatePanel();
      return;
     }
   bool risk_setting_changed = (id == CHARTEVENT_OBJECT_ENDEDIT &&
                                (sparam == "ATEA_RR" || sparam == "ATEA_STOP_LOSS" ||
                                  sparam == "ATEA_ROUND_TRIP_COST" ||
                                 sparam == "ATEA_DAILY_LOSS"));
   if(risk_setting_changed)
     {
      bool risk_values_changed = (requested_risk_reward != g_risk_reward_preference ||
                                  requested_stop_distance != g_stop_distance_points ||
                                  requested_cost != g_round_trip_cost_per_contract ||
                                  requested_daily_loss != g_daily_loss_limit);
      if(risk_values_changed)
         InvalidateAnalysisForChangedSettings();
      g_risk_reward_preference = requested_risk_reward;
      g_stop_distance_points = requested_stop_distance;
      g_round_trip_cost_per_contract = requested_cost;
      g_daily_loss_limit = requested_daily_loss;
      string risk_error;
      if(!ValidateRiskPreferences(risk_error))
        {
         g_automation_enabled = false;
         g_status = "Preferência inválida: " + risk_error;
         PanelSetAutomation(false);
        }
      else
        {
         g_status = (risk_values_changed ? "Risco atualizado · solicite nova análise" :
                     "Preferências de risco conferidas");
         RecordEvent("risk_preferences_changed", g_last_request_id,
                     "rr=" + g_risk_reward_preference + "; stop_distance_points=" + DoubleToString(g_stop_distance_points, 2) +
                     "; round_trip_cost=" + DoubleToString(g_round_trip_cost_per_contract, 2) +
                     "; daily_loss=" + DoubleToString(g_daily_loss_limit, 2));
        }
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && sparam == "ATEA_VOLUME")
     {
      bool volume_changed = (requested_volume != g_contracts);
      if(volume_changed)
         InvalidateAnalysisForChangedSettings();
      g_contracts = requested_volume;
      string volume_error;
      if(sparam == "ATEA_VOLUME" && !ValidateConfiguredVolume(g_contracts, volume_error))
        {
         g_automation_enabled = false;
         PanelSetAutomation(false);
         g_status = volume_error;
        }
      else if(sparam == "ATEA_VOLUME")
        {
         g_status = "Quantidade atualizada para " + DoubleToString(g_contracts, 2) +
                    (volume_changed ? " · solicite nova análise" : "");
         RecordEvent("volume_changed", g_last_request_id, DoubleToString(g_contracts, 4));
        }
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && sparam == "ATEA_INTERVAL")
     {
      g_poll_interval_seconds = requested_interval;
      string interval_error;
      if(!ValidatePollIntervalSeconds(g_poll_interval_seconds, interval_error))
        {
         g_status = interval_error;
         g_automation_enabled = false;
         PanelSetAutomation(false);
        }
      else
        {
         EventKillTimer();
         if(!EventSetTimer(g_poll_interval_seconds))
           {
            g_poll_interval_seconds = 60;
            EventSetTimer(g_poll_interval_seconds);
            g_status = "Falha ao reposicionar o timer de polling; intervalo revertido para 60 s";
           }
         else
            g_status = "Intervalo de polling definido para " + IntegerToString(g_poll_interval_seconds) + " segundo(s)";
         RecordEvent("poll_interval_changed", "", "interval_seconds=" + IntegerToString(g_poll_interval_seconds));
        }
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && sparam == "ATEA_WINDOW_HOURS")
     {
      string raw_window_text = ObjectGetString(0, PanelFullName("WINDOW_HOURS"), OBJPROP_TEXT);
      string window_error;
      if(!ValidateSnapshotWindowHours(requested_window_hours, window_error))
        {
         InvalidateAnalysisForChangedSettings();
         PanelSetText("WINDOW_HOURS", IntegerToString(g_snapshot_window_hours));
         g_automation_enabled = false;
         PanelSetAutomation(false);
         RecordEvent("window_hours_change_rejected", g_last_request_id,
                     "input=" + raw_window_text + "; kept_hours=" + IntegerToString(g_snapshot_window_hours));
         g_status = "Janela de candles inválida: use inteiro de 24 a 168 horas (mantido " +
                    IntegerToString(g_snapshot_window_hours) + " h; automação desligada)";
         UpdatePanel();
         return;
        }
      if(requested_window_hours != g_snapshot_window_hours)
        {
         g_snapshot_window_hours = requested_window_hours;
         InvalidateAnalysisForChangedSettings();
         RecordEvent("window_hours_changed", g_last_request_id,
                     "window_hours=" + IntegerToString(g_snapshot_window_hours));
         g_status = "Janela de candles definida para " + IntegerToString(g_snapshot_window_hours) +
                    (g_automation_enabled ? " h · automação usa a nova janela" : " h · solicite nova análise");
        }
      else
         g_status = "Janela de candles conferida: " + IntegerToString(g_snapshot_window_hours) + " h";
      UpdatePanel();
      return;
     }
   if(g_automation_enabled && !was_enabled)
     {
      // Re-read the history and day immediately before establishing a new
      // baseline; the last timer calculation may no longer be current.
      bool limit_was_visible = g_daily_limit_reached;
      UpdateDailyRisk();
      if(g_execution_blocked)
        {
         g_automation_enabled = false;
         PanelSetAutomation(false);
         UpdatePanel();
         return;
        }
      if(g_daily_limit_reached && !limit_was_visible)
        {
         g_automation_enabled = false;
         g_status = "Limite diário atingido; confira o resultado antes de reativar";
         PanelSetAutomation(false);
         UpdatePanel();
         return;
        }
      g_automation_enabled = true;
      string enable_error;
      if(!CanEnableAutomation(enable_error))
        {
         g_automation_enabled = false;
         g_status = "Automação não ativada: " + enable_error;
         PanelSetAutomation(false);
        }
      else
        {
         if(g_daily_limit_reached)
           {
            g_daily_baseline = g_daily_total_pnl;
            g_daily_limit_reached = false;
            g_daily_pending_cancel_done = false;
            if(!PersistDailyBlock(g_daily_trade_day))
              {
               g_execution_blocked = true;
               g_automation_enabled = false;
               g_status = "Falha ao persistir reativação diária";
               PanelSetAutomation(false);
               UpdatePanel();
               return;
              }
           }
         g_status = "Automação ativa · primeira consulta no próximo intervalo";
         RecordEvent("automation_enabled", "", "interval_seconds=" + IntegerToString(g_poll_interval_seconds));
        }
     }
   else if(!g_automation_enabled && was_enabled)
     {
      g_status = "Automação desligada manualmente";
      RecordEvent("automation_disabled", "", "manual toggle");
     }
   UpdatePanel();
  }

void OnTradeTransaction(const MqlTradeTransaction &transaction, const MqlTradeRequest &request,
                         const MqlTradeResult &result)
  {
   if(MQLInfoInteger(MQL_TESTER))
      return;
   if(transaction.symbol != g_symbol)
      return;
   string detail = StringFormat("type=%d; order=%I64u; deal=%I64u; position=%I64u; retcode=%u; comment=%s",
                                transaction.type, transaction.order, transaction.deal,
                                transaction.position, result.retcode, result.comment);
   if(transaction.type == TRADE_TRANSACTION_DEAL_ADD && transaction.deal > 0 && HistoryDealSelect(transaction.deal))
     {
      detail += StringFormat("; deal_entry=%d; deal_type=%d; volume=%s; price=%s; profit=%s; commission=%s; swap=%s; magic=%I64u",
                             (int)HistoryDealGetInteger(transaction.deal, DEAL_ENTRY),
                             (int)HistoryDealGetInteger(transaction.deal, DEAL_TYPE),
                             DoubleToString(HistoryDealGetDouble(transaction.deal, DEAL_VOLUME), 4),
                             DoubleToString(HistoryDealGetDouble(transaction.deal, DEAL_PRICE), (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                             DoubleToString(HistoryDealGetDouble(transaction.deal, DEAL_PROFIT), 2),
                             DoubleToString(HistoryDealGetDouble(transaction.deal, DEAL_COMMISSION), 2),
                             DoubleToString(HistoryDealGetDouble(transaction.deal, DEAL_SWAP), 2),
                             (ulong)HistoryDealGetInteger(transaction.deal, DEAL_MAGIC));
     }
   string transaction_request_id = (g_execution_pending && !g_pending_is_close ? g_analysis.request_id : g_last_request_id);
   bool transaction_logged = RecordEvent("trade_transaction", transaction_request_id, detail);
   if(g_execution_pending && g_pending_is_close)
     {
      bool close_position_gone = !SelectPositionByIdentifier(g_symbol, g_close_position_identifier);
      bool close_deal_seen = false;
      if(!close_position_gone && transaction.type == TRADE_TRANSACTION_DEAL_ADD && transaction.deal > 0 &&
         HistoryDealSelect(transaction.deal))
        {
         ulong deal_position_id = (ulong)HistoryDealGetInteger(transaction.deal, DEAL_POSITION_ID);
         long deal_entry = HistoryDealGetInteger(transaction.deal, DEAL_ENTRY);
         if(HistoryDealGetString(transaction.deal, DEAL_SYMBOL) == g_symbol &&
            deal_position_id == g_close_position_identifier &&
            (deal_entry == DEAL_ENTRY_OUT || deal_entry == DEAL_ENTRY_OUT_BY))
            close_deal_seen = true;
        }
      if(close_position_gone || close_deal_seen)
        {
         ulong closed_identifier = g_close_position_identifier;
         double remaining_volume = 0.0;
         if(!close_position_gone && SelectPositionByIdentifier(g_symbol, g_close_position_identifier))
            remaining_volume = PositionGetDouble(POSITION_VOLUME);
         g_execution_pending = false;
         g_pending_is_close = false;
         g_close_position_identifier = 0;
         g_close_expected_direction = "";
         g_manual_execution_pending = false;
         g_pending_order_ticket = 0;
         g_pending_deal_ticket = 0;
         ReleaseExecutionLock(g_execution_lock_name, g_execution_lock_token);
         g_execution_lock_name = "";
         g_execution_lock_token = 0.0;
         ZeroMemory(g_analysis);
         RecordEvent(close_position_gone ? "position_close_confirmed" : "position_close_partial",
                     transaction_request_id,
                     StringFormat("position_id=%I64u; remaining_volume=%s",
                                  closed_identifier, DoubleToString(remaining_volume, 4)));
         if(!g_execution_blocked)
            g_status = (close_position_gone ? "Posição encerrada por feedback de posição · polling de entrada segue as travas" :
                        StringFormat("Saída parcial confirmada · restam %s contratos com SL/TP atuais", DoubleToString(remaining_volume, 2)));
        }
      UpdatePanel();
      return;
     }
   bool was_pending_execution = g_execution_pending;
   bool matching_transaction = ((g_pending_order_ticket > 0 && transaction.order == g_pending_order_ticket) ||
                                (g_pending_deal_ticket > 0 && transaction.deal == g_pending_deal_ticket) ||
                                (g_pending_order_ticket == 0 && g_pending_deal_ticket == 0 && transaction.type == TRADE_TRANSACTION_DEAL_ADD));
   if(g_execution_pending && (matching_transaction || HasPositionForSymbol(g_symbol)) && PositionSelect(g_symbol))
     {
      double actual_sl = PositionGetDouble(POSITION_SL);
      double actual_tp = PositionGetDouble(POSITION_TP);
      double tolerance = SymbolInfoDouble(g_symbol, SYMBOL_TRADE_TICK_SIZE);
      bool protected_position = (actual_sl > 0 && actual_tp > 0 && tolerance > 0 &&
                                 MathAbs(actual_sl - g_analysis.execution_sl) <= tolerance &&
                                 MathAbs(actual_tp - g_analysis.execution_tp) <= tolerance);
      g_execution_pending = false;
      g_pending_is_close = false;
      g_pending_order_ticket = 0;
      g_pending_deal_ticket = 0;
      if(!protected_position)
        {
         g_execution_blocked = true;
         g_status = "ERRO: posição aberta sem SL/TP confirmados; automação bloqueada";
         RecordEvent("protection_missing", g_last_request_id,
                     StringFormat("position_sl=%s; position_tp=%s; expected_sl=%s; expected_tp=%s",
                                  DoubleToString(actual_sl, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                  DoubleToString(actual_tp, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                  DoubleToString(g_analysis.execution_sl, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS)),
                                  DoubleToString(g_analysis.execution_tp, (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS))));
         if(g_manual_execution_pending)
            RecordEvent("manual_order_ambiguous", g_last_request_id, "ordem sem proteção SL/TP confirmada na posição");
        }
      else
        {
         ReleaseExecutionLock(g_execution_lock_name, g_execution_lock_token);
         g_execution_lock_name = "";
         g_execution_lock_token = 0.0;
         if(transaction_logged)
            g_status = "Execução confirmada com SL/TP ativos";
         if(g_manual_execution_pending)
            RecordEvent("manual_order_confirmed", g_last_request_id,
                        "posição e proteções SL/TP confirmadas após transação");
        }
      g_manual_execution_pending = false;
     }
   // Positions opened later by a resting pending order are checked independently
   // of g_analysis (whose recommendation expired long before the trigger).
   if(!was_pending_execution && !g_execution_blocked)
     {
      if(transaction.type == TRADE_TRANSACTION_DEAL_ADD && transaction.deal > 0 &&
         HistoryDealSelect(transaction.deal) &&
         HistoryDealGetString(transaction.deal, DEAL_SYMBOL) == g_symbol &&
         (ulong)HistoryDealGetInteger(transaction.deal, DEAL_MAGIC) == (ulong)InpMagicNumber &&
         HistoryDealGetInteger(transaction.deal, DEAL_ENTRY) == DEAL_ENTRY_IN)
        {
         ulong deal_position_id = (ulong)HistoryDealGetInteger(transaction.deal, DEAL_POSITION_ID);
         ulong deal_order_ticket = (ulong)HistoryDealGetInteger(transaction.deal, DEAL_ORDER);
         double expected_sl = 0.0, expected_tp = 0.0;
         bool has_order_levels = false;
         if(HistoryOrderSelect(deal_order_ticket))
           {
            expected_sl = HistoryOrderGetDouble(deal_order_ticket, ORDER_SL);
            expected_tp = HistoryOrderGetDouble(deal_order_ticket, ORDER_TP);
            has_order_levels = (expected_sl >= 0.0 && expected_tp >= 0.0);
           }
         double tolerance = SymbolInfoDouble(g_symbol, SYMBOL_TRADE_TICK_SIZE);
         bool position_checked = false;
         bool protected_ok = false;
         for(int p = PositionsTotal() - 1; p >= 0; p--)
           {
            ulong pticket = PositionGetTicket(p);
            if(pticket == 0 || PositionGetString(POSITION_SYMBOL) != g_symbol ||
               (ulong)PositionGetInteger(POSITION_IDENTIFIER) != deal_position_id)
               continue;
            position_checked = true;
            double psl = PositionGetDouble(POSITION_SL);
            double ptp = PositionGetDouble(POSITION_TP);
            protected_ok = (psl > 0.0 && ptp > 0.0 && tolerance > 0);
            if(protected_ok && has_order_levels && expected_sl > 0.0 && expected_tp > 0.0)
               protected_ok = (MathAbs(psl - expected_sl) <= tolerance &&
                               MathAbs(ptp - expected_tp) <= tolerance);
            break;
           }
         if(position_checked && !protected_ok)
           {
            g_execution_blocked = true;
            g_automation_enabled = false;
            PanelSetAutomation(false);
            RecordEvent("protection_missing", g_last_request_id, "ordem pendente disparou sem SL/TP conferidos");
            g_status = "ERRO: posição de ordem pendente sem SL/TP confirmados; automação bloqueada";
           }
         else if(position_checked && protected_ok)
           {
            RecordEvent("pending_order_filled", g_last_request_id,
                        StringFormat("position_id=%I64u; deal=%I64u", deal_position_id, transaction.deal));
            if(!g_execution_blocked)
               g_status = "Ordem pendente acionada · posição aberta com SL/TP confirmados";
           }
        }
      if(transaction.type == TRADE_TRANSACTION_ORDER_DELETE && transaction.order > 0 &&
         !HasPositionForSymbol(g_symbol) && !HasActiveOrderForSymbol(g_symbol) &&
         HistoryOrderSelect(transaction.order) &&
         (ulong)HistoryOrderGetInteger(transaction.order, ORDER_MAGIC) == (ulong)InpMagicNumber &&
         IsPendingOrderType(HistoryOrderGetInteger(transaction.order, ORDER_TYPE)))
        {
         long order_state = HistoryOrderGetInteger(transaction.order, ORDER_STATE);
         if(order_state == ORDER_STATE_EXPIRED || order_state == ORDER_STATE_CANCELED)
            g_status = (order_state == ORDER_STATE_EXPIRED
                        ? "Ordem pendente expirada no broker · polling segue as travas"
                        : "Ordem pendente cancelada · polling segue as travas");
        }
     }
   string protection_detail;
   if(!g_execution_blocked && ManagedPositionProtectionMissing(g_symbol, InpMagicNumber, protection_detail))
     {
      g_execution_blocked = true;
      g_automation_enabled = false;
      PanelSetAutomation(false);
      RecordEvent("protection_missing", g_last_request_id, protection_detail);
      g_status = "ERRO: posição gerenciada sem SL/TP válidos; automação bloqueada";
     }
   if(transaction_logged && !g_execution_blocked && !HasPositionForSymbol(g_symbol) &&
      !HasActiveOrderForSymbol(g_symbol) && g_automation_enabled &&
      transaction.type != TRADE_TRANSACTION_ORDER_DELETE)
      g_status = "Posição encerrada · polling será retomado no próximo intervalo";
   UpdatePanel();
  }
