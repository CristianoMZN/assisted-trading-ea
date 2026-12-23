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
   string entry_type;
   double entry_price;
   string risk_reward;
   string reason_code;
   string reason;
   string scenario;
   string confidence;
   double reference_price;
   // MARKET: derived from the live quote at send time. LIMIT/STOP: order_price
   // (trigger) and SL/TP derived from it and submitted on the pending order.
   // The backend never sends stop_loss/take_profit (contract 1.5).
   double execution_entry;
   double execution_sl;
   double execution_tp;
   datetime created_at;
   datetime expires_at;
   string sources_summary;
   // Position feedback results carry direction of the open position, never a
   // new entry: actionable stays false so entry paths cannot execute them.
   bool position_feedback;
   bool close_position;
   ulong position_identifier;
  };

#endif
