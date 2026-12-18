"""Example 3 - uncertainty: Monte Carlo, FRA probabilities and the tornado.

Run:  python teaching/examples/03_uncertainty.py
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from imperialtag.config import load_scenario  # noqa: E402
from imperialtag.model import run_model  # noqa: E402
from imperialtag.uncertainty import proportionality_assessment  # noqa: E402

scenario = load_scenario(ROOT / "scenarios" / "sl11.json")
appraisal = run_model(scenario, use_osm=False)["appraisal"]
mc = appraisal["monte_carlo"]

print(f"Central BCR {appraisal['npv']['bcr']:.2f}; Monte Carlo, "
      f"{mc['draws']} draws, seed {mc['seed']}")
print(f"  P5 {mc['p5']:.2f}   P50 {mc['p50']:.2f}   P95 {mc['p95']:.2f}")
print(f"  P(BCR > 1) {mc['prob_bcr_gt_1']:.1%}   P(BCR > 2) {mc['prob_bcr_gt_2']:.1%}")

print("\nTornado - BCR swing when one parameter moves at a time:")
for row in appraisal["tornado"][:4]:
    print(f"  {row['parameter']:<20} {row['range']:<12} "
          f"{row['low_bcr']:.2f} .. {row['high_bcr']:.2f}   swing {row['swing']:.2f}")

prop = proportionality_assessment(appraisal["costs_m"]["capex_total_m"], "medium")
print(f"\nProportionality: {prop['scale']} analysis; "
      f"scenarios recommended: {', '.join(prop['scenarios_recommended'])}")
