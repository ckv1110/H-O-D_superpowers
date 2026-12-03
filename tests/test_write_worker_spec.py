"""Validation tests for worker/write_worker_spec.py."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "worker" / "write_worker_spec.py"

VALID_CONTRACT = "# Contract\nFollow the worker rules.\n"
VALID_BODY = "## Objective\nImplement the requested worker-spec validation.\n\n## Notes\nKeep the change small.\n"


def load_helper_module():
    spec = importlib.util.spec_from_file_location("write_worker_spec", HELPER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class TestWriteWorkerSpecValidation(unittest.TestCase):
    @staticmethod
    def run_helper(contract: Path, body: Path, out: Path, *extra_args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(HELPER),
                "--contract",
                str(contract),
                "--body",
                str(body),
                "--out",
                str(out),
                *extra_args,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def write_inputs(tmp: Path, contract_text: str = VALID_CONTRACT, body_text: str = VALID_BODY) -> tuple[Path, Path]:
        contract = tmp / "contract.md"
        body = tmp / "body.md"
        contract.write_text(contract_text, encoding="utf-8")
        body.write_text(body_text, encoding="utf-8")
        return contract, body

    def test_validate_accepts_complete_spec_with_existing_required_paths(self) -> None:
        module = load_helper_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            contract, body = self.write_inputs(tmp)
            required = tmp / "required.md"
            required.write_text("required context\n", encoding="utf-8")
            out = tmp / "nested" / "spec.md"

            self.assertEqual(module.validate_spec_inputs(VALID_CONTRACT, VALID_BODY, [required]), [])
            proc = self.run_helper(contract, body, out, "--validate", "--require-path", str(required))

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(out))
            self.assertTrue(out.is_file())
            self.assertIn("## Objective\nImplement the requested worker-spec validation.", out.read_text(encoding="utf-8"))

    def test_validate_rejects_missing_objective_exits_2_without_writing_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            contract, body = self.write_inputs(tmp, body_text="## Summary\nNo objective heading here.\n")
            out = tmp / "nested" / "spec.md"

            proc = self.run_helper(contract, body, out, "--validate")

            self.assertEqual(proc.returncode, 2)
            self.assertIn("error: validation failed:", proc.stderr)
            self.assertIn("objective", proc.stderr.lower())
            self.assertFalse(out.exists())
            self.assertFalse(out.parent.exists())

    def test_validate_rejects_newline_between_heading_marker_and_objective(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            body_text = "##\nObjective\nImplement the requested worker-spec validation.\n"
            contract, body = self.write_inputs(tmp, body_text=body_text)
            out = tmp / "spec.md"

            proc = self.run_helper(contract, body, out, "--validate")

            self.assertEqual(proc.returncode, 2)
            self.assertIn("objective", proc.stderr.lower())
            self.assertFalse(out.exists())

    def test_validate_rejects_placeholder_only_objective_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            body_text = "## Objective\n<objective>\n<another placeholder>\n\n## Notes\nReal notes.\n"
            contract, body = self.write_inputs(tmp, body_text=body_text)
            out = tmp / "spec.md"

            proc = self.run_helper(contract, body, out, "--validate")

            self.assertEqual(proc.returncode, 2)
            self.assertIn("placeholder", proc.stderr.lower())
            self.assertFalse(out.exists())

    def test_validate_rejects_unresolved_placeholder_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            contract_text = "# Contract\nToken {{CONTRACT_TOKEN}} and again {{CONTRACT_TOKEN}}.\n"
            body_text = VALID_BODY + "\n{{BODY_TOKEN}}\n"
            contract, body = self.write_inputs(tmp, contract_text=contract_text, body_text=body_text)
            out = tmp / "spec.md"

            proc = self.run_helper(contract, body, out, "--validate")

            self.assertEqual(proc.returncode, 2)
            self.assertIn("{{CONTRACT_TOKEN}}", proc.stderr)
            self.assertIn("{{BODY_TOKEN}}", proc.stderr)
            self.assertFalse(out.exists())

    def test_validate_rejects_missing_require_path_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            contract, body = self.write_inputs(tmp)
            missing = tmp / "missing-context.md"
            out = tmp / "spec.md"

            proc = self.run_helper(contract, body, out, "--validate", "--require-path", str(missing))

            self.assertEqual(proc.returncode, 2)
            self.assertIn(str(missing), proc.stderr)
            self.assertFalse(out.exists())

    def test_require_path_without_validate_is_not_silently_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            contract, body = self.write_inputs(tmp, body_text="No objective needed in legacy mode.\n")
            missing = tmp / "missing-context.md"
            out = tmp / "spec.md"

            proc = self.run_helper(contract, body, out, "--require-path", str(missing))

            self.assertEqual(proc.returncode, 2)
            self.assertIn(str(missing), proc.stderr)
            self.assertFalse(out.exists())

    def test_validate_rejects_empty_contract_or_body_exits_2(self) -> None:
        cases = [
            ("contract", "", VALID_BODY),
            ("body", VALID_CONTRACT, ""),
        ]
        for label, contract_text, body_text in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmpdir:
                tmp = Path(tmpdir)
                contract, body = self.write_inputs(tmp, contract_text=contract_text, body_text=body_text)
                out = tmp / "spec.md"

                proc = self.run_helper(contract, body, out, "--validate")

                self.assertEqual(proc.returncode, 2)
                self.assertIn(label, proc.stderr.lower())
                self.assertIn("empty", proc.stderr.lower())
                self.assertFalse(out.exists())

    def test_without_validate_flag_preserves_legacy_concatenation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            contract = tmp / "contract.md"
            body = tmp / "body.md"
            out = tmp / "nested" / "spec.md"
            contract.write_bytes(b"contract line 1\r\ncontract line 2")
            body.write_bytes(b"body without objective\nsecond line\n")

            proc = self.run_helper(contract, body, out)

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(out))
            self.assertEqual(out.read_bytes(), b"contract line 1\r\ncontract line 2\n\nbody without objective\nsecond line\n")


if __name__ == "__main__":
    unittest.main()
