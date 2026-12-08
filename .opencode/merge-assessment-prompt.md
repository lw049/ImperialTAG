Overnight merge assessment for the ImperialTAG project. Run fully non-interactively; never prompt for input. Project working directory: C:\Users\Lucas\Code\projects\imperial\CIVE70120_hackathon.

/goal Run an automated overnight integration, conflict-resolution, and end-to-end verification pipeline across all completed ImperialTAG feature branches into `integration/morning-ready` without touching `main` directly until all tests pass.

NON-INTERACTIVE TUI RULES:
- Non-interactive bash only (`pytest -q --tb=short`, kill servers via `trap 'kill $PID' EXIT`).
- Do NOT delete any existing feature branches or worktrees.

EXECUTION PIPELINE:
1. Create Integration Worktree:
   - `git worktree add ../ImperialTAG-ready -b integration/morning-ready main`
   - Work strictly inside `../ImperialTAG-ready`.
2. Sequential Branch Merge & Wiring:
   - Check `git branch --list 'feat/*'` and sequentially merge every completed `feat/*` branch (`feat/cive70120-curriculum`, `feat/uk-scenario-packs`, `feat/hackathon-strategy-layer`, `feat/usl-advanced-appraisal`, `feat/abm-bidrent-flyvbjerg`).
   - If any merge conflict occurs in `model.py`, `cba.py`, `web.py`, `static/*`, or `tests/*`, resolve it cleanly preserving all functions/endpoints/UI tabs from both sides.
   - Wire any standalone modules (`tour_abm.py`, `bid_rent.py`, `flyvbjerg_audit.py`, `sifting.py`, `strategy.py`, `nested_logit.py`, `wei.py`, `consensus.py`, `inspector.py`) into `web.py` API routes and UI panels so every module is accessible from the browser.
3. Full Verification & Benchmark Bake-Off:
   - Run full test suite: `pytest -q --tb=short` (fix any regressions until 100% pass).
   - Run end-to-end scenario appraisals on `wlo`, `sl11`, and all 6 `scenarios/uk_packs/*.json`, verifying every output pack generates cleanly in <10s.
   - Run browser design & functional audit confirming Leaflet OSM tiles render, nodes are non-collinear, zero external URLs exist, and all tabs load with zero console errors.
4. Morning Readiness Report:
   - Write `MORNING_READINESS.md` summarizing merged branches, total passing test count, benchmark BCR/NPV summary table across all 8 scenarios, and the exact 1-command fast-forward merge to `main`. Commit to `integration/morning-ready`.

If a step fails irrecoverably, leave all branches and worktrees in place, do not touch main, and record the failure in MORNING_READINESS.md.
