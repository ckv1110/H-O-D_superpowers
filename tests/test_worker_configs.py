"""Regression tests for hardened worker configuration templates."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_template(role: str) -> dict:
    path = REPO_ROOT / "worker" / f"config.{role}.template.json"
    return json.loads(path.read_text(encoding="utf-8"))


class TestWorkerConfigTemplates(unittest.TestCase):
    def test_implementer_template_disables_subagents_and_cloud_and_allows_edit(self) -> None:
        config = _load_template("implementer")
        agent = config["agent"]

        self.assertIs(config["subagents_enabled"], False)
        self.assertNotIn("subagents_enabled", agent)
        self.assertNotIn("subagent_model", agent)
        self.assertEqual(agent["model"], "swe-2-1-high")
        self.assertEqual(agent["preferred_family_models"], {"swe-2-1": "swe-2-1-high"})
        self.assertEqual(config["shell"], {"setup_complete": True})
        self.assertEqual(config["theme_mode"], "dark")
        self.assertIs(config["read_config_from"]["cloud"], False)
        self.assertTrue(config["read_config_from"]["agents_standard"])
        for source, enabled in config["read_config_from"].items():
            if source not in {"agents_standard"}:
                self.assertFalse(enabled, source)

        denied = config.get("permissions", {}).get("deny", [])
        self.assertNotIn("edit", denied)

    def test_reviewer_template_disables_subagents_and_hardens_deny_rules(self) -> None:
        config = _load_template("reviewer")
        agent = config["agent"]

        self.assertIs(config["subagents_enabled"], False)
        self.assertNotIn("subagents_enabled", agent)
        self.assertNotIn("subagent_model", agent)
        self.assertIs(config["read_config_from"]["cloud"], False)
        self.assertEqual(
            config["permissions"]["deny"],
            [
                "edit",
                "web_search",
                "Exec(git add)",
                "Exec(git commit)",
                "Exec(git checkout)",
                "Exec(git reset)",
                "Exec(git clean)",
                "Exec(git push)",
                "Exec(git merge)",
                "Exec(git rebase)",
                "Exec(rm)",
            ],
        )
        self.assertEqual(
            config["permissions"]["allow"],
            [
                "Exec(orca orchestration send)",
                "Exec(git log)",
                "Exec(git diff)",
                "Exec(git show)",
                "Exec(git status)",
                "Exec(git rev-parse)",
                "Exec(git merge-base)",
                "Exec(orca orchestration ask)",
                "Exec(orca orchestration check)",
            ],
        )
        skill_text = (REPO_ROOT / "skill" / "orca-devin-superpowers" / "SKILL.md.tmpl").read_text(encoding="utf-8")
        self.assertIn("config.reviewer.json --model swe-2-1-high --permission-mode normal", skill_text)
        self.assertNotIn("config.reviewer.json --model swe-2-1-high --permission-mode dangerous", skill_text)
        for key in ("version", "shell", "theme_mode", "read_config_from"):
            self.assertIn(key, config)


if __name__ == "__main__":
    unittest.main()
