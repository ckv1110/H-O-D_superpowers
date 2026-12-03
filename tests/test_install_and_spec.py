"""Verification tests for H-O-D_superpowers installer, spec builder, doctor, and repo hygiene."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import doctor  # noqa: E402
import install  # noqa: E402

EXPECTED_CONTRACT_NAMES = (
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
EXPECTED_HELPER_SCRIPTS = ("write_worker_spec.py", "review_package.py", "hod_orchestrate.py")
EXPECTED_SKILL_REFERENCES = ("preflight.md", "fix-loop.md", "final-review.md", "parallel-waves.md")
REVIEWER_REQUIRED_DENY = {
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
}


def _setup_installed_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create a complete, valid installed H-O-D fixture inside tmp_path."""
    hermes_home = tmp_path / "hermes"
    devin_dir = tmp_path / "devin"
    devin_dir.mkdir()
    base_cfg = {
        "version": 1,
        "devin": {"org_id": "org-example-placeholder"},
        "shell": {"setup_complete": True},
        "theme_mode": "light",
    }
    (devin_dir / "config.json").write_text(json.dumps(base_cfg, indent=2), encoding="utf-8")
    hook_path = tmp_path / "devin-hook.cmd"
    hook_path.write_text("@echo off\n", encoding="utf-8")
    res = install.install(hermes_home, devin_dir, hook_path, "py -3.13", dry_run=False)
    assert res["ok"], res
    return hermes_home, devin_dir, hook_path


