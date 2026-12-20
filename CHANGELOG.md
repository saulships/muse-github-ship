# Changelog

## [Unreleased]

- Document the two version numbers in the README (skill version in
  `SKILL.md` vs the scripts' own tool version) so `--version` output is not
  mistaken for the skill release.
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
