from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import verify_ship as vs


def make_run(path=".github/workflows/ci.yml", name="CI", sha="abc", status="completed", conclusion="success", created="2026-12-20T01:00:00Z"):
    return {
        "workflow_id": 1,
        "name": name,
        "path": path,
        "event": "push",
        "status": status,
        "conclusion": conclusion,
        "head_sha": sha,
        "run_number": 3,
        "html_url": "https://github.example/run/3",
        "updated_at": created,
        "created_at": created,
    }


class MatchingTests(unittest.TestCase):
    def test_matches_filename_name_and_path(self):
        wf = {"name": "CI", "path": ".github/workflows/ci.yml"}
        self.assertTrue(vs.matches_filter(wf, "ci.yml"))
        self.assertTrue(vs.matches_filter(wf, "CI"))
        self.assertTrue(vs.matches_filter(wf, ".github/workflows/ci.yml"))
        self.assertTrue(vs.matches_filter(wf, "workflows/ci.yml"))
        self.assertFalse(vs.matches_filter(wf, "pages.yml"))

    def test_summarize_run_compares_branch_head(self):
        entry = vs.summarize_run(make_run(sha="abc"), "abc")
        self.assertTrue(entry["head_matches_branch"])
        self.assertFalse(vs.summarize_run(make_run(sha="abc"), "def")["head_matches_branch"])
        self.assertIsNone(vs.summarize_run(make_run(sha="abc"), None)["head_matches_branch"])

    def test_placeholder_marks_stale_when_head_known(self):
        entry = vs.placeholder_entry("nope.yml", "workflow_not_found", "missing", "abc")
        self.assertFalse(entry["head_matches_branch"])
        self.assertIsNone(vs.placeholder_entry("nope.yml", "missing", "missing")["head_matches_branch"])


class FetchTests(unittest.TestCase):
    @mock.patch.object(vs, "get_api")
    @mock.patch.object(vs, "resolve_workflows")
    def test_filtered_fetch_uses_workflow_runs_endpoint(self, resolve, get_api):
        resolve.return_value = ([{"id": 1, "name": "CI", "path": ".github/workflows/ci.yml"}], [])
        get_api.return_value = {"workflow_runs": [make_run()]}
        entries = vs.fetch_latest_runs("o/r", "main", "tok", ["ci.yml"], 0, "abc", False)
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["head_matches_branch"])
        self.assertIn("/actions/workflows/1/runs?branch=main", get_api.call_args[0][0])

    @mock.patch.object(vs, "get_api")
    @mock.patch.object(vs, "resolve_workflows")
    def test_filtered_workflow_without_runs_reports_no_runs(self, resolve, get_api):
        resolve.return_value = ([{"id": 2, "name": "Pages", "path": ".github/workflows/pages.yml"}], [])
        get_api.return_value = {"workflow_runs": []}
        entries = vs.fetch_latest_runs("o/r", "main", "tok", ["pages.yml"], 0, "abc", True)
        self.assertEqual(entries[0]["status"], "no_runs")
        self.assertEqual(entries[0]["conclusion"], "no_runs")

    @mock.patch.object(vs, "get_api")
    @mock.patch.object(vs, "resolve_workflows", return_value=([], ["nope.yml"]))
    def test_unknown_workflow_is_reported_missing(self, _resolve, _get_api):
        entries = vs.fetch_latest_runs("o/r", "main", "tok", ["nope.yml"], 0, "abc", False)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["status"], "workflow_not_found")

    @mock.patch.object(vs, "get_api")
    def test_unfiltered_dedupes_and_sorts_latest_per_workflow(self, get_api):
        get_api.return_value = {
            "workflow_runs": [
                make_run(path=".github/workflows/ci.yml", name="CI", created="2026-12-20T03:00:00Z"),
                make_run(path=".github/workflows/ci.yml", name="CI", created="2026-12-20T01:00:00Z"),
                make_run(path=".github/workflows/pages.yml", name="Pages", created="2026-12-20T02:00:00Z"),
            ]
        }
        entries = vs.fetch_latest_runs("o/r", "main", "tok", [], 0, "abc", False)
        self.assertEqual([e["path"] for e in entries], [".github/workflows/ci.yml", ".github/workflows/pages.yml"])
        self.assertEqual(entries[0]["updated_at"], "2026-12-20T03:00:00Z")

    @mock.patch.object(vs, "resolve_workflows", return_value=([{"id": 1, "name": "CI", "path": ".github/workflows/ci.yml"}], []))
    @mock.patch.object(vs, "get_api")
    def test_stale_run_waits_then_marks_mismatch_when_no_new_run(self, get_api, _resolve):
        get_api.return_value = {"workflow_runs": [make_run(sha="old")]}
        entries = vs.fetch_latest_runs("o/r", "main", "tok", ["ci.yml"], 0, "new", False)
        self.assertFalse(entries[0]["head_matches_branch"])
        self.assertEqual(entries[0]["head_sha"], "old")

    @mock.patch.object(vs, "resolve_workflows", return_value=([{"id": 1, "name": "CI", "path": ".github/workflows/ci.yml"}], []))
    @mock.patch.object(vs, "get_api")
    def test_allow_stale_accepts_old_head_for_reporting(self, get_api, _resolve):
        get_api.return_value = {"workflow_runs": [make_run(sha="old")]}
        entries = vs.fetch_latest_runs("o/r", "main", "tok", ["ci.yml"], 0, "new", True)
        self.assertFalse(entries[0]["head_matches_branch"])
        self.assertEqual(entries[0]["conclusion"], "success")


