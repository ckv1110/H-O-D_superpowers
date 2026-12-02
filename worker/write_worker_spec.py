#!/usr/bin/env python3
"""Concatenate an Orca worker contract and task body into one worker spec."""

import argparse
import sys
from pathlib import Path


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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write an Orca worker spec from contract and body files.")
    parser.add_argument("--contract", required=True, help="UTF-8 contract markdown path")
    parser.add_argument("--body", required=True, help="UTF-8 task body markdown path")
    parser.add_argument("--out", required=True, help="output spec path")
    args = parser.parse_args(argv)

    contract_path = Path(args.contract)
    body_path = Path(args.body)
    out_path = Path(args.out)
    contract = read_input(contract_path, "contract")
    body = read_input(body_path, "body")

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
