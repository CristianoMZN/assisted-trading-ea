"""Run the EA's pure arithmetic as C++; this does not compile or run the EA."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HEADER = Path(__file__).resolve().parents[1] / "MQL5/Experts/AssistedTradingEA/Include/DailyMath.mqh"


@unittest.skipUnless(shutil.which("g++"), "g++ is needed for isolated arithmetic tests")
class DailyMathTests(unittest.TestCase):
    def test_weighted_partial_fills_and_buy_sell_close(self):
        source = """
#include <cmath>
#include "DailyMath.mqh"
int main() {
  double avg = DailyAverageAfterFill(0, 0, 100, 1);
  avg = DailyAverageAfterFill(avg, 1, 110, 1);
  if (std::abs(avg - 105) > 1e-9) return 1;
  double open_volume = 2;
  double closed_points = DailyClosedPoints(1, avg, 105, 1);
  open_volume -= 1;
  if (std::abs(closed_points) > 1e-9 || std::abs(open_volume - 1) > 1e-9) return 2;
  if (std::abs(DailyClosedPoints(1, avg, 95, open_volume) + 10) > 1e-9) return 3;
  double short_avg = DailyAverageAfterFill(0, 0, 110, 1);
  short_avg = DailyAverageAfterFill(short_avg, 1, 100, 1);
  if (std::abs(short_avg - 105) > 1e-9) return 4;
  if (std::abs(DailyClosedPoints(-1, short_avg, 115, 2) + 20) > 1e-9) return 5;
  if (std::abs(DailyClosedPoints(1, 100, 100.5, 1) - 0.5) > 1e-9) return 6;
  if (std::abs(DailyAverageAfterFill(100, 3, 110, 1) - 102.5) > 1e-9) return 5;
  return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            binary = str(Path(directory) / "daily-math")
            subprocess.run(
                ["g++", "-std=c++11", "-x", "c++", "-I", str(HEADER.parent), "-", "-o", binary],
                input=source, text=True, check=True, capture_output=True,
            )
            subprocess.run([binary], check=True, capture_output=True)
