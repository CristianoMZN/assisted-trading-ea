#ifndef ASSISTED_TRADING_CONFIG_MQH
#define ASSISTED_TRADING_CONFIG_MQH

enum ENUM_LOGICAL_INSTRUMENT
  {
   LOGICAL_WIN = 0,
   LOGICAL_WDO = 1
  };

input ENUM_LOGICAL_INSTRUMENT InpLogicalInstrument = LOGICAL_WDO; // Ativo lógico (WIN/WDO)
input string InpBrokerSymbol = ""; // Símbolo do broker (vazio = gráfico)
input string InpBackendUrl = "http://127.0.0.1:9000/v1/analyze"; // URL da API FastAPI
input int InpPollingIntervalSeconds = 60; // Intervalo da análise automática (segundos; 30 a 300)
input int InpSnapshotWindowHours = 24; // Janela M5 inicial em horas (24 a 168); editável em Configurações
input int InpHttpTimeoutMs = 30000; // Timeout da API (ms)
input string InpRiskRewardPreference = "1:2"; // RR geométrico (1:2 ou 1:3)
input double InpStopDistancePoints = 10.0; // Stop Loss (pontos de mercado; 1 ponto = 1.0 unidade de preço)
input double InpRoundTripCostPerContract = 6.0; // Custo ida + volta/contrato (moeda da conta)
input double InpDailyLossLimit = 15.0; // Limite diário (pontos-contrato de mercado)
input double InpInitialContracts = 1.0; // Quantidade inicial de contratos
input ulong InpMagicNumber = 72511025; // Magic ID deste EA
input int InpDeviationPoints = 10; // Desvio máximo (pontos MT5)
input bool InpUseFixture = false; // Usar fixture (somente teste)
input bool InpFixtureNoSignal = false; // Fixture retorna sem sinal
input string InpLogFileName = "AssistedTradingEA.jsonl"; // Arquivo de auditoria
input bool InpDedicatedBoletaWindow = false; // Janela hospedeira exibe só a boleta (oculta candles do host)
input bool InpPositionFeedbackEnabled = false; // Feedback de posição: revisar posição aberta (ajustável em Configurações)
input string InpAllowedEntryTypes = "MARKET"; // Tipos permitidos na entrada: MARKET, LIMIT, STOP separados por vírgula (ajustável em Configurações)
input int InpPendingOrderExpirationMinutes = 15; // Expiração de ordens pendentes no servidor do broker (1 a 240 minutos)

#define ENTRY_TYPE_MASK_MARKET 1
#define ENTRY_TYPE_MASK_LIMIT  2
#define ENTRY_TYPE_MASK_STOP   4
#define ENTRY_TYPE_MASK_ALL    7

bool IsValidEntryTypesMask(const int mask)
  {
   return (mask >= 1 && mask <= ENTRY_TYPE_MASK_ALL);
  }

bool IsEntryTypeAllowedInMask(const int mask, const string entry_type)
  {
   if(entry_type == "MARKET")
      return ((mask & ENTRY_TYPE_MASK_MARKET) == ENTRY_TYPE_MASK_MARKET);
   if(entry_type == "LIMIT")
      return ((mask & ENTRY_TYPE_MASK_LIMIT) == ENTRY_TYPE_MASK_LIMIT);
   if(entry_type == "STOP")
      return ((mask & ENTRY_TYPE_MASK_STOP) == ENTRY_TYPE_MASK_STOP);
   return false;
  }

// Parses comma-separated MARKET, LIMIT, STOP (case-insensitive, spaces allowed).
// Duplicates and order are idempotent for the bitmask; empty input or unknown
// tokens return 0 (invalid mask, never a silent fallback to MARKET).
int ParseAllowedEntryTypesMask(const string text)
  {
   string normalized = text;
   StringToUpper(normalized);
   string parts[];
   ushort sep = StringGetCharacter(",", 0);
   int count = StringSplit(normalized, sep, parts);
   if(count <= 0)
      return 0;
   int mask = 0;
   for(int i = 0; i < count; i++)
     {
      string token = parts[i];
      StringTrimLeft(token);
      StringTrimRight(token);
      if(StringLen(token) == 0)
         return 0;
      if(token == "MARKET")
         mask |= ENTRY_TYPE_MASK_MARKET;
      else if(token == "LIMIT")
         mask |= ENTRY_TYPE_MASK_LIMIT;
      else if(token == "STOP")
         mask |= ENTRY_TYPE_MASK_STOP;
      else
         return 0;
     }
   return mask;
  }

