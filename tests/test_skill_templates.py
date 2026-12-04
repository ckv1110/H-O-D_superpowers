"""Structural tests for the progressive-disclosure Orca Devin skill templates."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skill" / "orca-devin-superpowers"
SKILL_TEMPLATE = SKILL_DIR / "SKILL.md.tmpl"
REFERENCES_DIR = SKILL_DIR / "references"

ALLOWED_PLACEHOLDERS = {
    "{{DEVIN_WORKER_DIR}}",
    "{{PYTHON_CMD}}",
    "{{HERMES_SCRATCH_EXAMPLE}}",
}

CONTRACT_NAMES = (
    "orca-swe-medium.md",
    "orca-swe-high.md",
    "orca-swe-xhigh.md",
    "orca-swe-max.md",
    "orca-swe-fix.md",
    "orca-swe-review.md",
    "orca-swe-reverify.md",
    "orca-swe-final-review.md",
    "orca-swe-plan-audit.md",
)

REFERENCE_NAMES = (
    "preflight.md",
    "fix-loop.md",
    "final-review.md",
    "parallel-waves.md",
)


class TestSkillTemplates(unittest.TestCase):
    def skill_text(self) -> str:
        return SKILL_TEMPLATE.read_text(encoding="utf-8")

    def reference_text(self, name: str) -> str:
        return (REFERENCES_DIR / f"{name}.tmpl").read_text(encoding="utf-8")

    def assert_only_allowed_placeholders(self, text: str, path: Path) -> None:
        placeholders = set(re.findall(r"\{\{[^{}]+\}\}", text))
        self.assertLessEqual(
            placeholders,
            ALLOWED_PLACEHOLDERS,
            f"{path} contains unsupported placeholders: {sorted(placeholders - ALLOWED_PLACEHOLDERS)}",
        )

    def assert_no_forbidden_values(self, text: str, path: Path) -> None:
        self.assertIsNone(re.search(r"(?:C:/Users/|/Users/)[A-Za-z0-9_.-]+", text), path)
        self.assertIsNone(re.search(r"org-[0-9a-f]{20,}", text), path)

    def test_skill_template_exists_and_is_within_size_budget(self) -> None:
        self.assertTrue(SKILL_TEMPLATE.is_file())
        raw = SKILL_TEMPLATE.read_bytes()
        normalized_lf = raw.replace(b"\r\n", b"\n")
        self.assertLessEqual(len(normalized_lf), 11200)
        self.assertLess(len(normalized_lf) + normalized_lf.count(b"\n"), 12000)

    def test_skill_template_preserves_required_frontmatter(self) -> None:
        text = self.skill_text()
        for marker in (
            "name: orca-devin-superpowers",
            "description:",
            "version: 2.0.0",
            "hermes:",
            "tags:",
        ):
            self.assertIn(marker, text)

    def test_skill_template_references_helpers_contracts_and_references(self) -> None:
        text = self.skill_text()
        for marker in (
            "write_worker_spec.py",
            "review_package.py",
            "hod_orchestrate.py",
            *CONTRACT_NAMES,
            *(f"references/{name}" for name in REFERENCE_NAMES),
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_skill_template_has_no_duplicate_instructions_section(self) -> None:
        self.assertNotIn("## Instructions", self.skill_text())

    def test_skill_template_has_only_supported_placeholders_and_no_forbidden_values(self) -> None:
        text = self.skill_text()
        self.assert_only_allowed_placeholders(text, SKILL_TEMPLATE)
        self.assert_no_forbidden_values(text, SKILL_TEMPLATE)

    def test_reference_templates_exist_and_are_non_empty(self) -> None:
        for name in REFERENCE_NAMES:
            path = REFERENCES_DIR / f"{name}.tmpl"
            with self.subTest(reference=path.name):
                self.assertTrue(path.is_file())
                self.assertGreater(len(path.read_text(encoding="utf-8").strip()), 0)

    def test_reference_templates_have_only_supported_placeholders_and_no_forbidden_values(self) -> None:
        for name in REFERENCE_NAMES:
            path = REFERENCES_DIR / f"{name}.tmpl"
            with self.subTest(reference=path.name):
                text = self.reference_text(name)
                self.assert_only_allowed_placeholders(text, path)
                self.assert_no_forbidden_values(text, path)

    def test_placeholder_scanner_catches_lowercase_tokens(self) -> None:
        with self.assertRaises(AssertionError):
            self.assert_only_allowed_placeholders("Use {{python_cmd}} here", Path("sample.md.tmpl"))

    def test_preflight_audit_returns_output_in_worker_done_body(self) -> None:
        text = self.reference_text("preflight.md")
        self.assertNotIn("or a report file", text)
        self.assertIn("returns its full output in `worker_done --body`", text)
        self.assertIn("<plan-workspace>/preflight-audit.md", text)

    def test_preflight_audit_covers_plan_and_spec_with_suggested_improvements(self) -> None:
        text = self.reference_text("preflight.md")
        self.assertIn("audit both the plan and the spec", text)
        self.assertIn("### Suggested Plan Improvements", text)
        self.assertIn("### Suggested Spec Improvements", text)
        self.assertIn("### Spec Gaps", text)
        self.assertIn("not only achieve the goal better but also enhance it", text)

    def test_parallel_waves_documents_grid_launch_and_wave_release(self) -> None:
        text = self.reference_text("parallel-waves.md")
        self.assertIn("--layout grid", text)
        self.assertIn("release-wave --close-tab", text)
        self.assertIn("complete launch JSON receipt", text)
        self.assertIn("<plan-workspace>/wave<K>-release-manifest.json", text)
        self.assertIn("`results`", text)
        self.assertIn("`tab_anchor_handle`", text)

        release_block_start = text.index("release-wave --close-tab")
        release_block_end = text.index("```", release_block_start)
        release_block = text[release_block_start:release_block_end]
        self.assertIn("<plan-workspace>/wave<K>-release-manifest.json", release_block)
        self.assertNotIn("<plan-workspace>/wave<K>-manifest.json", release_block)

    def test_final_review_instructs_oversized_package_handling(self) -> None:
        text = self.reference_text("final-review.md")
        self.assertIn("Check the generated package size", text)
        self.assertIn("--max-diff-bytes", text)
        self.assertIn("supplemental packages", text)

    def test_reviewer_launch_uses_normal_permission_mode(self) -> None:
        text = self.skill_text()
        self.assertIn("config.reviewer.json --model swe-2-1-high --permission-mode normal", text)
        self.assertNotIn("config.reviewer.json --model swe-2-1-high --permission-mode dangerous", text)

    def test_implementer_launch_commands_use_explicit_dangerous_permission_mode(self) -> None:
        text = self.skill_text()
        self.assertIn(
            "hod_orchestrate.py launch --worktree <selector> --title <title> "
            "--config {{DEVIN_WORKER_DIR}}/config.implementer.json --model swe-2-1-<tier> "
            "--permission-mode dangerous --task <task_id> --json",
            text,
        )
        self.assertIn(
            "devin --config {{DEVIN_WORKER_DIR}}/config.implementer.json "
            "--model swe-2-1-high --permission-mode dangerous",
            text,
        )
        self.assertIn('"permission_mode": "dangerous"', self.reference_text("parallel-waves.md"))


if __name__ == "__main__":
    unittest.main()
