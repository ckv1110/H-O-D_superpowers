"""Tests for the deterministic review package generator."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "worker" / "review_package.py"
SPEC = importlib.util.spec_from_file_location("review_package", HELPER)
assert SPEC is not None and SPEC.loader is not None
review_package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review_package)


def _git(repo: Path, *args: str) -> str:
    proc = review_package._execute_git(repo, list(args))
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout.strip()


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "commit.gpgsign", "false")


def _commit_file(repo: Path, name: str, content: str, message: str) -> None:
    (repo / name).write_text(content, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", message)


def _run_helper(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    run_env = None
    if env is not None:
        run_env = os.environ.copy()
        run_env.update(env)
    return subprocess.run(
        [sys.executable, str(HELPER), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=run_env,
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

    def test_git_fallback_retries_candidates_and_caches_first_working_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            executable_name = "git.exe" if os.name == "nt" else "git"
            first_dir = Path(tmp) / "first"
            second_dir = Path(tmp) / "second"
            first_dir.mkdir()
            second_dir.mkdir()
            (first_dir / executable_name).write_text("bad", encoding="utf-8")
            (second_dir / executable_name).write_text("good", encoding="utf-8")
            env = {"PATH": os.pathsep.join((str(first_dir), str(second_dir)))}
            if os.name == "nt":
                env["PATHEXT"] = ".COM;.EXE;.BAT;.CMD"

            with mock.patch.dict(os.environ, env):
                candidates = review_package._resolve_git_candidates()
                self.assertEqual(len(candidates), 2)
                bad_git, good_git = candidates
                completed = subprocess.CompletedProcess([good_git], 0, stdout="ok\n", stderr="")
                calls = []

                def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                    calls.append(command[0])
                    if command[0] == bad_git:
                        raise PermissionError(5, "Access is denied")
                    return completed

                with (
                    mock.patch.object(review_package, "_RESOLVED_GIT_EXECUTABLE", None),
                    mock.patch.object(review_package.subprocess, "run", side_effect=fake_run),
                ):
                    first = review_package._execute_git(Path("repo"), ["rev-parse", "HEAD"])
                    second = review_package._execute_git(Path("repo"), ["rev-parse", "HEAD"])

        self.assertIs(first, completed)
        self.assertIs(second, completed)
        self.assertEqual(calls, [bad_git, good_git, good_git])

    def test_files_mode_stdout_path_is_utf8_for_non_ascii_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.txt"
            source.write_text("alpha\n", encoding="utf-8")
            out = Path(tmp) / "résumé-\u8af8" / "review-\u8af8.md"

            proc = _run_helper(
                "--mode",
                "files",
                "--files",
                str(source),
                "--out",
                str(out),
                env={"PYTHONIOENCODING": "cp1252"},
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.splitlines(), [str(out)])

    def test_files_mode_uses_fence_longer_than_embedded_backticks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "example.md"
            source.write_text("# Example\n\n```python\nprint('x')\n```\n", encoding="utf-8")
            out = Path(tmp) / "fenced.md"

            proc = _run_helper(
                "--mode",
                "files",
                "--files",
                str(source),
                "--out",
                str(out),
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = out.read_text(encoding="utf-8")
            fence = "`" * 4
            self.assertIn(f"## {source.as_posix()}\n{fence}text\n", text)
            self.assertIn("\n```python\n", text)
            self.assertIn(f"\n{fence}\n", text)

    def test_files_mode_bounded_read_truncates_at_multibyte_utf8_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "utf8.txt"
            source.write_bytes(b"ab" + "€".encode("utf-8") + b"tail")
            real_open = Path.open
            read_sizes = []

            class TrackingFile:
                def __init__(self, wrapped: object) -> None:
                    self._wrapped = wrapped

                def read(self, size: int = -1) -> bytes:
                    read_sizes.append(size)
                    return self._wrapped.read(size)

                def __enter__(self) -> "TrackingFile":
                    self._wrapped.__enter__()
                    return self

                def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> object:
                    return self._wrapped.__exit__(exc_type, exc_value, traceback)

            def tracking_open(instance: Path, *args: object, **kwargs: object) -> object:
                opened = real_open(instance, *args, **kwargs)
                mode = kwargs.get("mode", args[0] if args else "r")
                if instance == source and "b" in mode:
                    return TrackingFile(opened)
                return opened

            with mock.patch.object(Path, "open", tracking_open):
                package = review_package.build_files_review_package([source], max_bytes_per_file=4)

            self.assertIn(5, read_sizes)
            self.assertNotIn(-1, read_sizes)
            self.assertIn("ab\n... [TRUNCATED after 4 bytes] ...", package)
            self.assertNotIn("€", package)
            self.assertNotIn("\ufffd", package)

    def test_git_mode_disables_color_output_even_when_repo_enables_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _init_repo(repo)
            _git(repo, "config", "color.ui", "always")
            _commit_file(repo, "demo.txt", "one\n", "commit one")
            base = _git(repo, "rev-parse", "HEAD")
            _commit_file(repo, "demo.txt", "one\ntwo\n", "commit two")
            out = Path(tmp) / "colorless.md"

            proc = _run_helper(
                "--repo",
                str(repo),
                "--base",
                base,
                "--out",
                str(out),
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("\x1b[", proc.stdout)
            self.assertNotIn("\x1b[", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
