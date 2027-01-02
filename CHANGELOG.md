# Changelog

## [Unreleased]

## [0.7.2] - 2027-01-02

- PR grouping rule: only the same problem may be merged into one PR;
  different problems are never bundled (same theme/category does not count
  as the same problem). When a project caps open PRs, queue the rest by
  severity and submit one by one as slots free up; no rush. Version 0.7.2.

## [0.7.1] - 2027-01-01

- Completion signal for local-agent dispatch: task file must require a
  done marker file (`Downloads\<task-name>-DONE.md` with the report path)
  as the final step; completion is judged by the marker. No watcher script,
  no agent-sent messages. Version 0.7.1.

## [0.7.0] - 2027-01-01

- External-contribution workflow updated from live practice: Arena Direct-mode
  audit prompt template (duplicate-check issues/PRs, at least 10 reproducible
  problems, no website building, MD file download), audit-package acceptance
  (Doubao DeepSeek V4.1 Flash reproduces all, coordinator spot-checks),
  project gate pre-check (accepts PRs / CLA / open-PR cap / regression
  registry / AI disclosure), security-issue triage (undocumented behaviour is
  a public bug), and project selection (new projects only, no star limit,
  no-PR projects eliminated, self-audit only). Version 0.7.0.


- Add `references/readme-template.md`: README showcase template based on
  the awesome-readme consensus structure (centered title/tagline, real
  badges, real screenshots above the fold, feature table, folded details),
  with badge/screenshot rules and a first-screen checklist. Version 0.6.0.

- Add `scripts/scan_secrets.py` and `references/secrets.md`: pre-push
  credential scan with built-in patterns plus an optional gitleaks engine,
  exit codes 0/1/2, inline `secret-scan-ignore` exemptions, masked output,
  and 12 tests.
- Single version number: `SKILL.md` and every `scripts/*.py` now report the
  same version, enforced by `tests/test_skill_files.py`; the README's
  two-number explanation is gone.
- `SKILL.md` restructured for progressive disclosure: routing table first,
  procedures compressed, details left to `references/`.
- CI: declare `permissions: contents: read` explicitly instead of relying
  on the account default.

## [0.4.1] - 2026-12-20

- Add the naming convention rule: check how similar projects are named
  before inventing a name; skill repos use ecosystem prefix + skill name,
  with repo name, SKILL.md `name` and folder name kept identical.
- First public release on GitHub.

## [0.4.0]

- Muse-specific GitHub upload and release workflow: first-time repo
  creation, secret scanning, CI, Pages, Release and pinned-tag CDN
  verification, with dry-run-first remote changes.
