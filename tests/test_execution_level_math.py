"""Run the EA's execution-level arithmetic as C++; this does not compile the EA."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HEADER = Path(__file__).resolve().parents[1] / "MQL5/Experts/AssistedTradingEA/Include/ExecutionLevelMath.mqh"


@unittest.skipUnless(shutil.which("g++"), "g++ is needed for isolated arithmetic tests")
class ExecutionLevelMathTests(unittest.TestCase):
    def run_source(self, body: str) -> None:
        source = """
#include <cmath>
#include <cstdlib>
// Shims for the MQL5 built-ins used by the header under test.
static bool MathIsValidNumber(double value) { return std::isfinite(value); }
static double MathFloor(double value) { return std::floor(value); }
static double MathAbs(double value) { return std::fabs(value); }
static double MathRound(double value) { return std::floor(value + 0.5); }
#include "ExecutionLevelMath.mqh"
int main() {
""" + body + """
  return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            binary = str(Path(directory) / "execution-level-math")
            subprocess.run(
                ["g++", "-std=c++11", "-x", "c++", "-I", str(HEADER.parent), "-", "-o", binary],
                input=source, text=True, check=True, capture_output=True,
            )
            subprocess.run([binary], check=True, capture_output=True)

    def test_stop_distance_is_floored_to_whole_ticks_with_one_tick_minimum(self):
        self.run_source("""
  if (std::abs(ExecutionStopTicks(10.0, 0.5) - 20.0) > 1e-9) return 1;
  if (std::abs(ExecutionEffectiveStopDistance(10.0, 0.5) - 10.0) > 1e-9) return 2;
  // 10.3 points floors to 20 ticks -> 10.0 points (configured risk never exceeded)
  if (std::abs(ExecutionEffectiveStopDistance(10.3, 0.5) - 10.0) > 1e-9) return 3;
  // below one tick still uses one tick
  if (std::abs(ExecutionEffectiveStopDistance(0.1, 0.5) - 0.5) > 1e-9) return 4;
  if (std::abs(ExecutionStopTicks(10.0, 0.0) - 0.0) > 1e-9) return 5;
  if (std::abs(ExecutionStopTicks(0.0, 0.5) - 0.0) > 1e-9) return 6;
""")

    def test_buy_levels_derive_from_entry_with_rr_multipliers(self):
        self.run_source("""
  double sl = 0, tp = 0, effective = 0;
  ExecutionLevels(true, 5600.0, 10.0, 0.5, 2, sl, tp, effective);
  if (std::abs(effective - 10.0) > 1e-9) return 1;
  if (std::abs(sl - 5590.0) > 1e-9) return 2;   // 5600 - 10
  if (std::abs(tp - 5620.0) > 1e-9) return 3;   // 5600 + 2*10
  ExecutionLevels(true, 5600.0, 10.0, 0.5, 3, sl, tp, effective);
  if (std::abs(sl - 5590.0) > 1e-9) return 4;
  if (std::abs(tp - 5630.0) > 1e-9) return 5;   // 5600 + 3*10
""")

    def test_sell_levels_are_the_mirror_of_buy(self):
        self.run_source("""
  double sl = 0, tp = 0, effective = 0;
  ExecutionLevels(false, 5600.0, 10.0, 0.5, 2, sl, tp, effective);
  if (std::abs(sl - 5610.0) > 1e-9) return 1;   // 5600 + 10
  if (std::abs(tp - 5580.0) > 1e-9) return 2;   // 5600 - 2*10
""")

    def test_levels_land_on_the_tick_grid_and_reward_equals_rr_distance(self):
        self.run_source("""
  double sl = 0, tp = 0, effective = 0;
  // odd entry on the 0.5 grid with a non-integer multiple of ticks
  ExecutionLevels(true, 5422.5, 10.3, 0.5, 2, sl, tp, effective);
  double sl_ticks = sl / 0.5;
  double tp_ticks = tp / 0.5;
  if (std::abs(sl_ticks - std::floor(sl_ticks + 1e-9)) > 1e-6) return 1;
  if (std::abs(tp_ticks - std::floor(tp_ticks + 1e-9)) > 1e-6) return 2;
  if (std::abs((tp - 5422.5) - effective * 2) > 1e-9) return 3;
  if (std::abs((5422.5 - sl) - effective) > 1e-9) return 4;
  ExecutionLevels(false, 5422.0, 7.5, 0.5, 3, sl, tp, effective);
  if (std::abs((sl - 5422.0) - effective) > 1e-9) return 5;
  if (std::abs((5422.0 - tp) - effective * 3) > 1e-9) return 6;
""")

    def test_pending_trigger_is_valid_enforces_side_tick_and_min_distance(self):
        self.run_source("""
  // bid 5422.0, ask 5422.5, min_distance 1.0, tick 0.5
  // Buy Limit: below ask by >= 1.0 -> 5421.5 valid (0.5 away fails), 5422.0 fails side
  if (!PendingTriggerIsValid(true, true, 5421.5, 5422.0, 5422.5, 1.0, 0.5)) return 1;
  if (PendingTriggerIsValid(true, true, 5422.0, 5422.0, 5422.5, 1.0, 0.5)) return 2;
  if (PendingTriggerIsValid(true, true, 5423.0, 5422.0, 5422.5, 1.0, 0.5)) return 3;
  if (PendingTriggerIsValid(true, true, 5421.3, 5422.0, 5422.5, 1.0, 0.5)) return 4; // off tick
  // Sell Limit: above bid by >= 1.0
  if (!PendingTriggerIsValid(false, true, 5423.0, 5422.0, 5422.5, 1.0, 0.5)) return 5;
  if (PendingTriggerIsValid(false, true, 5422.5, 5422.0, 5422.5, 1.0, 0.5)) return 6;
  if (PendingTriggerIsValid(false, true, 5421.0, 5422.0, 5422.5, 1.0, 0.5)) return 7;
  // Buy Stop: above ask by >= 1.0 -> >= 5423.5
  if (!PendingTriggerIsValid(true, false, 5423.5, 5422.0, 5422.5, 1.0, 0.5)) return 8;
  if (PendingTriggerIsValid(true, false, 5423.0, 5422.0, 5422.5, 1.0, 0.5)) return 9;
  if (PendingTriggerIsValid(true, false, 5421.0, 5422.0, 5422.5, 1.0, 0.5)) return 10;
  // Sell Stop: below bid by >= 1.0 -> <= 5421.0
  if (!PendingTriggerIsValid(false, false, 5421.0, 5422.0, 5422.5, 1.0, 0.5)) return 11;
  if (PendingTriggerIsValid(false, false, 5421.5, 5422.0, 5422.5, 1.0, 0.5)) return 12;
  if (PendingTriggerIsValid(false, false, 5423.0, 5422.0, 5422.5, 1.0, 0.5)) return 13;
  // Invalid inputs fail closed
  if (PendingTriggerIsValid(true, true, 0.0, 5422.0, 5422.5, 1.0, 0.5)) return 14;
  if (PendingTriggerIsValid(true, true, 5420.0, 0.0, 5422.5, 1.0, 0.5)) return 15;
  if (PendingTriggerIsValid(true, true, 5420.0, 5422.0, 5422.5, 1.0, 0.0)) return 16;
""")

    def test_sl_tp_derived_from_pending_trigger_match_execution_levels(self):
        self.run_source("""
  double sl = 0, tp = 0, effective = 0;
  ExecutionLevels(true, 5420.0, 10.0, 0.5, 2, sl, tp, effective);
  if (std::abs(sl - 5410.0) > 1e-9 || std::abs(tp - 5440.0) > 1e-9) return 1;
  ExecutionLevels(false, 5426.5, 10.0, 0.5, 3, sl, tp, effective);
  if (std::abs(sl - 5436.5) > 1e-9 || std::abs(tp - 5396.5) > 1e-9) return 2;
""")


if __name__ == "__main__":
    unittest.main()
