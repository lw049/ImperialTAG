# 0001 - Record architecture decisions

- Status: Accepted
- Date: 2026-12-16

## Context

ImperialTAG's design rules are spread across `README.md`, `DESIGN_SPEC.md`,
`CONTRIBUTING.md`, `AGENTS.md`, `CHANGELOG.md` and code comments. Some choices
(for example the discount vintages) have a rationale that a changelog entry does
not preserve, and a contributor has no single place to see why an earlier
approach was rejected.

## Decision

Record significant architecture and modelling decisions as Architecture
Decision Records in `docs/adr/`, following the format described in
`docs/adr/README.md`: one numbered Markdown file per decision, with `Context`,
`Decision` and `Consequences`. An accepted ADR is not rewritten; a later
decision that changes it is a new ADR that supersedes it. ADRs cover
significant decisions only - small implementation choices stay in code review
and the changelog.

## Consequences

- The reasoning behind major choices is discoverable and reviewable, and
  discussions can reference a stable number.
- Contributors write and index an ADR for significant changes.
- ADRs can go stale if a decision is reversed; the index status column and
  superseding records keep the history honest.
