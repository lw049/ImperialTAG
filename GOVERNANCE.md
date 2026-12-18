# Governance

How ImperialTAG is maintained and how decisions are made. Small project, short
document: when a rule here becomes friction, change the rule through an ADR.

## Roles

| Role | Who | Can |
| :--- | :--- | :--- |
| **Maintainer** | The core team at Imperial College London | Merge, release, change the roadmap, appoint roles |
| **Committer** | Regular contributors invited by the maintainers | Merge small changes, triage issues |
| **Contributor** | Anyone | Open issues, send pull requests |

Roles are earned by sustained, reviewed contributions and recorded in
`CITATION.cff` or the repository's GitHub team settings, not in this file.

## Decision process

1. **Small changes** (a bug fix, a test, a doc correction): a pull request with
   lazy consensus - merge when a maintainer approves and CI is green, unless
   someone objects.
2. **Large changes** (a new module, a public API change, a dependency, a
   parameter source): an issue first, so the approach is agreed before code.
3. **Irreversible choices** (parameter source, VfM presentation, API surface,
   data licensing): an ADR in `docs/adr/`, following `docs/adr/README.md`.
   An accepted ADR changes only by superseding it with a new one.
4. **Objections** are resolved on the issue. If they cannot be, the maintainers
   decide, and the reason is recorded in the issue or ADR.

Everything follows the project's principles in `ROADMAP.md`: numbers before
features, one parameter layer, offline by default, every claim has a test and a
source.

## Releases

- Quarterly, on a tag `vX.Y.Z`, per `ROADMAP.md`.
- Release CI (`.github/workflows/release.yml`) runs the suite, builds the
  sdist and wheel, publishes to PyPI and writes the GitHub release notes.
- `CHANGELOG.md` is updated in the same pull request as the change, and the
  version lives in `pyproject.toml` and `src/imperialtag/__init__.py`.
- A release keeps the `wlo` and `sl11` benchmarks runnable offline and their
  golden BCRs accounted for (`tests/test_golden.py`).

## Roadmap and review

- `ROADMAP.md` is reviewed monthly and at each release; the progress line in
  its milestone section is authoritative over the backlog detail.
- Priorities are P0 (wrong numbers, cannot release, data integrity, security)
  through P3 (research bets); see the roadmap.

## Conduct and security

- Participation is governed by `CODE_OF_CONDUCT.md`.
- Vulnerabilities are reported privately as described in `SECURITY.md`, not in
  a public issue.

## Teaching use

CIVE70120 coursework uses the public API contract in
`docs/CIVE70120_CONTRACT.md`. Changes to it follow the same process as any
public API change: opt-in or additive, with a deprecation period.
