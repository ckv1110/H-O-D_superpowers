#!/usr/bin/env python3
"""Concatenate an Orca worker contract and task body into one worker spec."""

import argparse
import os
import re
import sys
from pathlib import Path


def _normalize_path(path):
    """Convert MSYS-style paths (/e/...) to native paths on Windows."""
    s = str(path)
    if os.name == "nt":
        match = re.match(r"^/([A-Za-z])/(.*)$", s)
        if match:
            s = f"{match.group(1).upper()}:/{match.group(2)}"
    return Path(s)


OBJECTIVE_HEADING_RE = re.compile(r"(?m)^##[ \t]+Objective[ \t]*\r?$")
NEXT_HEADING_RE = re.compile(r"(?m)^##\s")
TEMPLATE_TOKEN_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")


def read_input(path, label):
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        print(f"error: missing {label} input: {path}", file=sys.stderr)
        raise SystemExit(2)
    except OSError as exc:
        print(f"error: cannot read {label} input {path}: {exc}", file=sys.stderr)
        raise SystemExit(2)
    except UnicodeDecodeError as exc:
        print(f"error: {label} input is not valid UTF-8 {path}: {exc}", file=sys.stderr)
        raise SystemExit(2)


def _require_path_errors(require_paths):
    errors = []
    for path in require_paths:
        if not _normalize_path(path).is_file():
            errors.append(f"required path does not exist or is not a file: {path}")
    return errors


def validate_spec_inputs(contract: str, body: str, require_paths: list[Path]) -> list[str]:
    errors = []
    if not contract.strip():
        errors.append("contract is empty")
    if not body.strip():
        errors.append("body is empty")

    objective_match = OBJECTIVE_HEADING_RE.search(body)
    if objective_match is None:
        errors.append("body is missing a ## Objective heading")
    else:
        remainder = body[objective_match.end() :]
        next_heading = NEXT_HEADING_RE.search(remainder)
        objective_section = remainder[: next_heading.start()] if next_heading else remainder
        objective_lines = [line.strip() for line in objective_section.splitlines() if line.strip()]
        if not objective_lines:
            errors.append("## Objective section is empty")
        elif all(line.startswith("<") and line.endswith(">") for line in objective_lines):
            errors.append("## Objective section contains only template placeholders")

    tokens = sorted(set(TEMPLATE_TOKEN_RE.findall(contract)) | set(TEMPLATE_TOKEN_RE.findall(body)))
    if tokens:
        errors.append("unresolved template tokens in contract or body: " + ", ".join(tokens))

    errors.extend(_require_path_errors(require_paths))
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write an Orca worker spec from contract and body files.")
    parser.add_argument("--contract", required=True, help="UTF-8 contract markdown path")
    parser.add_argument("--body", required=True, help="UTF-8 task body markdown path")
    parser.add_argument("--out", required=True, help="output spec path")
    parser.add_argument("--validate", action="store_true", help="validate spec structure before writing")
    parser.add_argument(
        "--require-path",
        action="append",
        default=[],
        help="required context file path; repeatable and checked before writing",
    )
    args = parser.parse_args(argv)

    contract_path = _normalize_path(args.contract)
    body_path = _normalize_path(args.body)
    out_path = _normalize_path(args.out)
    contract = read_input(contract_path, "contract")
    body = read_input(body_path, "body")
    require_paths = [_normalize_path(path) for path in args.require_path]

    if args.validate:
        validation_errors = validate_spec_inputs(contract, body, require_paths)
    else:
        validation_errors = _require_path_errors(require_paths)
    if validation_errors:
        for error in validation_errors:
            print(f"error: validation failed: {error}", file=sys.stderr)
        return 2

    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="") as handle:
            handle.write(contract + "\n\n" + body)
    except OSError as exc:
        print(f"error: cannot write output {out_path}: {exc}", file=sys.stderr)
        return 2
    print(str(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
