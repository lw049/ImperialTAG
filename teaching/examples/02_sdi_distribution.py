"""Example 2 - Social and Distributional Impacts (TAG A4.2) for SL11.

Run:  python teaching/examples/02_sdi_distribution.py
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from imperialtag.config import load_scenario  # noqa: E402
from imperialtag.model import run_model  # noqa: E402
from imperialtag.sdi import distributional_analysis, mitigation_actions  # noqa: E402

run = run_model(load_scenario(ROOT / "scenarios" / "sl11.json"), use_osm=False)
sdi = run["appraisal"]["sdi"]["a42"]

print("SDI matrix on the DfT seven-point scale (rows = groups, columns = impacts):")
print(f"  {'group':<26}" + " ".join(f"{impact[:4]:>5}" for impact in sdi["impacts"]))
for group, row in zip(sdi["groups"], sdi["matrix"]):
    print(f"  {group:<26}" + " ".join(f"{score:>5}" for score in row))

dist = distributional_analysis(sdi["matrix"], sdi["groups"], sdi["impacts"])
print("\nImpacts with a disproportionate adverse effect:",
      ", ".join(dist["impacts_with_disproportionate_effect"]) or "none")
print("Groups most affected:", ", ".join(dist["groups_most_affected"]) or "none")
for action in mitigation_actions(dist):
    print(f"  Mitigate {action['impact']} for {', '.join(action['groups'])}: {action['action']}")
