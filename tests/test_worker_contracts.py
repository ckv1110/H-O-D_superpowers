"""Structural tests for Orca worker contract prompts."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = REPO_ROOT / "worker" / "contracts"

CONTRACT_NAMES = (
    "orca-swe-medium.md",
    "orca-swe-high.md",
    "orca-swe-xhigh.md",
    "orca-swe-max.md",
    "orca-swe-review.md",
    "orca-swe-fix.md",
    "orca-swe-reverify.md",
    "orca-swe-final-review.md",
    "orca-swe-plan-audit.md",
)
IMPLEMENTER_NAMES = (
    "orca-swe-medium.md",
    "orca-swe-high.md",
    "orca-swe-xhigh.md",
    "orca-swe-max.md",
    "orca-swe-fix.md",
)
READ_ONLY_NAMES = (
    "orca-swe-review.md",
    "orca-swe-reverify.md",
    "orca-swe-final-review.md",
    "orca-swe-plan-audit.md",
)


class TestWorkerContracts(unittest.TestCase):
    def contract_text(self, name: str) -> str:
        return (CONTRACTS_DIR / name).read_text(encoding="utf-8")

    def test_all_nine_contracts_exist(self) -> None:
        missing = [name for name in CONTRACT_NAMES if not (CONTRACTS_DIR / name).is_file()]
        self.assertEqual(missing, [])

    def test_each_contract_is_within_line_budget(self) -> None:
        for name in CONTRACT_NAMES:
            with self.subTest(contract=name):
                lines = self.contract_text(name).splitlines()
                self.assertGreater(len(lines), 10)
                self.assertLessEqual(len(lines), 35)

    def test_common_turn_one_stop_rules_and_completion_markers(self) -> None:
        required = (
            "Turn 1",
            "--wait --timeout-ms 600000",
            "worker_done",
            "ls",
            "find",
            "git log",
            ">300",
            "re-reading just-edited",
            "pinned env",
            "subagents",
            "extra process skills",
        )
        for name in CONTRACT_NAMES:
            with self.subTest(contract=name):
                text = self.contract_text(name)
                for marker in required:
                    self.assertIn(marker, text)

    def test_implementer_contracts_include_self_review_and_status_envelope(self) -> None:
        for name in IMPLEMENTER_NAMES:
            with self.subTest(contract=name):
                text = self.contract_text(name)
                self.assertIn("self-review", text.lower())
                self.assertIn("Status: DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT", text)
                self.assertIn("<15", text)

    def test_medium_preserves_opening_line_and_closed_world_scope(self) -> None:
        text = self.contract_text("orca-swe-medium.md")
        self.assertTrue(text.startswith("You are an Orca-dispatched implementation worker"))
        self.assertIn("brief + listed target/test files only", text)
        self.assertIn("unrelated modules/docs", text)

    def test_high_xhigh_max_and_fix_scope_markers(self) -> None:
        self.assertIn("at most one `grep`", self.contract_text("orca-swe-high.md"))
        self.assertIn("full verification once at end", self.contract_text("orca-swe-high.md"))
        self.assertIn("Invariant-scoped reads", self.contract_text("orca-swe-xhigh.md"))
        self.assertIn("`>50` lines", self.contract_text("orca-swe-xhigh.md"))
        self.assertIn("task-N-report.md` FIRST", self.contract_text("orca-swe-max.md"))
        self.assertIn("do not repeat previously failed attempts", self.contract_text("orca-swe-max.md"))
        fix_text = self.contract_text("orca-swe-fix.md")
        self.assertIn("rounds 1-3", fix_text)
        self.assertIn("cited `path:line` slices only", fix_text)
        self.assertIn("regression test per finding", fix_text)
        self.assertIn("covering tests only", fix_text)
        self.assertIn("append", fix_text)

    def test_read_only_contracts_are_explicitly_read_only(self) -> None:
        for name in READ_ONLY_NAMES:
            with self.subTest(contract=name):
                text = self.contract_text(name)
                self.assertIn("read-only", text)
                self.assertIn("do not modify files, git index, HEAD, or branch state", text)
                self.assertIn("do not spawn subagents", text)

    def test_review_markers(self) -> None:
        text = self.contract_text("orca-swe-review.md")
        for marker in (
            "review-pkg",
            "do not run `git diff`/`git log`",
            "-U10",
            "plan-mandated",
            "### Spec Compliance",
            "### Strengths",
            "### Issues",
            "### Assessment",
        ):
            self.assertIn(marker, text)

    def test_reverify_markers(self) -> None:
        text = self.contract_text("orca-swe-reverify.md")
        for marker in (
            "FIX_BASE..HEAD",
            "### Finding Verdicts",
            "ADDRESSED | NOT ADDRESSED",
            "### New Breakage in the Fix Diff",
            "### Out-of-Scope Observations",
            "### Verdict",
        ):
            self.assertIn(marker, text)

    def test_final_review_markers(self) -> None:
        text = self.contract_text("orca-swe-final-review.md")
        for marker in (
            "MERGE_BASE..HEAD",
            "spec is a vision document",
            "### Strengths",
            "### Issues",
            "### Declined to Judge",
            "### Assessment",
            "**Ready to merge?** Yes | No | With fixes",
        ):
            self.assertIn(marker, text)

    def test_plan_audit_markers(self) -> None:
        text = self.contract_text("orca-swe-plan-audit.md")
        for marker in (
            "No tests",
            "static code/path verification only",
            "### Conflict Table",
            "### Plan & Dependency Gaps",
            "### Spec Gaps",
            "### Brief Enrichment Signatures",
            "### Suggested Plan Improvements",
            "### Suggested Spec Improvements",
            "### Audit Verdict",
        ):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
