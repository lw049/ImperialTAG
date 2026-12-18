"""Example 5 - cycling appraisal (TAG A5.1) and latent cycle demand.

Run:  python teaching/examples/05_cycling.py
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from imperialtag.config import load_scenario  # noqa: E402
from imperialtag.cycling import (cycle_generalised_cost, cycle_level_of_service,  # noqa: E402
                                 latent_cycle_probability)
from imperialtag.model import run_model  # noqa: E402

run = run_model(load_scenario(ROOT / "scenarios" / "monument_junction_mitigated.json"),
                use_osm=False)
cycle = run["appraisal"]["cycle"]
print(f"Cycle share {cycle['share_base']:.1%} -> {cycle['share_scheme']:.1%}")
print(f"Daily cycle km change {cycle['km']['change_daily']:,.0f} "
      f"({cycle['km']['segregated_share']:.0%} segregated)")
print(f"Health {cycle['health_benefit_m']:,.2f} GBP m, safety "
      f"{cycle['safety_benefit_m']:,.2f} GBP m, user benefit "
      f"{cycle['user_benefit_m']:,.2f} GBP m")

segments = [{"km": 2.0, "class": "protected"}, {"km": 1.0, "class": "hostile"}]
los = cycle_level_of_service(segments)
distance_km, vot_hr = 3.0, 18.0
gc_cycle = cycle_generalised_cost(distance_km, vot_hr, quality=los["quality"])
gc_bus = 2.40
probability = latent_cycle_probability(distance_km, gc_cycle, gc_bus)
print(f"\n3 km route: LOS quality {los['quality']:.2f}, stress {los['stress_km']:.1f} km")
print(f"Cycle generalised cost {gc_cycle:.2f} GBP vs bus {gc_bus:.2f} GBP "
      f"-> latent cycle probability {probability:.1%}")
