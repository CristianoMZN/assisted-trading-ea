#ifndef ASSISTED_TRADING_EXECUTION_LEVEL_MATH_MQH
#define ASSISTED_TRADING_EXECUTION_LEVEL_MATH_MQH

// Pure arithmetic shared by the EA and the isolated native tests.
// stop_distance_points and prices are in market points (1 point = 1.0 price
// unit); tick_size is the symbol's tradable increment. The configured stop
// distance is floored to whole ticks so the configured risk is never exceeded.

double ExecutionStopTicks(const double stop_distance_points, const double tick_size)
  {
   if(tick_size <= 0 || !MathIsValidNumber(stop_distance_points) || stop_distance_points <= 0)
      return 0.0;
   double ticks = MathFloor(stop_distance_points / tick_size + 0.000000001);
   return (ticks < 1.0 ? 1.0 : ticks);
  }

double ExecutionEffectiveStopDistance(const double stop_distance_points, const double tick_size)
  {
   return ExecutionStopTicks(stop_distance_points, tick_size) * tick_size;
  }

// Derives SL/TP from the live entry price: SL at the effective stop distance,
// TP at rr_multiple times that distance. Both land on the tick grid because the
// entry is quoted on ticks and the distance is a whole number of ticks.
void ExecutionLevels(const bool buy, const double entry, const double stop_distance_points,
                     const double tick_size, const int rr_multiple,
                     double &sl, double &tp, double &effective_distance)
  {
   effective_distance = ExecutionEffectiveStopDistance(stop_distance_points, tick_size);
   if(buy)
     {
      sl = entry - effective_distance;
      tp = entry + effective_distance * rr_multiple;
     }
   else
     {
      sl = entry + effective_distance;
      tp = entry - effective_distance * rr_multiple;
     }
  }

// Pure validation of a pending order trigger against the live quote.
// Buy Limit and Buy Stop are measured from ask; Sell Limit and Sell Stop from bid.
// The trigger must be positive, on the tick grid and at least min_distance away.
bool PendingTriggerIsValid(const bool buy, const bool is_limit, const double price,
                           const double bid, const double ask, const double min_distance,
                           const double tick_size)
  {
   if(tick_size <= 0 || min_distance < 0 || !MathIsValidNumber(min_distance) ||
      !MathIsValidNumber(price) || !MathIsValidNumber(bid) || !MathIsValidNumber(ask) ||
      price <= 0.0 || bid <= 0.0 || ask < bid)
      return false;
   double steps = price / tick_size;
   if(MathAbs(steps - MathRound(steps)) > 0.000001)
      return false;

   if(is_limit)
     {
      if(buy)
         return (price < ask && (ask - price) >= min_distance - 0.000000001);
      return (price > bid && (price - bid) >= min_distance - 0.000000001);
     }
   if(buy)
      return (price > ask && (price - ask) >= min_distance - 0.000000001);
   return (price < bid && (bid - price) >= min_distance - 0.000000001);
  }

#endif
