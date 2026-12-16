# Architecture Decision Records

An Architecture Decision Record (ADR) is a short document that captures one
significant decision: the context that forced it, what was decided, and what
follows. ADRs explain *why*; code and `CHANGELOG.md` record *what*.

## Format

- One decision per file, named `NNNN-short-kebab-title.md`, numbered from 0001
  in order.
- Start with a heading `# NNNN - Title`, then a short status block
  (`Status`, `Date`, and `Supersedes` / `Superseded by` when relevant), then the
  sections `Context`, `Decision` and `Consequences`.
- Status is one of `Proposed`, `Accepted`, `Superseded` or `Rejected`.
- An accepted ADR is immutable in substance. To change a decision, add a new ADR
  that supersedes it, and update both entries in the index.

## Index

| Number | Title | Status | Date |
| :--- | :--- | :--- | :--- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted | 2026-12-16 |
| [0002](0002-discount-schedule-and-vintages.md) | Discount schedule and vintages | Accepted | 2026-12-16 |
