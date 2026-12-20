#!/usr/bin/env python3
"""Scan a project for credentials before the first push.

Exit codes:
    0  scanned successfully, no findings
    1  at least one finding
    2  invalid input (path missing, nothing scannable)

Standard library only. The built-in patterns always run; when the gitleaks
binary is on PATH it is used as a second engine (it needs a git repository).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL_NAME = "scan_secrets"
TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = 1
SUPPORTED_PYTHON = ">=3.9"

IGNORE_MARKER = "secret-scan-ignore"
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}

# (rule, pattern, group index of the secret itself or None for the whole match)
PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"), None),
    (
        "github-token",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{22,}\b"),
        None,
    ),
    ("aws-access-key-id", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), None),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), None),
    (
        "bearer-token",
        re.compile(r"(?i)\bauthorization\s*[:=]\s*[\"']?bearer\s+([A-Za-z0-9._\-]{20,})"),
        1,
    ),
    (
        "generic-assignment",
        re.compile(r"(?i)\b(?:api[_-]?key|secret|token|passwd|password)\b\s*[:=]\s*[\"']([^\"'\s]{16,})[\"']"),
        1,
    ),
]


def redact(text: str) -> str:
    """Keep enough of the value to recognise it, never enough to reuse it."""
    if len(text) <= 8:
        return text[:2] + "*" * max(len(text) - 2, 1)
    return text[:4] + "*" * (len(text) - 6) + text[-2:]


def iter_files(paths):
    seen = set()
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            raise FileNotFoundError(raw)
        if path.is_file():
            candidates = [path]
        else:
            candidates = []
            for root, dirs, files in os.walk(path):
                dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS)
                for name in sorted(files):
                    candidates.append(Path(root) / name)
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if resolved in seen:
                continue
            seen.add(resolved)
            yield candidate


def scan_file(path: Path, max_bytes: int, self_path: Path):
    """Return (findings, skip_reason)."""
    try:
        resolved = path.resolve()
    except OSError:
        return [], "unreadable"
    if resolved == self_path:
        return [], "self"
    try:
        data = path.read_bytes()
    except OSError:
        return [], "unreadable"
    if len(data) > max_bytes:
        return [], "too-large"
    if b"\0" in data[:8192]:
        return [], "binary"
    text = data.decode("utf-8", "replace")
    findings = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if IGNORE_MARKER in line:
            continue
        for rule, pattern, group in PATTERNS:
            for match in pattern.finditer(line):
                secret = match.group(group) if group else match.group(0)
                preview = "<private key header>" if rule == "private-key" else redact(secret)
                findings.append(
                    {"path": str(path), "line": lineno, "rule": rule, "match": preview}
                )
    return findings, None


def run_gitleaks(root: Path):
    """Return (engine info, findings). Never raises."""
    exe = shutil.which("gitleaks")
    if not exe:
        return {"available": False, "used": False, "error": None}, []
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "gitleaks.json"
        cmd = [
            exe, "detect", "--source", str(root), "--no-banner", "--redact",
            "--report-format", "json", "--report-path", str(report),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"available": True, "used": False, "error": str(exc)}, []
        if not report.exists():
            detail = (proc.stderr or proc.stdout or "").strip()[:400]
            return {"available": True, "used": False, "error": detail or "no report"}, []
        try:
            payload = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"available": True, "used": False, "error": str(exc)}, []
    findings = []
    for item in payload or []:
        findings.append(
            {
                "path": item.get("File") or "",
                "line": item.get("StartLine") or 0,
                "rule": "gitleaks:" + str(item.get("RuleID") or "unknown"),
                "match": redact(str(item.get("Secret") or "")),
            }
        )
    return {"available": True, "used": True, "error": None}, findings


def emit(result: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if result.get("error"):
            print("scan_secrets: " + result["error"])
        for finding in result["findings"]:
            print("{path}:{line}: [{rule}] {match}".format(**finding))
        print(
            "scanned {0} files, {1} findings".format(result["scanned_files"], len(result["findings"]))
        )
        if result["findings"]:
            print("rotate the credential first, then decide on history; see references/secrets.md")
    return result["exit_code"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scan files for credentials before pushing.")
    parser.add_argument("paths", nargs="*", default=["."], help="files or directories (default: .)")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--max-file-size", type=int, default=2 * 1024 * 1024, help="skip larger files")
    parser.add_argument("--no-gitleaks", action="store_true", help="built-in patterns only")
    parser.add_argument("--version", action="version", version="%(prog)s " + TOOL_VERSION)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    paths = args.paths or ["."]
    result = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION, "supported_python": SUPPORTED_PYTHON},
        "ok": False,
        "exit_code": 2,
        "scanned_files": 0,
        "skipped": {},
        "findings": [],
        "engines": {"builtin": True, "gitleaks": {"available": False, "used": False, "error": None}},
    }
    try:
        files = list(iter_files(paths))
    except FileNotFoundError as exc:
        result["error"] = "path not found: {0}".format(exc.args[0])
        return emit(result, args.json)

    self_path = Path(__file__).resolve()
    for path in files:
        findings, reason = scan_file(path, args.max_file_size, self_path)
        if reason:
            result["skipped"][reason] = result["skipped"].get(reason, 0) + 1
            continue
        result["scanned_files"] += 1
        result["findings"].extend(findings)

    if not args.no_gitleaks:
        info, extra = run_gitleaks(Path(paths[0]))
        result["engines"]["gitleaks"] = info
        result["findings"].extend(extra)

    if result["scanned_files"] == 0:
        result["error"] = "nothing scannable"
        result["exit_code"] = 2
    else:
        result["exit_code"] = 1 if result["findings"] else 0
        result["ok"] = result["exit_code"] == 0
    return emit(result, args.json)


if __name__ == "__main__":
    sys.exit(main())
