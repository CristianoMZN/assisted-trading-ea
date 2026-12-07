#ifndef ASSISTED_TRADING_DAILY_MATH_MQH
#define ASSISTED_TRADING_DAILY_MATH_MQH

// Pure arithmetic shared by the history reconciler and isolated native tests.
double DailyAverageAfterFill(const double average, const double open_volume,
                            const double price, const double fill_volume)
  {
   return (average * open_volume + price * fill_volume) / (open_volume + fill_volume);
  }

double DailyClosedPoints(const int direction, const double average,
                         const double exit_price, const double point, const double volume)
  {
   return direction * (exit_price - average) / point * volume;
  }

#endif
