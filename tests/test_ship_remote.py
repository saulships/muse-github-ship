from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import ship_remote as sr
import verify_ship as vs


class Harness:
    def __init__(self, pages=None, repo_homepage="", api_responses=None, repo_exists=True, user_login="o"):
        self.pages = pages
        self.repo_homepage = repo_homepage
        self.api_responses = dict(api_responses or {})
        self.api_calls = []
        self.repo_exists = repo_exists
        self.user_login = user_login

    def get_api(self, path, token, allow_404=False):
        if path == "/repos/o/r":
            if not self.repo_exists:
                return None
            return {"default_branch": "main", "homepage": self.repo_homepage}
        if path == "/user":
            return {"login": self.user_login}
        if path == "/repos/o/r/pages":
            return self.pages
        raise AssertionError("unexpected get_api path " + path)

    def api_request(self, method, url, token, body=None):
        self.api_calls.append((method, url, body))
        key = (method, url)
        queue = self.api_responses.get(key)
        if not queue:
            raise AssertionError("unexpected api_request %s %s" % (method, url))
        return queue.pop(0)

    def run(self, args):
        buf = io.StringIO()
        with mock.patch.object(vs, "resolve_token", return_value=("tok", "env:test")), mock.patch.object(
            vs, "get_api", side_effect=self.get_api
        ), mock.patch.object(vs, "api_request", side_effect=self.api_request), contextlib.redirect_stdout(buf):
            code = sr.main(args)
        return code, buf.getvalue()


