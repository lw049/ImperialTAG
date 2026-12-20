# Contributing to ImperialTAG

Thanks for helping. ImperialTAG is a small, research-led project: clear, tested,
minimal changes are worth more than large ones.

## Before you start

- Read `README.md` for the capability map and `ROADMAP.md` for where the project
  is going; `DESIGN_SPEC.md` is the authority for any UI change.
- Open an issue (or comment on one) before a large change, so the approach is
  agreed first.
- Keep pull requests small and focused. One change, one reason.

## Setup

Python 3.11+ from v2.5.0 (3.10 reached end of life in October 2026).

```powershell
python -m pip install -e ".[dev]"
```

`[dev]` adds pytest and requests. `[deck]` is only needed for the presentation
builders in `scripts/`; `[online]` only for live data downloads.

## Tests

```powershell
python -m pytest -q                 # full suite (~3 min)
python -m pytest tests/test_cba.py -q  # one file
```

- Tests must run offline. Never add a network call to a test or to a default
  code path.
- New non-trivial logic (a branch, a loop, a parser, money or security) needs a
  test. Bug fixes should include a test that fails before and passes after.
- `python -m imperialtag verify --scenarios` runs the cache check and every
  scenario end-to-end.

## Code style

- Match the surrounding code: naming, structure and comment style.
- Public signatures and existing result keys are stable
  (`docs/CIVE70120_CONTRACT.md`); new behaviour must be opt-in or additive.
- Prefer plain `numpy`/stdlib. Do not add a dependency for something small;
  discuss one first if it is genuinely needed.
- Comment only the *why* the code cannot show.

## Frontend

The workspace is offline-only: no CDN, Leaflet vendored locally, local fonts.
`tests/test_design.py` rejects external URLs, framework colours, forbidden
fonts and undocumented map palette tokens, so use the Imperial tokens in
`DESIGN_SPEC.md`.

## Data cache

`data/cache/` is committed and verified against the SHA-256 hashes in
`manifest.json`. Never rewrite or reformat those files: verification tolerates
CRLF vs LF but not a content change. Refresh with:

```powershell
python -m imperialtag data --force --online
```

## Pull request checklist

- [ ] Tests pass locally (`python -m pytest -q`).
- [ ] New behaviour is covered by a test.
- [ ] Existing public signatures and result keys still work.
- [ ] Docs touched if behaviour changed; `CHANGELOG.md` has an entry.
- [ ] No unrelated formatting or whitespace churn.
- [ ] Benchmarks `wlo` and `sl11` still run.

## Commit messages

Use the imperative mood and a short summary line, e.g.
`Fix cache verification for CRLF text datasets`. Reference an issue when there
is one.

## Licence and conduct

Contributions are accepted under the MIT licence (`LICENSE`). Be respectful and
constructive: critique the code, not the person.
