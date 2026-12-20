from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkillMetadataTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "SKILL.md").read_text(encoding="utf-8")

    def test_frontmatter_only_has_name_and_description(self):
        self.assertTrue(self.text.startswith("---\n"))
        block = self.text.split("---", 2)[1]
        keys = [line.split(":", 1)[0].strip() for line in block.splitlines() if line.strip() and not line.startswith(" ")]
        self.assertEqual(sorted(keys), ["description", "name"])
        self.assertIn("name: muse-github-ship", block)
        desc_line = next(line for line in block.splitlines() if line.startswith("description:"))
        desc = desc_line.split(":", 1)[1].strip()
        self.assertNotIn(": ", desc, "unquoted YAML description must not contain ': '")
        self.assertGreater(len(desc), 80)
        self.assertLessEqual(len(desc), 1024)

    def test_referenced_files_exist_and_no_placeholders(self):
        for rel in (
            "references/review-checklist.md",
            "references/github-ship.md",
            "references/secrets.md",
            "scripts/verify_ship.py",
            "scripts/ship_remote.py",
            "scripts/scan_secrets.py",
            "tests/",
        ):
            self.assertIn(rel, self.text)
            self.assertTrue((ROOT / rel).exists(), rel)
        self.assertNotIn("TODO", self.text)
        declared = re.search(r"版本：(\d+\.\d+\.\d+)", self.text)
        self.assertIsNotNone(declared, "SKILL.md must declare 版本：X.Y.Z")
        for script in sorted((ROOT / "scripts").glob("*.py")):
            tool_version = re.search(r'TOOL_VERSION\s*=\s*"([^"]+)"', script.read_text(encoding="utf-8"))
            self.assertIsNotNone(tool_version, script.name)
            self.assertEqual(tool_version.group(1), declared.group(1), script.name)
        for path in [ROOT / "SKILL.md"] + sorted((ROOT / "references").glob("*.md")) + sorted((ROOT / "scripts").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("repo-audit-ship", text, path.name)
            self.assertNotIn("muse-ai-ui-ship", text, path.name)

    def test_all_python_files_compile(self):
        for path in sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "tests").glob("*.py")):
            compile(path.read_text(encoding="utf-8"), str(path), "exec")

    def test_reference_docs_have_headings_and_toc(self):
        for path in sorted((ROOT / "references").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# "), path.name)
            self.assertIn("## 目录", text)
            self.assertNotIn("TODO", text)

    def test_no_accidental_space_between_number_and_chinese_in_user_notes(self):
        # Guard the one style rule that is easy to regress in prose added to this skill.
        for path in [ROOT / "SKILL.md"] + sorted((ROOT / "references").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\d\s+(年|月|日|个|条|批|次|版)", text), path.name)


if __name__ == "__main__":
    unittest.main()