class EnsurePagesTests(unittest.TestCase):
    def test_dry_run_plans_post_without_mutating(self):
        h = Harness(pages=None)
        code, out = h.run(["--repo", "o/r", "--ensure-pages", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertFalse(data["apply"])
        self.assertEqual(h.api_calls, [])
        action = data["actions"][0]
        self.assertEqual(action["method"], "POST")
        self.assertEqual(action["status"], "planned")
        self.assertEqual(action["body"], {"build_type": "workflow"})

    def test_apply_creates_pages(self):
        h = Harness(pages=None, api_responses={("POST", "https://api.github.com/repos/o/r/pages"): [(201, {}, {"build_type": "workflow"})]})
        code, out = h.run(["--repo", "o/r", "--ensure-pages", "--apply", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["actions"][0]["status"], "applied")
        self.assertEqual(h.api_calls, [("POST", "https://api.github.com/repos/o/r/pages", {"build_type": "workflow"})])

    def test_legacy_pages_plans_put(self):
        h = Harness(pages={"build_type": "legacy"})
        code, out = h.run(["--repo", "o/r", "--ensure-pages", "--json"])
        action = json.loads(out)["actions"][0]
        self.assertEqual(code, 0)
        self.assertEqual(action["method"], "PUT")
        self.assertEqual(action["status"], "planned")
        self.assertEqual(h.api_calls, [])

    def test_workflow_pages_is_noop(self):
        h = Harness(pages={"build_type": "workflow"})
        code, out = h.run(["--repo", "o/r", "--ensure-pages", "--json"])
        action = json.loads(out)["actions"][0]
        self.assertEqual(code, 0)
        self.assertEqual(action["status"], "noop")
        self.assertEqual(h.api_calls, [])


class CreateRepoTests(unittest.TestCase):
    def test_dry_run_missing_repo_plans_private_post(self):
        h = Harness(repo_exists=False)
        code, out = h.run(["--repo", "o/r", "--create-repo", "--json"])
        data = json.loads(out)
        action = data["actions"][0]
        self.assertEqual(code, 0)
        self.assertEqual(action["method"], "POST")
        self.assertEqual(action["path"], "/user/repos")
        self.assertEqual(action["body"], {"name": "r", "private": True, "auto_init": False})
        self.assertEqual(h.api_calls, [])

    def test_apply_create_public_repo_in_org(self):
        url = "https://api.github.com/orgs/o/repos"
        h = Harness(
            repo_exists=False,
            user_login="another-user",
            api_responses={("POST", url): [(201, {}, {"full_name": "o/r"})]},
        )
        code, out = h.run(
            ["--repo", "o/r", "--create-repo", "--visibility", "public", "--repo-description", "Muse UI", "--apply", "--json"]
        )
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["actions"][0]["status"], "applied")
        self.assertEqual(h.api_calls, [("POST", url, {"name": "r", "private": False, "auto_init": False, "description": "Muse UI"})])

    def test_existing_repo_is_noop(self):
        h = Harness(repo_exists=True)
        code, out = h.run(["--repo", "o/r", "--create-repo", "--json"])
        action = json.loads(out)["actions"][0]
        self.assertEqual(code, 0)
        self.assertEqual(action["status"], "noop")
        self.assertEqual(h.api_calls, [])

    def test_missing_repo_without_create_flag_returns_2(self):
        h = Harness(repo_exists=False)
        code, out = h.run(["--repo", "o/r", "--ensure-pages", "--json"])
        self.assertEqual(code, 2)
        self.assertIn("not found", json.loads(out)["error"])


class DispatchAndHomepageTests(unittest.TestCase):
    def test_dispatch_dry_run_does_not_post(self):
        h = Harness()
        code, out = h.run(["--repo", "o/r", "--dispatch-workflow", "pages.yml", "--json"])
        action = json.loads(out)["actions"][0]
        self.assertEqual(code, 0)
        self.assertEqual(action["method"], "POST")
        self.assertIn("/actions/workflows/pages.yml/dispatches", action["path"])
        self.assertEqual(h.api_calls, [])

    def test_dispatch_apply_posts_ref(self):
        url = "https://api.github.com/repos/o/r/actions/workflows/pages.yml/dispatches"
        h = Harness(api_responses={("POST", url): [(204, {}, {})]})
        code, _ = h.run(["--repo", "o/r", "--branch", "main", "--dispatch-workflow", "pages.yml", "--apply", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(h.api_calls, [("POST", url, {"ref": "main"})])

    def test_set_homepage_same_is_noop(self):
        h = Harness(repo_homepage="https://o.github.io/r/")
        code, out = h.run(["--repo", "o/r", "--set-homepage", "https://o.github.io/r/", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["actions"][0]["status"], "noop")
        self.assertEqual(h.api_calls, [])

    def test_set_homepage_apply_patches_repo(self):
        url = "https://api.github.com/repos/o/r"
        h = Harness(repo_homepage="", api_responses={("PATCH", url): [(200, {}, {"homepage": "https://o.github.io/r/"})]})
        code, _ = h.run(["--repo", "o/r", "--set-homepage", "https://o.github.io/r/", "--apply", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(h.api_calls, [("PATCH", url, {"homepage": "https://o.github.io/r/"})])


class ReleaseTests(unittest.TestCase):
    def test_existing_release_is_noop_without_update_flag(self):
        url = "https://api.github.com/repos/o/r/releases/tags/v1"
        h = Harness(api_responses={("GET", url): [(200, {}, {"id": 5, "tag_name": "v1"})]})
        code, out = h.run(["--repo", "o/r", "--create-release", "v1", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["actions"][0]["status"], "noop")
        self.assertEqual(len(h.api_calls), 1)

    def test_update_existing_release(self):
        get_url = "https://api.github.com/repos/o/r/releases/tags/v1"
        patch_url = "https://api.github.com/repos/o/r/releases/5"
        h = Harness(
            api_responses={
                ("GET", get_url): [(200, {}, {"id": 5, "tag_name": "v1"})],
                ("PATCH", patch_url): [(200, {}, {"id": 5})],
            }
        )
        code, _ = h.run(["--repo", "o/r", "--create-release", "v1", "--release-body", "notes", "--update-release", "--apply", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(h.api_calls[-1], ("PATCH", patch_url, {"name": "v1", "body": "notes", "prerelease": False}))

    def test_missing_release_dry_run_plans_post_with_body_file(self):
        url = "https://api.github.com/repos/o/r/releases/tags/v2"
        h = Harness(api_responses={("GET", url): [(404, {}, {"message": "Not Found"})]})
        with tempfile.TemporaryDirectory() as tmp:
            body_path = Path(tmp) / "notes.md"
            body_path.write_text("release notes", encoding="utf-8")
            code, out = h.run(
                ["--repo", "o/r", "--create-release", "v2", "--release-title", "Version 2", "--release-body-file", str(body_path), "--json"]
            )
        action = json.loads(out)["actions"][0]
        self.assertEqual(code, 0)
        self.assertEqual(action["method"], "POST")
        self.assertEqual(action["status"], "planned")
        self.assertEqual(action["body"]["tag_name"], "v2")
        self.assertEqual(action["body"]["name"], "Version 2")
        self.assertEqual(action["body"]["body"], "release notes")

    def test_failed_apply_returns_1(self):
        h = Harness(pages=None, api_responses={("POST", "https://api.github.com/repos/o/r/pages"): [(500, {}, {"message": "boom"})]})
        code, out = h.run(["--repo", "o/r", "--ensure-pages", "--apply", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(data["ok"])
        self.assertEqual(data["actions"][0]["detail"], "boom")

    def test_no_action_or_bad_repo_returns_2(self):
        h = Harness()
        code, _ = h.run(["--repo", "o/r"])
        self.assertEqual(code, 2)
        self.assertEqual(sr.main(["--repo", "invalid", "--ensure-pages"]), 2)


if __name__ == "__main__":
    unittest.main()