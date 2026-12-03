"""Regression tests for README workflow documentation."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"


class TestReadmeDocs(unittest.TestCase):
    def readme_text(self) -> str:
        return README.read_text(encoding="utf-8")

    def test_wave_release_uses_saved_launch_receipt(self) -> None:
        text = self.readme_text()
        self.assertIn("<plan-workspace>/wave<K>-launch-manifest.json", text)
        self.assertIn("<plan-workspace>/wave<K>-release-manifest.json", text)
        self.assertIn("complete launch JSON receipt", text)
        self.assertIn("`results`", text)
        self.assertIn("`dispatch_id`", text)
        self.assertIn("`tab_anchor_handle`", text)

        release_block_start = text.index("hod_orchestrate.py release-wave")
        release_block_end = text.index("```", release_block_start)
        release_block = text[release_block_start:release_block_end]
        self.assertIn("<plan-workspace>/wave<K>-release-manifest.json", release_block)
        self.assertNotIn("<plan-workspace>/wave<K>-launch-manifest.json", release_block)

    def test_wave_manifest_documents_explicit_implementer_permission_mode(self) -> None:
        self.assertIn('"permission_mode": "dangerous"', self.readme_text())

    def test_soul_append_sets_a_hermes_home_fallback(self) -> None:
        text = self.readme_text()
        windows_fallback = 'HERMES_HOME="${HERMES_HOME:-${LOCALAPPDATA:+$LOCALAPPDATA/hermes}}"'
        posix_fallback = 'HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"'
        self.assertIn(windows_fallback, text)
        self.assertIn(posix_fallback, text)
        self.assertLess(text.index(windows_fallback), text.index("awk '/^```markdown$/"))
        self.assertLess(text.index(posix_fallback), text.index("awk '/^```markdown$/"))

    def test_auto_trust_troubleshooting_uses_a_complete_subcommand(self) -> None:
        row = next(
            line for line in self.readme_text().splitlines()
            if 'blockedReason: "agent-trust-workspace"' in line
        )
        self.assertIn("hod_orchestrate.py launch --auto-trust", row)
        self.assertNotIn("hod_orchestrate.py --auto-trust", row)


if __name__ == "__main__":
    unittest.main()
