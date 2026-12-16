# Security policy

## Supported versions

| Version | Supported |
| :--- | :--- |
| 2.x (current: 2.4.0) | Yes |
| < 2.0 | No |

ImperialTAG supports the 2.x series on Python 3.11+. Security fixes are made on
the latest 2.x release; older major versions do not receive fixes.

## Reporting a vulnerability

Report privately through GitHub Security Advisories:

<https://github.com/lw049/ImperialTAG/security/advisories/new>

Please do not open a public issue for a suspected vulnerability. Include:

- the affected version (`python -m imperialtag --version`) and your Python version;
- steps to reproduce, ideally a minimal scenario or command;
- the impact you expect and any suggested fix.

Never include private data in a report: real OD matrices, personal travel data,
API keys or addresses. Redact or replace it with a synthetic example.

## Scope

ImperialTAG is an offline-first application that runs locally. In scope:

- the local web workspace and research UI (`web.py`, `research_web.py`): the
  localhost binding, `Host` header validation and cross-origin protection for
  POST/DELETE;
- scenario parsing and validation: loading scenario JSON, numeric and path
  handling, malformed or hostile input;
- the data pipeline: downloads (only with `--online`), cache handling and
  verification against the checksums in `manifest.json`.

Out of scope:

- vulnerabilities in third-party dependencies (report them upstream);
- deployments that deliberately expose the web server beyond localhost without
  adding a reverse proxy or authentication;
- social engineering and physical access to a machine.

## Response expectations

This is a research-led project with a small maintainer team, so these are
best-effort targets, not a service guarantee. We aim to:

- acknowledge a report within 5 working days;
- give an initial assessment within 14 days;
- agree a disclosure timeline with the reporter and publish a GitHub Security
  Advisory when a fix is released.

We do not pay a bounty. Reports are credited in the advisory unless the reporter
prefers otherwise.
