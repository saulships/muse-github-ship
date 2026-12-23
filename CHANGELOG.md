# Changelog

## [Unreleased]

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