class ProbeTests(unittest.TestCase):
    def test_normalize_url(self):
        self.assertEqual(vs.normalize_url("https://example.test"), "https://example.test/")
        self.assertEqual(vs.normalize_url("https://example.test/"), "https://example.test/")

    def test_probe_url_success(self):
        class FakeResponse:
            status = 200
            headers = {"Content-Type": "text/css"}

            def read(self):
                return b"abc"

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with mock.patch("urllib.request.urlopen", return_value=FakeResponse()):
            result = vs.probe_url("https://example.test/a.css", 5)
        self.assertTrue(result["ok"])
        self.assertEqual(result["bytes"], 3)
        self.assertEqual(result["content_type"], "text/css")


class MainTests(unittest.TestCase):
    def fake_get_api(self, path, token, allow_404=False):
        if path == "/repos/o/r":
            return {"full_name": "o/r", "default_branch": "main", "private": False, "html_url": "https://github.com/o/r", "homepage": ""}
        if path == "/repos/o/r/git/ref/heads/main":
            return {"object": {"sha": "abc"}}
        if path.startswith("/repos/o/r/actions/workflows?per_page=100"):
            return {"workflows": [{"id": 1, "name": "CI", "path": ".github/workflows/ci.yml"}]}
        if "/actions/workflows/1/runs" in path:
            return {"workflow_runs": [self.run]}
        if path.endswith("/releases/latest") or path.endswith("/pages"):
            return None
        raise AssertionError("unexpected path " + path)

    def invoke(self, args):
        buf = io.StringIO()
        with mock.patch.object(vs, "resolve_token", return_value=("tok", "env:test")), mock.patch.object(
            vs, "get_api", side_effect=self.fake_get_api
        ), mock.patch.object(
            vs, "probe_url", return_value={"url": "https://example.test/", "ok": True, "status": 200, "content_type": "text/html", "bytes": 10, "error": None}
        ), contextlib.redirect_stdout(buf):
            code = vs.main(args)
        return code, buf.getvalue()

    def test_green_run_with_url_and_asset_exits_0(self):
        self.run = make_run(sha="abc")
        code, out = self.invoke(["--repo", "o/r", "--workflow", "ci.yml", "--url", "https://example.test", "--asset", "a.css", "--require-green", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertTrue(data["workflows_green"])
        self.assertEqual(data["branch_head_sha"], "abc")
        self.assertEqual(len(data["checks"]), 2)

    def test_stale_run_fails_require_green(self):
        self.run = make_run(sha="old")
        code, out = self.invoke(["--repo", "o/r", "--workflow", "ci.yml", "--require-green", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(data["ok"])
        self.assertFalse(data["workflows_green"])
        self.assertFalse(data["workflows"][0]["head_matches_branch"])

    def test_allow_stale_passes_require_green(self):
        self.run = make_run(sha="old")
        code, out = self.invoke(["--repo", "o/r", "--workflow", "ci.yml", "--require-green", "--allow-stale", "--json"])
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(data["workflows_green"])
        self.assertTrue(data["allow_stale"])

    def test_invalid_repo_returns_2(self):
        code = vs.main(["--repo", "invalid"])
        self.assertEqual(code, 2)

    def test_api_fatal_error_returns_2_json(self):
        buf = io.StringIO()
        with mock.patch.object(vs, "resolve_token", return_value=("tok", "env:test")), mock.patch.object(
            vs, "get_api", side_effect=vs.FatalError("boom")
        ), contextlib.redirect_stdout(buf):
            code = vs.main(["--repo", "o/r", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(buf.getvalue())["error"], "boom")


if __name__ == "__main__":
    unittest.main()