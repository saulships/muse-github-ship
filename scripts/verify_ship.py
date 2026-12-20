#!/usr/bin/env python3
"""Read-only GitHub ship verifier: latest workflow runs, release, Pages and live URLs.

Python >= 3.9, standard library only. It never mutates the remote repository.
Workflow checks compare each latest run's head SHA with the branch HEAD so an
old green run cannot be mistaken for the new commit; use --allow-stale for
path-filtered workflows that legitimately do not run on every commit.
Exit codes: 0 = checks passed (or only reporting, without --require-green);
1 = a checked URL failed, or --require-green saw a failing/missing/stale workflow;
2 = configuration, authentication or network error.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = 1
API_ROOT = "https://api.github.com"
USER_AGENT = f"muse-github-ship/{TOOL_VERSION}"


class FatalError(RuntimeError):
    pass


def git_credential_password(host: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=%s\n\n" % host,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in proc.stdout.splitlines():
        if line.startswith("password="):
            value = line.split("=", 1)[1].strip()
            return value or None
    return None


def resolve_token(env_name: str) -> tuple[str | None, str]:
    token = os.environ.get(env_name, "").strip()
    if token:
        return token, "env:%s" % env_name
    token = git_credential_password("github.com")
    if token:
        return token, "git-credential"
    return None, "none"


def api_request(method: str, url: str, token: str | None, body: dict | None = None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = "Bearer %s" % token
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, dict(resp.headers), (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {"message": raw[:300]}
        return exc.code, dict(exc.headers), parsed
    except (urllib.error.URLError, OSError) as exc:
        raise FatalError("network error calling %s: %s" % (url, exc)) from exc


def get_api(path: str, token: str | None, allow_404: bool = False):
    status, headers, data = api_request("GET", API_ROOT + path, token)
    if status == 200:
        return data
    if status == 404 and allow_404:
        return None
    message = data.get("message", "") if isinstance(data, dict) else ""
    if status == 403 and "rate limit" in message.lower():
        raise FatalError("GitHub API rate limit hit; provide a token via GITHUB_TOKEN or git credentials")
    raise FatalError("GitHub API GET %s returned HTTP %s: %s" % (path, status, message or "unknown error"))


def workflow_key(run: dict) -> str:
    return run.get("path") or run.get("workflow_id") and str(run["workflow_id"]) or run.get("name", "unknown")


def matches_filter(workflow: dict, wanted: str) -> bool:
    wanted_l = wanted.strip().lower()
    path = (workflow.get("path") or "").lower()
    name = (workflow.get("name") or "").lower()
    if "/" in wanted_l:
        return path == wanted_l or path.endswith("/" + wanted_l)
    if wanted_l.endswith((".yml", ".yaml")):
        return path.rsplit("/", 1)[-1] == wanted_l
    return name == wanted_l or path.rsplit("/", 1)[-1] == wanted_l


def summarize_run(run: dict, head_sha: str | None) -> dict:
    return {
        "workflow_id": run.get("workflow_id"),
        "name": run.get("name"),
        "path": run.get("path"),
        "event": run.get("event"),
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "head_sha": run.get("head_sha"),
        "head_matches_branch": (run.get("head_sha") == head_sha) if head_sha else None,
        "run_number": run.get("run_number"),
        "html_url": run.get("html_url"),
        "updated_at": run.get("updated_at"),
        "detail": None,
    }


def placeholder_entry(label: str, state: str, detail: str, head_sha: str | None = None) -> dict:
    return {
        "workflow_id": None,
        "name": label,
        "path": label,
        "event": None,
        "status": state,
        "conclusion": state,
        "head_sha": None,
        "head_matches_branch": False if head_sha else None,
        "run_number": None,
        "html_url": None,
        "updated_at": None,
        "detail": detail,
    }


def resolve_workflows(repo: str, token: str | None, wanted: list[str]):
    data = get_api("/repos/%s/actions/workflows?per_page=100" % repo, token)
    defs = data.get("workflows", [])
    resolved: list[dict] = []
    missing: list[str] = []
    seen: set[int] = set()
    for item in wanted:
        matches = [w for w in defs if matches_filter(w, item)]
        if not matches:
            missing.append(item)
            continue
        for match in matches:
            wf_id = match.get("id")
            if wf_id not in seen:
                seen.add(wf_id)
                resolved.append(match)
    return resolved, missing


def fetch_latest_runs(
    repo: str,
    branch: str,
    token: str | None,
    wanted: list[str],
    wait: int,
    head_sha: str | None,
    allow_stale: bool,
):
    deadline = time.monotonic() + max(0, wait)
    resolved_defs: list[dict] = []
    missing: list[str] = []
    if wanted:
        resolved_defs, missing = resolve_workflows(repo, token, wanted)
    branch_q = urllib.parse.quote(branch, safe="")
    while True:
        entries: list[dict] = []
        pending = False
        if wanted:
            for wf in resolved_defs:
                data = get_api(
                    "/repos/%s/actions/workflows/%s/runs?branch=%s&per_page=3" % (repo, wf.get("id"), branch_q),
                    token,
                )
                runs = data.get("workflow_runs", [])
                if runs:
                    entry = summarize_run(runs[0], head_sha)
                    entry["workflow_id"] = wf.get("id")
                    entries.append(entry)
                    if entry["status"] != "completed":
                        pending = True
                    if head_sha and not allow_stale and entry["head_matches_branch"] is not True:
                        pending = True
                else:
                    label = wf.get("path") or wf.get("name") or str(wf.get("id"))
                    entry = placeholder_entry(label, "no_runs", "workflow exists but has no runs on this branch", head_sha)
                    entry["workflow_id"] = wf.get("id")
                    entries.append(entry)
                    if head_sha and not allow_stale:
                        pending = True
        else:
            data = get_api(
                "/repos/%s/actions/runs?branch=%s&per_page=50" % (repo, branch_q),
                token,
            )
            runs = data.get("workflow_runs", [])
            picked: dict[str, dict] = {}
            for run in runs:
                key = workflow_key(run)
                if key not in picked:
                    picked[key] = run
            for run in sorted(picked.values(), key=lambda r: r.get("created_at", ""), reverse=True):
                entry = summarize_run(run, head_sha)
                entries.append(entry)
                if entry["status"] != "completed":
                    pending = True
                if head_sha and not allow_stale and entry["head_matches_branch"] is not True:
                    pending = True
        for item in missing:
            entries.append(placeholder_entry(item, "workflow_not_found", "no workflow matches this name or path", head_sha))
        if not pending or time.monotonic() >= deadline:
            break
        time.sleep(min(5, max(1, deadline - time.monotonic())))
    return entries


def probe_url(url: str, timeout: int):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    result = {"url": url, "ok": False, "status": None, "content_type": None, "bytes": None, "error": None}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            result.update(
                ok=200 <= resp.status < 300,
                status=resp.status,
                content_type=resp.headers.get("Content-Type"),
                bytes=len(body),
            )
    except urllib.error.HTTPError as exc:
        result.update(status=exc.code, error="HTTP %s" % exc.code)
    except (urllib.error.URLError, OSError) as exc:
        result.update(error="%s: %s" % (type(exc).__name__, exc))
    return result


def normalize_url(url: str) -> str:
    return url if url.endswith("/") else url + "/"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only GitHub ship verifier")
    parser.add_argument("--repo", required=True, help="owner/repo")
    parser.add_argument("--branch", help="branch to inspect (default: repo default branch)")
    parser.add_argument("--workflow", action="append", default=[], metavar="NAME_OR_PATH", help="workflow to require (repeatable)")
    parser.add_argument("--url", help="live URL to probe")
    parser.add_argument("--asset", action="append", default=[], help="asset path or URL resolved against --url (repeatable)")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS", help="wait up to N seconds for latest runs to complete or match the branch HEAD")
    parser.add_argument("--require-green", action="store_true", help="exit 1 when a selected latest workflow is not green, missing, or stale against the branch HEAD")
    parser.add_argument("--allow-stale", action="store_true", help="do not fail when the latest workflow run is from an older commit (e.g. path-filtered workflows)")
    parser.add_argument("--timeout", type=int, default=20, help="HTTP probe timeout in seconds")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--token-env", default="GITHUB_TOKEN", help="environment variable holding a GitHub token")
    parser.add_argument("--version", action="version", version="%(prog)s " + TOOL_VERSION)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo = args.repo.strip()
    if repo.count("/") != 1 or not all(repo.split("/")):
        print("error: --repo must be owner/repo", file=sys.stderr)
        return 2
    wanted = [w.strip() for w in args.workflow if w.strip()]
    try:
        token, auth_source = resolve_token(args.token_env)
        repo_data = get_api("/repos/%s" % repo, token)
        branch = args.branch or repo_data.get("default_branch") or "main"
        branch_ref = get_api(
            "/repos/%s/git/ref/heads/%s" % (repo, urllib.parse.quote(branch, safe="/")),
            token,
            allow_404=True,
        )
        branch_head_sha = (branch_ref or {}).get("object", {}).get("sha")
        workflows = fetch_latest_runs(
            repo, branch, token, wanted, args.wait, branch_head_sha, args.allow_stale
        )
        release = get_api("/repos/%s/releases/latest" % repo, token, allow_404=True)
        pages = get_api("/repos/%s/pages" % repo, token, allow_404=True)
        checks = []
        if args.url:
            base = normalize_url(args.url)
            checks.append(probe_url(base, args.timeout))
            for asset in args.asset:
                checks.append(probe_url(urllib.parse.urljoin(base, asset), args.timeout))
    except FatalError as exc:
        if args.json:
            print(json.dumps({"schema_version": SCHEMA_VERSION, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print("error: %s" % exc, file=sys.stderr)
        return 2

    green_ok = bool(workflows)
    for wf in workflows:
        if wf["status"] != "completed":
            green_ok = False
        elif wf["conclusion"] not in ("success", "neutral", "skipped"):
            green_ok = False
        if branch_head_sha and not args.allow_stale and wf.get("head_matches_branch") is not True:
            green_ok = False
    urls_ok = all(c["ok"] for c in checks)
    ok = urls_ok and (green_ok or not args.require_green)
    exit_code = 0 if ok else 1

    result = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "verify_ship", "version": TOOL_VERSION, "supported_python": ">=3.9"},
        "generated_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "ok": ok,
        "exit_code": exit_code,
        "repo": {
            "full_name": repo_data.get("full_name"),
            "default_branch": repo_data.get("default_branch"),
            "private": repo_data.get("private"),
            "html_url": repo_data.get("html_url"),
            "homepage": repo_data.get("homepage"),
        },
        "branch": branch,
        "branch_head_sha": branch_head_sha,
        "allow_stale": args.allow_stale,
        "auth": {"authenticated": bool(token), "source": auth_source},
        "workflows": workflows,
        "workflows_green": green_ok,
        "release": None
        if not release
        else {"tag_name": release.get("tag_name"), "html_url": release.get("html_url"), "published_at": release.get("published_at")},
        "pages": None
        if not pages
        else {"html_url": pages.get("html_url"), "build_type": pages.get("build_type"), "https_enforced": pages.get("https_enforced")},
        "checks": checks,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("repo: %s (branch %s, default %s)" % (repo, branch, repo_data.get("default_branch")))
        print("head: %s (allow_stale=%s)" % ((branch_head_sha or "unknown")[:7], args.allow_stale))
        print("auth: %s" % ("authenticated via %s" % auth_source if token else "unauthenticated"))
        print("workflows:")
        if not workflows:
            print("  (none)")
        for wf in workflows:
            stale = " STALE" if branch_head_sha and not args.allow_stale and wf.get("head_matches_branch") is not True else ""
            detail = " (%s)" % wf["detail"] if wf.get("detail") else ""
            print(
                "  %-22s %-10s %-8s %-21s %s %s%s"
                % (
                    wf["path"] or wf["name"],
                    wf["event"] or "-",
                    wf["status"],
                    (wf["conclusion"] or "-") + stale,
                    (wf["head_sha"] or "-")[:7],
                    wf["html_url"] or "",
                    detail,
                )
            )
        print("release: %s" % (result["release"]["tag_name"] + " " + (result["release"]["html_url"] or "") if result["release"] else "none"))
        print("pages: %s" % ("%s (%s)" % (result["pages"]["html_url"], result["pages"]["build_type"]) if result["pages"] else "not enabled / not accessible"))
        for chk in checks:
            print("probe: %s %s %s %s" % (chk["status"] if chk["status"] is not None else "ERR", chk["bytes"] or 0, chk["content_type"] or "", chk["url"]))
            if chk["error"]:
                print("  error: %s" % chk["error"])
        print("result: %s (exit %d)" % ("OK" if ok else "FAILED", exit_code))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())