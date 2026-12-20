#!/usr/bin/env python3
"""Guarded GitHub ship mutations for muse-github-ship.

Dry-run by default: GET requests may run to inspect current state, but POST,
PUT, PATCH and repo/Pages/release/homepage changes are only sent when --apply
is set. Python >= 3.9, standard library only. Never prints the token.
Exit codes: 0 = all requested actions succeeded or were already satisfied;
1 = a remote action failed; 2 = configuration, authentication or network error.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
import urllib.parse
from pathlib import Path

import verify_ship as vs

TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Guarded GitHub Pages/release/homepage mutations (dry-run unless --apply)")
    parser.add_argument("--repo", required=True, help="owner/repo")
    parser.add_argument("--branch", help="branch for workflow dispatch (default: repo default branch)")
    pages = parser.add_argument_group("actions")
    pages.add_argument("--create-repo", action="store_true", help="create owner/repo if it does not exist yet (uses --visibility)")
    pages.add_argument("--visibility", choices=("private", "public"), default="private", help="visibility for --create-repo (default: private)")
    pages.add_argument("--repo-description", help="optional description for --create-repo")
    pages.add_argument("--ensure-pages", action="store_true", help="enable Pages with GitHub Actions workflow builds")
    pages.add_argument("--dispatch-workflow", metavar="NAME", help="trigger a workflow_dispatch workflow, e.g. pages.yml")
    pages.add_argument("--create-release", metavar="TAG", help="create a GitHub Release for TAG")
    pages.add_argument("--set-homepage", metavar="URL", help="set repository homepage URL")
    rel = parser.add_argument_group("release options")
    rel.add_argument("--release-title", help="release title (default: tag)")
    rel.add_argument("--release-body", help="release notes text")
    rel.add_argument("--release-body-file", help="UTF-8 file with release notes")
    rel.add_argument("--prerelease", action="store_true", help="mark the release as prerelease")
    rel.add_argument("--update-release", action="store_true", help="update the existing release when TAG already has one")
    parser.add_argument("--apply", action="store_true", help="actually send POST/PUT/PATCH requests; without it everything is dry-run")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--token-env", default="GITHUB_TOKEN", help="environment variable holding a GitHub token")
    parser.add_argument("--version", action="version", version="%(prog)s " + TOOL_VERSION)
    return parser


def action_record(action: str, method: str, path: str, status: str, http_status=None, detail=None, body=None) -> dict:
    return {
        "action": action,
        "method": method,
        "path": path,
        "status": status,
        "http_status": http_status,
        "detail": detail,
        "body": body,
    }


def quote_segment(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo = args.repo.strip()
    if repo.count("/") != 1 or not all(repo.split("/")):
        print("error: --repo must be owner/repo", file=sys.stderr)
        return 2
    if not any([args.create_repo, args.ensure_pages, args.dispatch_workflow, args.create_release, args.set_homepage]):
        print("error: choose at least one action (--create-repo, --ensure-pages, --dispatch-workflow, --create-release, --set-homepage)", file=sys.stderr)
        return 2

    actions: list[dict] = []
    ok = True
    try:
        token, auth_source = vs.resolve_token(args.token_env)
        repo_data = vs.get_api("/repos/%s" % repo, token, allow_404=True)
        if repo_data is None and not args.create_repo:
            raise vs.FatalError("repository %s not found; pass --create-repo to create it first" % repo)
        branch = args.branch or (repo_data or {}).get("default_branch") or "main"

        def execute(action_name: str, method: str, path: str, body=None, ok_statuses=(200, 201, 204), detail=None) -> bool:
            nonlocal ok
            if not args.apply:
                actions.append(action_record(action_name, method, path, "planned", detail=detail or "dry-run; pass --apply to send", body=body))
                return True
            status, _, data = vs.api_request(method, vs.API_ROOT + path, token, body)
            passed = status in ok_statuses
            message = data.get("message") if isinstance(data, dict) else None
            actions.append(
                action_record(
                    action_name,
                    method,
                    path,
                    "applied" if passed else "failed",
                    http_status=status,
                    detail=detail if passed else (message or detail or "unexpected HTTP status"),
                    body=body,
                )
            )
            if not passed:
                ok = False
            return passed

        if args.create_repo:
            if repo_data is not None:
                actions.append(action_record("create_repo", "GET", "/repos/%s" % repo, "noop", http_status=200, detail="repository already exists"))
            else:
                owner, name = repo.split("/", 1)
                user = vs.get_api("/user", token, allow_404=True) or {}
                login = user.get("login") or ""
                endpoint = "/user/repos" if login.lower() == owner.lower() else "/orgs/%s/repos" % quote_segment(owner)
                body = {"name": name, "private": args.visibility != "public", "auto_init": False}
                if args.repo_description:
                    body["description"] = args.repo_description
                execute(
                    "create_repo",
                    "POST",
                    endpoint,
                    body,
                    ok_statuses=(201,),
                    detail="create repository %s (%s)" % (repo, args.visibility),
                )

        if args.ensure_pages:
            pages = vs.get_api("/repos/%s/pages" % repo, token, allow_404=True)
            if pages is None:
                execute(
                    "ensure_pages",
                    "POST",
                    "/repos/%s/pages" % repo,
                    {"build_type": "workflow"},
                    ok_statuses=(200, 201, 204, 409),
                    detail="Pages not enabled; enable workflow build_type",
                )
            elif pages.get("build_type") != "workflow":
                execute(
                    "ensure_pages",
                    "PUT",
                    "/repos/%s/pages" % repo,
                    {"build_type": "workflow"},
                    ok_statuses=(200, 204),
                    detail="switch Pages build_type from %s to workflow" % pages.get("build_type"),
                )
            else:
                actions.append(action_record("ensure_pages", "GET", "/repos/%s/pages" % repo, "noop", http_status=200, detail="already uses workflow builds"))

        if args.dispatch_workflow:
            wf_name = args.dispatch_workflow.strip()
            path = "/repos/%s/actions/workflows/%s/dispatches" % (repo, quote_segment(wf_name))
            execute(
                "dispatch_workflow",
                "POST",
                path,
                {"ref": branch},
                ok_statuses=(204,),
                detail="dispatch %s on %s" % (wf_name, branch),
            )

        if args.create_release:
            tag = args.create_release.strip()
            title = args.release_title or tag
            body_text = args.release_body
            if args.release_body_file:
                try:
                    body_text = Path(args.release_body_file).read_text(encoding="utf-8")
                except OSError as exc:
                    raise vs.FatalError("cannot read release body file: %s" % exc) from exc
            if body_text is None:
                body_text = ""
            tag_path = "/repos/%s/releases/tags/%s" % (repo, quote_segment(tag))
            status, _, existing = vs.api_request("GET", vs.API_ROOT + tag_path, token)
            if status == 200 and isinstance(existing, dict) and existing.get("id"):
                release_id = existing["id"]
                if args.update_release:
                    execute(
                        "create_release",
                        "PATCH",
                        "/repos/%s/releases/%s" % (repo, release_id),
                        {"name": title, "body": body_text, "prerelease": bool(args.prerelease)},
                        ok_statuses=(200,),
                        detail="update existing release for %s" % tag,
                    )
                else:
                    actions.append(
                        action_record(
                            "create_release",
                            "GET",
                            tag_path,
                            "noop",
                            http_status=200,
                            detail="release already exists for %s; pass --update-release to update its notes" % tag,
                        )
                    )
            elif status == 404:
                execute(
                    "create_release",
                    "POST",
                    "/repos/%s/releases" % repo,
                    {
                        "tag_name": tag,
                        "name": title,
                        "body": body_text,
                        "draft": False,
                        "prerelease": bool(args.prerelease),
                    },
                    ok_statuses=(201,),
                    detail="create release %s" % tag,
                )
            else:
                message = existing.get("message") if isinstance(existing, dict) else ""
                raise vs.FatalError("GitHub API GET %s returned HTTP %s: %s" % (tag_path, status, message or "unknown error"))

        if args.set_homepage:
            homepage = args.set_homepage.strip()
            if ((repo_data or {}).get("homepage") or "") == homepage:
                actions.append(action_record("set_homepage", "GET", "/repos/%s" % repo, "noop", http_status=200, detail="homepage already set"))
            else:
                execute(
                    "set_homepage",
                    "PATCH",
                    "/repos/%s" % repo,
                    {"homepage": homepage},
                    ok_statuses=(200,),
                    detail="set homepage to %s" % homepage,
                )
    except vs.FatalError as exc:
        if args.json:
            print(json.dumps({"schema_version": SCHEMA_VERSION, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print("error: %s" % exc, file=sys.stderr)
        return 2

    exit_code = 0 if ok else 1
    result = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "ship_remote", "version": TOOL_VERSION, "supported_python": ">=3.9"},
        "generated_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "ok": ok,
        "exit_code": exit_code,
        "apply": bool(args.apply),
        "repo": repo,
        "branch": branch,
        "auth": {"authenticated": bool(token), "source": auth_source},
        "actions": actions,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("repo: %s (branch %s) apply=%s" % (repo, branch, args.apply))
        for item in actions:
            print(
                "  %-18s %-9s %-6s %-4s %s%s"
                % (
                    item["action"],
                    item["status"],
                    item["method"],
                    item["http_status"] if item["http_status"] is not None else "-",
                    item["detail"] or "",
                    " " + item["path"],
                )
            )
        print("result: %s (exit %d)" % ("OK" if ok else "FAILED", exit_code))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())