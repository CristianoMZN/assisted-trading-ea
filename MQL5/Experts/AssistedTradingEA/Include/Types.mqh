#ifndef ASSISTED_TRADING_TYPES_MQH
#define ASSISTED_TRADING_TYPES_MQH

struct AnalysisData
  {
   bool valid;
   bool actionable;
   bool fixture;
   string request_id;
   string symbol;
   string direction;
   string risk_reward;
   string reason_code;
   string reason;
   string scenario;
   string confidence;
   double reference_price;
   // Effective levels derived from the live quote at execution time; the
   // backend no longer sends stop_loss/take_profit (contract 1.5).
   double execution_entry;
   double execution_sl;
   double execution_tp;
   datetime created_at;
   datetime expires_at;
   string sources_summary;
  };

#endif
