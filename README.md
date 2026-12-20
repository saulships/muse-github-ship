# muse-github-ship

An Agent Skill for shipping Muse projects to GitHub — and proving they
actually shipped. 中文说明见 [README.zh-CN.md](README.zh-CN.md)。

Pushing is not shipping. This skill makes your agent verify the real remote
state: Actions conclusion, Pages URL returning 200, Release and pinned-tag
CDN reachable — before it tells you "done".

## What it covers

- **First upload**: naming by convention (ecosystem prefix + skill name),
  secret/private-file scan, repo creation, first push
- **Scan before push**: `scripts/scan_secrets.py` checks the project for
  credentials (built-in patterns, plus gitleaks when it is installed) and
  exits 1 on a hit; `references/secrets.md` covers pre-commit, CI and the
  order of operations after a hit
- **Review before release**: hunt fake passes in checkers, regression
  coverage, evidence grading, distribution boundaries
- **Ship in small batches**: one batch per commit, local test matrix
  covering CI versions
- **Verify the remote**: `scripts/verify_ship.py` (read-only) checks
  workflows, Pages, releases and URLs against the current HEAD
- **Change the remote safely**: `scripts/ship_remote.py` creates repos,
  enables Pages, dispatches workflows and cuts releases — dry-run by
  default, `--apply` to actually send

## Install

Send this repo to your Muse and ask it to install the skill, or clone it
into your skills directory:

```bash
git clone https://github.com/saulships/muse-github-ship.git
```

The skill itself is `SKILL.md` plus `references/` and `scripts/`
(Python ≥ 3.9, standard library only, no dependencies).

## Tests

```bash
python -m unittest discover -s tests -v
```

50 tests, all network calls mocked.

## Versioning

One number. `版本：1.0.0` in `SKILL.md` and `scripts/*.py --version` print the
same value, and `tests/test_skill_files.py` fails when they drift. Every JSON
payload reports it as `tool.version`. Bump them together in the commit that
changes the behaviour.

## License

MIT © saulships. Unofficial community project — not affiliated with or
endorsed by Meta. See [NOTICE.md](NOTICE.md).
