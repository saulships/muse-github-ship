# muse-github-ship

An Agent Skill for shipping Muse projects to GitHub — and proving they
actually shipped. 中文说明见 [README.zh-CN.md](README.zh-CN.md)。

Pushing is not shipping. This skill makes your agent verify the real remote
state: Actions conclusion, Pages URL returning 200, Release and pinned-tag
CDN reachable — before it tells you "done".

## What it covers

- **First upload**: naming by convention (ecosystem prefix + skill name),
  secret/private-file scan, repo creation, first push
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

38 tests, all network calls mocked.

## Versioning

Two numbers, on purpose:

- **Skill version** — `版本：0.4.1` in `SKILL.md`, matching the tags of this
  repository. It changes when the workflow, rules or references change.
- **Tool version** — `scripts/verify_ship.py --version` and
  `scripts/ship_remote.py --version` print `1.0.0`. It tracks the scripts'
  own CLI and JSON schema, and is reported in every JSON payload as
  `tool.version`.

A newer skill version does not imply a newer tool version, and the reverse
also holds. Compare both when you diff two installs.

## License

MIT © saulships. Unofficial community project — not affiliated with or
endorsed by Meta. See [NOTICE.md](NOTICE.md).
