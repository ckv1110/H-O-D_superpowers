"""Tests for the deterministic review package generator."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "worker" / "review_package.py"


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout.strip()


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")


def _commit_file(repo: Path, name: str, content: str, message: str) -> None:
    (repo / name).write_text(content, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", message)


def _run_helper(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HELPER), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class TestReviewPackage(unittest.TestCase):
    def test_git_mode_multi_commit_package_and_stdout_is_path_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _init_repo(repo)
            _commit_file(repo, "demo.txt", "one\n", "commit one")
            base = _git(repo, "rev-parse", "HEAD")
            _commit_file(repo, "demo.txt", "one\ntwo\n", "commit two")
            _commit_file(repo, "demo.txt", "one\ntwo\nthree\n", "commit three")

            out = Path(tmp) / "nested" / "review.md"
            proc = _run_helper(
                "--mode",
                "git",
                "--repo",
                str(repo),
                "--base",
                base,
                "--head",
                "HEAD",
                "--plan",
                "example-plan",
                "--context",
                "10",
                "--out",
                str(out),
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.splitlines(), [str(out)])
            self.assertNotIn("diff --git", proc.stdout)
            text = out.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Review Package\n\n- Mode: git\n"))
            self.assertIn(f"- Base: {base} (", text)
            self.assertIn("- Head: HEAD (", text)
            self.assertIn("- Plan: example-plan\n", text)
            self.assertIn("commit two", text)
            self.assertIn("commit three", text)
            self.assertNotIn("commit one", text)
            self.assertIn("## Diff Stat\n```text\n", text)
            self.assertIn("demo.txt", text)
            expected_diff = _git(repo, "diff", "-U10", f"{base}..HEAD")
            self.assertIn(expected_diff, text)
            self.assertNotIn(b"\r\n", out.read_bytes())

    def test_git_mode_empty_range_writes_no_changes_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _init_repo(repo)
            _commit_file(repo, "demo.txt", "one\n", "commit one")
            out = Path(tmp) / "empty.md"

            proc = _run_helper(
                "--repo",
                str(repo),
                "--base",
                "HEAD",
                "--head",
                "HEAD",
                "--out",
                str(out),
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = out.read_text(encoding="utf-8")
            self.assertIn("_No commits in range._", text)
            self.assertGreaterEqual(text.count("_No changes in range._"), 2)

    def test_git_mode_invalid_ref_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _init_repo(repo)
            _commit_file(repo, "demo.txt", "one\n", "commit one")
            out = Path(tmp) / "bad-ref.md"

            proc = _run_helper(
                "--repo",
                str(repo),
                "--base",
                "not-a-real-ref",
                "--out",
                str(out),
            )

            self.assertEqual(proc.returncode, 2)
            self.assertIn("error:", proc.stderr)
            self.assertIn("not-a-real-ref", proc.stderr)
            self.assertFalse(out.exists())

    def test_git_mode_truncates_oversized_diff_with_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _init_repo(repo)
            _commit_file(repo, "demo.txt", "start\n", "commit one")
            base = _git(repo, "rev-parse", "HEAD")
            large_text = "start\n" + "".join(f"added line {index}\n" for index in range(30))
            _commit_file(repo, "demo.txt", large_text, "commit two")
            out = Path(tmp) / "truncated.md"

            proc = _run_helper(
                "--repo",
                str(repo),
                "--base",
                base,
                "--out",
                str(out),
                "--max-diff-bytes",
                "200",
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = out.read_text(encoding="utf-8")
            self.assertIn("[TRUNCATED after 200 bytes; inspect individual files for remainder]", text)
            diff_section = text.split("## Diff\n```diff\n", 1)[1].rsplit("\n```", 1)[0]
            self.assertIn("[TRUNCATED after 200 bytes", diff_section)

    def test_files_mode_non_git_workspace_and_missing_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            workspace.mkdir()
            first = workspace / "first.txt"
            second = workspace / "second.txt"
            first.write_text("alpha\n", encoding="utf-8")
            second.write_text("beta\n", encoding="utf-8")
            out = Path(tmp) / "files.md"

            proc = _run_helper(
                "--mode",
                "files",
                "--files",
                str(first),
                str(second),
                "--label",
                "Non Git Files",
                "--out",
                str(out),
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.splitlines(), [str(out)])
            text = out.read_text(encoding="utf-8")
            self.assertIn("- Mode: files\n", text)
            self.assertIn("- Label: Non Git Files\n", text)
            self.assertIn("- Files: 2\n", text)
            self.assertIn(f"## {first.as_posix()}", text)
            self.assertIn(f"## {second.as_posix()}", text)
            self.assertIn("alpha\n", text)
            self.assertIn("beta\n", text)

            missing = workspace / "missing.txt"
            missing_out = Path(tmp) / "missing-files.md"
            proc_missing = _run_helper(
                "--mode",
                "files",
                "--files",
                str(first),
                str(missing),
                "--out",
                str(missing_out),
            )
            self.assertEqual(proc_missing.returncode, 2)
            self.assertIn("error:", proc_missing.stderr)
            self.assertIn(str(missing), proc_missing.stderr)
            self.assertFalse(missing_out.exists())


if __name__ == "__main__":
    unittest.main()
