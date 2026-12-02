#!/usr/bin/env python3
"""Build deterministic markdown review packages for git ranges or file sets."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


class ReviewPackageError(Exception):
    pass


def _execute_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(repo),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise ReviewPackageError(f"unable to execute git: {exc}") from exc


def _git_stdout(repo: Path, args: list[str]) -> str:
    proc = _execute_git(repo, args)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        raise ReviewPackageError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout


def _verify_ref(repo: Path, ref: str, label: str) -> str:
    proc = _execute_git(repo, ["rev-parse", "--verify", ref])
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        raise ReviewPackageError(f"invalid {label} ref {ref!r}: {detail}")
    return _git_stdout(repo, ["rev-parse", "--short", ref]).strip()


def _truncate_utf8(text: str, max_bytes: int, marker: str) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore") + marker


def build_git_review_package(
    repo: Path,
    base: str,
    head: str = "HEAD",
    plan: str | None = None,
    context_lines: int = 10,
    max_diff_bytes: int = 200_000,
) -> str:
    repo = Path(repo)
    if not repo.is_dir():
        raise ReviewPackageError(f"repo does not exist or is not a directory: {repo}")
    if max_diff_bytes < 0:
        raise ReviewPackageError("max_diff_bytes must be non-negative")

    base_sha_short = _verify_ref(repo, base, "base")
    head_sha_short = _verify_ref(repo, head, "head")
    range_spec = f"{base}..{head}"
    commits = _git_stdout(repo, ["log", "--oneline", range_spec]).rstrip("\n")
    stat = _git_stdout(repo, ["diff", "--stat", range_spec]).rstrip("\n")
    diff = _git_stdout(repo, ["diff", f"-U{context_lines}", range_spec])
    diff = _truncate_utf8(
        diff,
        max_diff_bytes,
        f"\n... [TRUNCATED after {max_diff_bytes} bytes; inspect individual files for remainder] ...",
    ).rstrip("\n")

    lines = [
        "# Review Package",
        "",
        "- Mode: git",
        f"- Base: {base} ({base_sha_short})",
        f"- Head: {head} ({head_sha_short})",
    ]
    if plan is not None:
        lines.append(f"- Plan: {plan}")
    lines.extend(
        [
            "",
            "## Commits",
            "```text",
            commits or "_No commits in range._",
            "```",
            "",
            "## Diff Stat",
            "```text",
            stat or "_No changes in range._",
            "```",
            "",
            "## Diff",
            "```diff",
            diff or "_No changes in range._",
            "```",
        ]
    )
    return "\n".join(lines) + "\n"


def build_files_review_package(
    files: list[Path],
    label: str = "Workspace Files",
    max_bytes_per_file: int = 40_000,
) -> str:
    paths = [Path(file) for file in files]
    if not paths:
        raise ReviewPackageError("files must be non-empty")
    if max_bytes_per_file < 0:
        raise ReviewPackageError("max_bytes_per_file must be non-negative")
    for path in paths:
        if not path.is_file():
            raise ReviewPackageError(f"missing file: {path}")

    output = f"# Review Package\n\n- Mode: files\n- Label: {label}\n- Files: {len(paths)}\n"
    for path in paths:
        data = path.read_bytes()
        if len(data) > max_bytes_per_file:
            content = data[:max_bytes_per_file].decode("utf-8", errors="ignore")
            content += f"\n... [TRUNCATED after {max_bytes_per_file} bytes] ..."
        else:
            content = data.decode("utf-8", errors="replace")
        output += f"\n## {path.as_posix()}\n```text\n{content}"
        if not content.endswith("\n"):
            output += "\n"
        output += "```\n"
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write a deterministic markdown review package.")
    parser.add_argument("--mode", choices=("git", "files"), default="git")
    parser.add_argument("--out", required=True, help="output markdown path")
    parser.add_argument("--repo", default=".", help="git repository path")
    parser.add_argument("--base", help="base git ref")
    parser.add_argument("--head", default="HEAD", help="head git ref")
    parser.add_argument("--plan", help="plan label or path to record in the package")
    parser.add_argument("--context", type=int, default=10, help="diff context lines")
    parser.add_argument("--max-diff-bytes", type=int, default=200_000, help="maximum git diff bytes")
    parser.add_argument("--files", nargs="+", help="files to include in files mode")
    parser.add_argument("--label", default="Workspace Files", help="files mode label")
    parser.add_argument("--max-bytes-per-file", type=int, default=40_000, help="maximum bytes per file")
    args = parser.parse_args(argv)

    if args.mode == "git" and not args.base:
        print("error: --base is required when --mode git", file=sys.stderr)
        return 2
    if args.mode == "files" and not args.files:
        print("error: --files is required when --mode files", file=sys.stderr)
        return 2

    try:
        if args.mode == "git":
            package = build_git_review_package(
                Path(args.repo),
                args.base,
                args.head,
                plan=args.plan,
                context_lines=args.context,
                max_diff_bytes=args.max_diff_bytes,
            )
        else:
            package = build_files_review_package(
                [Path(file) for file in args.files],
                label=args.label,
                max_bytes_per_file=args.max_bytes_per_file,
            )
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(package)
    except (ReviewPackageError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(str(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
