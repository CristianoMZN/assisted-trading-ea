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
input int InpPollingIntervalMinutes = 1; // Intervalo da análise (minutos)
input int InpSnapshotWindowHours = 24; // Histórico M5 enviado (horas; 24 a 168)
input int InpHttpTimeoutMs = 3000; // Timeout da API (ms)
input double InpMaxLossPerTrade = 0.0; // Perda máxima por operação (moeda da conta)
input string InpRiskRewardPreference = "1:2"; // RR geométrico (1:2 ou 1:3)
input double InpMaxStopPoints = 0.0; // Stop máximo (pontos MT5, não ticks)
input double InpRoundTripCostPerContract = 0.0; // Custo ida + volta/contrato (moeda da conta)
input double InpDailyLossLimit = 0.0; // Limite de perda diária (moeda da conta)
input double InpInitialContracts = 1.0; // Quantidade inicial de contratos
input ulong InpMagicNumber = 72511025; // Magic ID deste EA
input int InpDeviationPoints = 10; // Desvio máximo (pontos MT5)
input bool InpUseFixture = false; // Usar fixture (somente teste)
input bool InpFixtureNoSignal = false; // Fixture retorna sem sinal
input string InpLogFileName = "AssistedTradingEA.jsonl"; // Arquivo de auditoria

bool ValidateSnapshotWindowHours(const int hours, string &error)
  {
   if(hours >= 24 && hours <= 168)
      return true;
   error = "Janela M5 deve ficar entre 24 e 168 horas";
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
