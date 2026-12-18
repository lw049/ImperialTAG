"""Example 4 - discounting vintages, price bases and VoT uprating.

Run:  python teaching/examples/04_discounting_and_price_base.py
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from imperialtag.cba import discount_factors, discount_schedule  # noqa: E402
from imperialtag.params import to_price_base, vot_uprating  # noqa: E402

yearly_million = np.ones(60)

for vintage in ("2026", "legacy"):
    schedule = discount_schedule({"vintage": vintage})
    factors = discount_factors(horizon_years=60, schedule=schedule)
    pv = float((yearly_million * factors).sum())
    label = ", ".join(f"{r:.2%} to year {y:g}" if y != float("inf") else f"{r:.2%} after"
                      for y, r in schedule)
    print(f"{vintage:>6} schedule ({label}): "
          f"PV of 1m GBP a year for 60 years = {pv:,.2f}m GBP")

print(f"\n100 GBP in 2023 prices = {to_price_base(100.0, from_base=2023):.2f} GBP "
      "in 2026 prices (TAG GDP deflator)")
print(f"Value of time, 2026 -> 2036: x{vot_uprating(2036):.4f} (1.5% a year, real)")
