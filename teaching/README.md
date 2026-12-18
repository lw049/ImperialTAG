# CIVE70120 Teaching Pack

Worked examples, exercises and marking guidance for using ImperialTAG in
CIVE70120 (Transport Appraisal and Policy). The pack is built around the
bundled UK scenarios, so everything runs from a checkout with no network
access and no extra data.

## How the pack fits the module

CIVE70120 teaches the WebTAG / Green Book appraisal workflow: the Five Cases,
cost-benefit analysis, social and distributional impacts, uncertainty, and
scheme-level interpretation. ImperialTAG implements that workflow end to end,
so each example is a small, runnable slice of the module:

| Theme | Module content | Example | Exercise sheet |
| :--- | :--- | :--- | :--- |
| BCR and the Five Cases | Economic case, VfM, AST/TEE | `teaching/examples/01_bcr_and_five_cases.py` | `teaching/exercises/01_bcr_and_five_cases.md` |
| SDI and distributional effects | TAG A4.2, protected groups | `teaching/examples/02_sdi_distribution.py` | `teaching/exercises/02_sdi_distribution.md` |
| Uncertainty | TAG M4, Monte Carlo, FRA, tornado | `teaching/examples/03_uncertainty.py` | `teaching/exercises/03_uncertainty.md` |
| Discounting and price bases | Green Book discounting, GDP deflator, VoT uprating | `teaching/examples/04_discounting_and_price_base.py` | `teaching/exercises/04_discounting_and_price_base.md` |
| Cycling appraisal | TAG A5.1 active modes, latent demand | `teaching/examples/05_cycling.py` | `teaching/exercises/05_cycling.md` |

Marking guidance, including the rubric mapped to each sheet, is in
`teaching/MARKING.md`.

## Prerequisites

- Python 3.11 or newer.
- A checkout of this repository (the examples add `src/` to `sys.path`
  themselves, so no `pip install` is needed).
- The runtime dependencies already required by the project: `numpy`,
  `networkx` (and `matplotlib` for the full output writer). The examples only
  need `numpy`.
- No API keys, no downloads: the scenarios and the committed data cache are in
  the repository.

## Running everything offline

Every example is written to run with plain Python from the repository root:

```bash
python teaching/examples/01_bcr_and_five_cases.py
python teaching/examples/02_sdi_distribution.py
python teaching/examples/03_uncertainty.py
python teaching/examples/04_discounting_and_price_base.py
python teaching/examples/05_cycling.py
```

Why this is offline and reproducible:

- The model calls use `use_osm=False`, which selects the deterministic
  walk/transport fallbacks instead of any live data source.
- The scenarios (`scenarios/wlo.json`, `scenarios/sl11.json`,
  `scenarios/monument_junction_mitigated.json`) and the verified
  `data/cache/` are committed.
- No example imports `requests` or reads a URL.

Check the whole pack (runs every example, checks every exercise sheet and the
README links) with:

```bash
python -m pytest tests/test_teaching.py -q
```

Each appraisal example runs in a couple of seconds; the pack is well inside a
lecture-hour.

## Suggested use in a session

1. Read the relevant section of `docs/CIVE70120_CONTRACT.md` or the TAG unit.
2. Run the example in class, then break the output down line by line.
3. Work the matching exercise sheet: questions first, solutions afterwards.
4. Mark with `teaching/MARKING.md`.
5. For a follow-up, edit the scenario JSON (fare, capex, service
   frequency) and re-run - the examples make no assumptions you cannot change.

## Notes for markers and demonstrators

- `wlo` and `sl11` are protected benchmark scenarios: don't edit them to make
  an exercise "work". Copy the JSON first if a student needs a variant.
- Numbers in the exercise solutions were captured from the deterministic runs;
  if the appraisal maths changes, the solutions (and the golden fixtures in
  `tests/test_golden.py`) should be updated together.
- The examples print rounded numbers. Full-precision results are in the
  returned dictionaries - encourage students to print the raw values.
