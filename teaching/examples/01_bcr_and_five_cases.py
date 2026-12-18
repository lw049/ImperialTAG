"""Example 1 - read a BCR and the Five Cases from the bundled WLO scenario.

Run:  python teaching/examples/01_bcr_and_five_cases.py
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from imperialtag import api  # noqa: E402
from imperialtag.reporting import assemble_result  # noqa: E402

scenario = api.load_scenario(ROOT / "scenarios" / "wlo.json")
result = assemble_result(api.run_model(scenario, use_osm=False))

kpis = result["kpis"]
print(f"{result['meta']['name']}  (price base {result['meta']['price_base']})")
print(f"BCR {kpis['bcr']:.2f}   NPV {kpis['npv_m']:,.1f} GBP m   VfM {kpis['vfm_rating']}")
print(f"Benefits {kpis['benefits_m']:,.1f} vs costs {kpis['costs_m']:,.1f} GBP m PV")

print("\nEconomic case:", result["cases"]["economic"]["summary"])
print("\nFive Cases and the curriculum assessments behind them:")
for case, body in result["cases"].items():
    print(f"  {case.capitalize()}")
    for item in body.get("curriculum", []):
        print(f"    - {item['assessment']}: {item['evidence'][:88]}")