class TestWriteWorkerSpec(unittest.TestCase):
    def test_concatenates_contract_and_body(self) -> None:
        helper = REPO_ROOT / "worker" / "write_worker_spec.py"
        contract = REPO_ROOT / "worker" / "contracts" / "orca-swe-medium.md"
        with tempfile.TemporaryDirectory() as tmp:
            body = Path(tmp) / "body.md"
            out = Path(tmp) / "nested" / "spec.md"
            body.write_text("## Objective\nTest spec\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(helper), "--contract", str(contract), "--body", str(body), "--out", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(out))
            self.assertTrue(out.is_file())
            text = out.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("You are an Orca-dispatched implementation worker"))
            self.assertIn("\n\n## Objective\nTest spec\n", text)
            self.assertTrue(text.endswith("## Objective\nTest spec\n"))

    def test_missing_contract_exits_2(self) -> None:
        helper = REPO_ROOT / "worker" / "write_worker_spec.py"
        with tempfile.TemporaryDirectory() as tmp:
            body = Path(tmp) / "body.md"
            body.write_text("hi\n", encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(helper),
                    "--contract",
                    str(Path(tmp) / "missing.md"),
                    "--body",
                    str(body),
                    "--out",
                    str(Path(tmp) / "out.md"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("missing contract", proc.stderr)

    def test_missing_body_exits_2(self) -> None:
        helper = REPO_ROOT / "worker" / "write_worker_spec.py"
        contract = REPO_ROOT / "worker" / "contracts" / "orca-swe-medium.md"
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(helper),
                    "--contract",
                    str(contract),
                    "--body",
                    str(Path(tmp) / "missing-body.md"),
                    "--out",
                    str(Path(tmp) / "out.md"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("missing body", proc.stderr)

    def test_invalid_utf8_input_exits_2(self) -> None:
        helper = REPO_ROOT / "worker" / "write_worker_spec.py"
        contract = REPO_ROOT / "worker" / "contracts" / "orca-swe-medium.md"
        with tempfile.TemporaryDirectory() as tmp:
            bad_body = Path(tmp) / "bad.md"
            bad_body.write_bytes(b"\xff\xfe\x80\x81")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(helper),
                    "--contract",
                    str(contract),
                    "--body",
                    str(bad_body),
                    "--out",
                    str(Path(tmp) / "out.md"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("UTF-8", proc.stderr)

    def test_preserves_exact_line_endings(self) -> None:
        helper = REPO_ROOT / "worker" / "write_worker_spec.py"
        with tempfile.TemporaryDirectory() as tmp:
            contract = Path(tmp) / "c.md"
            body = Path(tmp) / "b.md"
            out = Path(tmp) / "out.md"
            contract.write_bytes(b"line1\r\nline2")
            body.write_bytes(b"body1\nbody2\n")
            proc = subprocess.run(
                [sys.executable, str(helper), "--contract", str(contract), "--body", str(body), "--out", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(out.read_bytes(), b"line1\r\nline2\n\nbody1\nbody2\n")


class TestInstallerAndDoctor(unittest.TestCase):
    def test_install_merges_user_config_and_passes_doctor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            hermes_home = tmp_path / "hermes"
            devin_dir = tmp_path / "devin"
            devin_dir.mkdir()
            base_cfg = {
                "version": 1,
                "devin": {"org_id": "org-example-placeholder"},
                "shell": {"setup_complete": True},
                "theme_mode": "light",
            }
            base_cfg_path = devin_dir / "config.json"
            base_cfg_text = json.dumps(base_cfg, indent=2)
            base_cfg_path.write_text(base_cfg_text, encoding="utf-8")

            hook_path = tmp_path / "devin-hook.cmd"
            hook_path.write_text("@echo off\n", encoding="utf-8")

            # Dry run plans all files but makes zero writes
            dry = install.install(hermes_home, devin_dir, hook_path, "python3", dry_run=True)
            self.assertTrue(dry["ok"])
            self.assertEqual(len(dry["files"]), 19)
            self.assertFalse((devin_dir / "worker").exists())
            self.assertFalse(hermes_home.exists())

            # Real install
            res = install.install(hermes_home, devin_dir, hook_path, "py -3.13", dry_run=False)
            self.assertTrue(res["ok"])
            self.assertTrue(res["org_id_inherited"])
            self.assertEqual(res["warnings"], [])

            worker_dir = devin_dir / "worker"
            skill_dir = hermes_home / "skills" / "autonomous-ai-agents" / "orca-devin-superpowers"
            expected_files = (
                [worker_dir / name for name in EXPECTED_HELPER_SCRIPTS]
                + [worker_dir / "contracts" / name for name in EXPECTED_CONTRACT_NAMES]
                + [worker_dir / "config.implementer.json", worker_dir / "config.reviewer.json"]
                + [skill_dir / "SKILL.md"]
                + [skill_dir / "references" / name for name in EXPECTED_SKILL_REFERENCES]
            )
            self.assertEqual(len(expected_files), 19)
            self.assertEqual(len(res["files"]), 19)
            self.assertEqual(set(res["files"]), {path.resolve().as_posix() for path in expected_files})
            for path in expected_files:
                self.assertTrue(path.is_file(), f"Missing installed file: {path}")
                self.assertGreater(path.stat().st_size, 0, f"Empty installed file: {path}")

            # Base config untouched
            self.assertEqual(base_cfg_path.read_text(encoding="utf-8"), base_cfg_text)

            # Implementer vs reviewer configs
            impl_cfg = json.loads((worker_dir / "config.implementer.json").read_text(encoding="utf-8"))
            rev_cfg = json.loads((worker_dir / "config.reviewer.json").read_text(encoding="utf-8"))
            self.assertEqual(impl_cfg["devin"]["org_id"], "org-example-placeholder")
            self.assertEqual(impl_cfg["theme_mode"], "light")
            self.assertEqual(set(impl_cfg["hooks"].keys()), set(install.HOOK_EVENTS))
            self.assertNotIn("permissions", impl_cfg)
            for cfg in (impl_cfg, rev_cfg):
                self.assertIs(cfg["subagents_enabled"], False)
                self.assertFalse(cfg["read_config_from"]["cloud"])
                self.assertNotIn("subagent_model", cfg.get("agent", {}))
            self.assertTrue(REVIEWER_REQUIRED_DENY.issubset(set(rev_cfg["permissions"]["deny"])))
            self.assertEqual(rev_cfg["devin"]["org_id"], "org-example-placeholder")

            # Skill and references render cleanly with no template tokens
            rendered_docs = [skill_dir / "SKILL.md"] + [skill_dir / "references" / name for name in EXPECTED_SKILL_REFERENCES]
            for doc_path in rendered_docs:
                text = doc_path.read_text(encoding="utf-8")
                self.assertTrue(text.strip(), f"Empty rendered doc: {doc_path}")
                self.assertNotIn("{{", text)
                self.assertNotIn("\r\n", text)
            skill_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("py -3.13", skill_text)
            self.assertIn((devin_dir / "worker").resolve().as_posix(), skill_text)

            # Byte-for-byte idempotency across every installed file
            installed_paths = [Path(path) for path in res["files"]]
            before_rerun = {path: path.read_bytes() for path in installed_paths}
            rerun = install.install(hermes_home, devin_dir, hook_path, "py -3.13", dry_run=False)
            self.assertTrue(rerun["ok"])
            self.assertEqual({path: path.read_bytes() for path in installed_paths}, before_rerun)
            self.assertEqual(base_cfg_path.read_text(encoding="utf-8"), base_cfg_text)

            # Doctor passes in file-only mode
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertTrue(doc["ok"], json.dumps(doc, indent=2))

    def test_install_idempotent_rerun(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, hook_path = _setup_installed_fixture(Path(tmp))
            first_impl = (devin_dir / "worker" / "config.implementer.json").read_bytes()
            first_rev = (devin_dir / "worker" / "config.reviewer.json").read_bytes()
            first_skill = (
                hermes_home / "skills" / "autonomous-ai-agents" / "orca-devin-superpowers" / "SKILL.md"
            ).read_bytes()

            res2 = install.install(hermes_home, devin_dir, hook_path, "py -3.13", dry_run=False)
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["warnings"], [])
            self.assertEqual((devin_dir / "worker" / "config.implementer.json").read_bytes(), first_impl)
            self.assertEqual((devin_dir / "worker" / "config.reviewer.json").read_bytes(), first_rev)
            self.assertEqual(
                (hermes_home / "skills" / "autonomous-ai-agents" / "orca-devin-superpowers" / "SKILL.md").read_bytes(),
                first_skill,
            )

    def test_install_without_base_config_or_hook_emits_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            hermes_home = tmp_path / "hermes"
            devin_dir = tmp_path / "devin"
            res = install.install(hermes_home, devin_dir, None, "python3", dry_run=False)
            self.assertTrue(res["ok"])
            self.assertFalse(res["org_id_inherited"])
            self.assertIsNone(res["orca_hook"])
            self.assertEqual(len(res["warnings"]), 2)
            self.assertTrue(any("Base Devin config not found" in w for w in res["warnings"]))
            self.assertTrue(any("Orca Devin status hook" in w for w in res["warnings"]))

            impl_cfg = json.loads((devin_dir / "worker" / "config.implementer.json").read_text(encoding="utf-8"))
            self.assertNotIn("hooks", impl_cfg)
            self.assertNotIn("devin", impl_cfg)

    def test_install_base_config_missing_org_id_warns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            hermes_home = tmp_path / "hermes"
            devin_dir = tmp_path / "devin"
            devin_dir.mkdir()
            (devin_dir / "config.json").write_text('{"version": 1}\n', encoding="utf-8")
            hook_path = tmp_path / "devin-hook.sh"
            hook_path.write_text("#!/bin/sh\n", encoding="utf-8")

            res = install.install(hermes_home, devin_dir, hook_path, "python3", dry_run=False)
            self.assertTrue(res["ok"])
            self.assertFalse(res["org_id_inherited"])
            self.assertEqual(len(res["warnings"]), 1)
            self.assertIn("org_id", res["warnings"][0])

    def test_load_json_if_exists_rejects_non_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_json = Path(tmp) / "config.json"
            bad_json.write_text("[1, 2, 3]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                install.load_json_if_exists(bad_json)

    def test_render_skill_rejects_unresolved_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmpl = tmp_path / "SKILL.md.tmpl"
            tmpl.write_text("Dir={{DEVIN_WORKER_DIR}} Unknown={{UNSUPPORTED_VAR}}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                install.render_skill(tmpl, tmp_path / "worker", "python3", tmp_path / "hermes")

    def test_detect_paths_respect_overrides_and_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            override_dir = tmp_path / "override"
            self.assertEqual(install.detect_hermes_home(str(override_dir)), override_dir.resolve())
            self.assertEqual(install.detect_devin_config_dir(str(override_dir)), override_dir.resolve())

            env_hermes = tmp_path / "env-hermes"
            with mock.patch.dict(os.environ, {"HERMES_HOME": str(env_hermes)}, clear=False):
                self.assertEqual(install.detect_hermes_home(), env_hermes.resolve())

            if os.name == "nt":
                with mock.patch.dict(os.environ, {"APPDATA": str(tmp_path)}, clear=False):
                    self.assertEqual(install.detect_devin_config_dir(), (tmp_path / "devin").resolve())
            else:
                with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}, clear=False):
                    self.assertEqual(install.detect_devin_config_dir(), (tmp_path / "devin").resolve())

    def test_cli_entrypoints_json_and_exit_codes(self) -> None:
        install_script = REPO_ROOT / "scripts" / "install.py"
        doctor_script = REPO_ROOT / "scripts" / "doctor.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            hermes_home = tmp_path / "hermes"
            devin_dir = tmp_path / "devin"
            devin_dir.mkdir()
            (devin_dir / "config.json").write_text(
                json.dumps({"version": 1, "devin": {"org_id": "org-example-placeholder"}}),
                encoding="utf-8",
            )
            hook_path = tmp_path / "devin-hook.sh"
            hook_path.write_text("#!/bin/sh\n", encoding="utf-8")

            proc_inst = subprocess.run(
                [
                    sys.executable,
                    str(install_script),
                    "--hermes-home",
                    str(hermes_home),
                    "--devin-config-dir",
                    str(devin_dir),
                    "--orca-hook",
                    str(hook_path),
                    "--python-cmd",
                    "python3",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_inst.returncode, 0, proc_inst.stderr)
            inst_payload = json.loads(proc_inst.stdout)
            self.assertTrue(inst_payload["ok"])
            self.assertTrue(inst_payload["org_id_inherited"])

            proc_doc_ok = subprocess.run(
                [
                    sys.executable,
                    str(doctor_script),
                    "--hermes-home",
                    str(hermes_home),
                    "--devin-config-dir",
                    str(devin_dir),
                    "--skip-cli",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_doc_ok.returncode, 0, proc_doc_ok.stderr)
            self.assertTrue(json.loads(proc_doc_ok.stdout)["ok"])

            # Remove a required file and confirm doctor exits 1
            (devin_dir / "worker" / "config.reviewer.json").unlink()
            proc_doc_fail = subprocess.run(
                [
                    sys.executable,
                    str(doctor_script),
                    "--hermes-home",
                    str(hermes_home),
                    "--devin-config-dir",
                    str(devin_dir),
                    "--skip-cli",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_doc_fail.returncode, 1)
            self.assertFalse(json.loads(proc_doc_fail.stdout)["ok"])


class TestDoctorFailureDetection(unittest.TestCase):
    @staticmethod
    def _check_map(result: dict) -> dict[str, dict]:
        return {item["name"]: item for item in result["checks"]}

    def test_doctor_fails_when_base_org_id_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            (devin_dir / "config.json").write_text('{"version": 1}\n', encoding="utf-8")
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            self.assertFalse(self._check_map(doc)["devin_base_config"]["ok"])

    def test_doctor_fails_when_contract_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            (devin_dir / "worker" / "contracts" / "orca-swe-review.md").unlink()
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            check = self._check_map(doc)["worker_contracts"]
            self.assertFalse(check["ok"])
            self.assertIn("orca-swe-review.md", check["detail"])

    def test_doctor_fails_when_reviewer_allows_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            rev_path = devin_dir / "worker" / "config.reviewer.json"
            cfg = json.loads(rev_path.read_text(encoding="utf-8"))
            cfg["permissions"] = {"deny": []}
            rev_path.write_text(json.dumps(cfg), encoding="utf-8")
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            self.assertFalse(self._check_map(doc)["config_reviewer"]["ok"])

    def test_doctor_fails_when_implementer_denies_edit_or_enables_cloud(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            impl_path = devin_dir / "worker" / "config.implementer.json"

            # Case 1: implementer accidentally denies edit
            cfg = json.loads(impl_path.read_text(encoding="utf-8"))
            cfg["permissions"] = {"deny": ["edit"]}
            impl_path.write_text(json.dumps(cfg), encoding="utf-8")
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            self.assertFalse(self._check_map(doc)["config_implementer"]["ok"])

            # Case 2: cloud isolation disabled
            cfg.pop("permissions")
            cfg["read_config_from"]["cloud"] = True
            impl_path.write_text(json.dumps(cfg), encoding="utf-8")
            doc2 = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc2["ok"])
            self.assertFalse(self._check_map(doc2)["config_implementer"]["ok"])

    def test_doctor_fails_when_skill_has_unresolved_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            skill_path = hermes_home / "skills" / "autonomous-ai-agents" / "orca-devin-superpowers" / "SKILL.md"
            skill_path.write_text(skill_path.read_text(encoding="utf-8") + "\n{{LEFTOVER}}\n", encoding="utf-8")
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            self.assertFalse(self._check_map(doc)["hermes_skill"]["ok"])

    def test_doctor_fails_when_subagents_enabled_true_or_missing(self) -> None:
        for config_name in ("config.implementer.json", "config.reviewer.json"):
            for mutation in ("true", "missing"):
                with self.subTest(config=config_name, mutation=mutation), tempfile.TemporaryDirectory() as tmp:
                    hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
                    cfg_path = devin_dir / "worker" / config_name
                    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                    if mutation == "true":
                        cfg["subagents_enabled"] = True
                    else:
                        cfg.pop("subagents_enabled", None)
                    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
                    doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
                    self.assertFalse(doc["ok"])
                    check_name = "config_implementer" if "implementer" in config_name else "config_reviewer"
                    self.assertFalse(self._check_map(doc)[check_name]["ok"])

    def test_doctor_fails_when_reviewer_deny_entry_missing(self) -> None:
        for denied in ("web_search", "Exec(git commit)"):
            with self.subTest(denied=denied), tempfile.TemporaryDirectory() as tmp:
                hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
                rev_path = devin_dir / "worker" / "config.reviewer.json"
                cfg = json.loads(rev_path.read_text(encoding="utf-8"))
                cfg["permissions"]["deny"] = [item for item in cfg["permissions"]["deny"] if item != denied]
                rev_path.write_text(json.dumps(cfg), encoding="utf-8")
                doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
                self.assertFalse(doc["ok"])
                self.assertFalse(self._check_map(doc)["config_reviewer"]["ok"])

    def test_doctor_fails_when_worker_helper_missing(self) -> None:
        for helper_name, smoke_name in (
            ("review_package.py", "review_package_smoke"),
            ("hod_orchestrate.py", "hod_orchestrate_smoke"),
        ):
            with self.subTest(helper=helper_name), tempfile.TemporaryDirectory() as tmp:
                hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
                (devin_dir / "worker" / helper_name).unlink()
                doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
                self.assertFalse(doc["ok"])
                checks = self._check_map(doc)
                self.assertFalse(checks["worker_helpers"]["ok"])
                self.assertFalse(checks[smoke_name]["ok"])

    def test_doctor_fails_when_reference_missing_or_unresolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            reference = (
                hermes_home
                / "skills"
                / "autonomous-ai-agents"
                / "orca-devin-superpowers"
                / "references"
                / "fix-loop.md"
            )
            original = reference.read_bytes()

            reference.unlink()
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            self.assertFalse(self._check_map(doc)["hermes_skill"]["ok"])

            reference.write_bytes(original + b"\n{{LEFTOVER}}\n")
            doc2 = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc2["ok"])
            self.assertFalse(self._check_map(doc2)["hermes_skill"]["ok"])

    def test_doctor_fails_when_spec_helper_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            (devin_dir / "worker" / "write_worker_spec.py").unlink()
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            checks = self._check_map(doc)
            self.assertFalse(checks["write_worker_spec"]["ok"])
            self.assertFalse(checks["worker_helpers"]["ok"])
            self.assertFalse(checks["write_worker_spec_smoke"]["ok"])

    def test_doctor_fails_cleanly_when_worker_config_is_not_json_object(self) -> None:
        for config_name, check_name in (
            ("config.implementer.json", "config_implementer"),
            ("config.reviewer.json", "config_reviewer"),
        ):
            with self.subTest(config=config_name), tempfile.TemporaryDirectory() as tmp:
                hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
                (devin_dir / "worker" / config_name).write_text("[]\n", encoding="utf-8")
                doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
                self.assertFalse(doc["ok"])
                check = self._check_map(doc)[check_name]
                self.assertFalse(check["ok"])
                self.assertIn("config must be a JSON object", check["detail"])

    def test_doctor_fails_cleanly_when_reference_is_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            reference = (
                hermes_home
                / "skills"
                / "autonomous-ai-agents"
                / "orca-devin-superpowers"
                / "references"
                / "fix-loop.md"
            )
            reference.write_bytes(b"\xff\xfe\x00invalid utf-8")
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            self.assertFalse(doc["ok"])
            check = self._check_map(doc)["hermes_skill"]
            self.assertFalse(check["ok"])
            self.assertIn("fix-loop.md", check["detail"])
            self.assertIn("unreadable", check["detail"])

    def test_hod_orchestrate_smoke_handles_non_ascii_config_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hod-\u4e01-") as tmp:
            hermes_home, devin_dir, _ = _setup_installed_fixture(Path(tmp))
            doc = doctor.check_all(hermes_home, devin_dir, skip_cli=True)
            check = self._check_map(doc)["hod_orchestrate_smoke"]
            self.assertTrue(check["ok"], json.dumps(check, indent=2, ensure_ascii=False))


class TestRepoTemplatesAndSanitization(unittest.TestCase):
    def test_contracts_and_templates_are_valid(self) -> None:
        self.assertEqual(install.CONTRACT_NAMES, EXPECTED_CONTRACT_NAMES)
        self.assertEqual(install.HELPER_SCRIPTS, EXPECTED_HELPER_SCRIPTS)
        self.assertEqual(install.SKILL_REFERENCES, EXPECTED_SKILL_REFERENCES)

        contracts_dir = REPO_ROOT / "worker" / "contracts"
        self.assertEqual(len(install.CONTRACT_NAMES), 9)
        for name in install.CONTRACT_NAMES:
            path = contracts_dir / name
            self.assertTrue(path.is_file(), f"Missing contract: {name}")
            self.assertGreater(len(path.read_text(encoding="utf-8").strip()), 50, f"Empty contract: {name}")

        impl_tmpl = json.loads((REPO_ROOT / "worker" / "config.implementer.template.json").read_text(encoding="utf-8"))
        rev_tmpl = json.loads((REPO_ROOT / "worker" / "config.reviewer.template.json").read_text(encoding="utf-8"))
        for tmpl in (impl_tmpl, rev_tmpl):
            self.assertFalse(tmpl["read_config_from"]["cloud"])
            self.assertIs(tmpl["subagents_enabled"], False)
            self.assertNotIn("subagent_model", tmpl.get("agent", {}))
        self.assertNotIn("edit", impl_tmpl.get("permissions", {}).get("deny", []))
        reviewer_deny = rev_tmpl.get("permissions", {}).get("deny", [])
        self.assertEqual(len(reviewer_deny), 11)
        self.assertEqual(set(reviewer_deny), REVIEWER_REQUIRED_DENY)

    def test_no_personal_paths_or_real_org_ids(self) -> None:
        forbidden_patterns = [
            re.compile(r"[A-Za-z]:[/\\]Users[/\\](?!<user>)[A-Za-z0-9._-]+", re.IGNORECASE),
            re.compile(r"/Users/(?!<user>)[A-Za-z0-9._-]+"),
            re.compile(r"org-[0-9a-f]{20,}", re.IGNORECASE),
        ]
        this_file = Path(__file__).resolve()
        for path in REPO_ROOT.rglob("*"):
            if (
                not path.is_file()
                or "__pycache__" in path.parts
                or ".git" in path.parts
                or path.resolve() == this_file
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat in forbidden_patterns:
                self.assertIsNone(
                    pat.search(text),
                    f"Sanitization failure: pattern {pat.pattern!r} matched in {path.relative_to(REPO_ROOT)}",
                )


if __name__ == "__main__":
    unittest.main()