string EntryTypesMaskCsv(const int mask)
  {
   string csv = "";
   if((mask & ENTRY_TYPE_MASK_MARKET) == ENTRY_TYPE_MASK_MARKET)
      csv += "MARKET";
   if((mask & ENTRY_TYPE_MASK_LIMIT) == ENTRY_TYPE_MASK_LIMIT)
      csv += (StringLen(csv) > 0 ? ",LIMIT" : "LIMIT");
   if((mask & ENTRY_TYPE_MASK_STOP) == ENTRY_TYPE_MASK_STOP)
      csv += (StringLen(csv) > 0 ? ",STOP" : "STOP");
   return csv;
  }

string AllowedEntryTypesJson(const int mask)
  {
   string csv = EntryTypesMaskCsv(mask);
   string parts[];
   ushort sep = StringGetCharacter(",", 0);
   int count = (StringLen(csv) > 0 ? StringSplit(csv, sep, parts) : 0);
   string json = "[";
   for(int i = 0; i < count; i++)
     {
      if(i > 0)
         json += ",";
      json += "\"" + parts[i] + "\"";
     }
   return json + "]";
  }

bool ValidatePendingExpirationMinutes(const int minutes, string &error)
  {
   if(minutes >= 1 && minutes <= 240)
      return true;
   error = "Expiração de ordem pendente (InpPendingOrderExpirationMinutes) deve ser de 1 a 240 minutos";
   return false;
  }

bool ValidateSnapshotWindowHours(const int hours, string &error)
  {
   if(hours >= 24 && hours <= 168)
      return true;
   error = "Janela M5 deve ficar entre 24 e 168 horas";
   return false;
  }

bool ValidatePollIntervalSeconds(const int seconds, string &error)
  {
   if(seconds >= 30 && seconds <= 300)
      return true;
   error = "Intervalo de polling deve ser de 30 a 300 segundos";
   return false;
  }

string LogicalSymbolName()
  {
   return (InpLogicalInstrument == LOGICAL_WIN ? "WIN" : "WDO");
  }

string ConfiguredSymbol()
  {
   if(StringLen(InpBrokerSymbol) > 0)
      return InpBrokerSymbol;
   return _Symbol;
  }

bool ReadSymbolVolumeLimits(const string symbol, double &minimum, double &maximum,
                            double &step, string &error)
  {
   minimum = 0.0;
   maximum = 0.0;
   step = 0.0;
   error = "";
   if(StringLen(symbol) == 0)
     {
      error = "Nome do símbolo negociável está vazio";
      return false;
     }
   ResetLastError();
   if(!SymbolSelect(symbol, true))
     {
      int select_error = GetLastError();
      error = StringFormat("Símbolo negociável '%s' indisponível no MT5 (SymbolSelect, erro %d)",
                           symbol, select_error);
      return false;
     }

   ResetLastError();
   bool minimum_read = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN, minimum);
   bool maximum_read = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX, maximum);
   bool step_read = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP, step);
   int read_error = GetLastError();
   if(!minimum_read || !maximum_read || !step_read ||
      !MathIsValidNumber(minimum) || !MathIsValidNumber(maximum) || !MathIsValidNumber(step) ||
      minimum <= 0.0 || maximum < minimum || step <= 0.0)
     {
      error = StringFormat("Não foi possível obter limites de quantidade válidos para %s (erro MT5 %d)",
                           symbol, read_error);
      return false;
     }
   return true;
  }

#endif
