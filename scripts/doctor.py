#!/usr/bin/env python3
"""Verify prerequisites and installation of H-O-D Superpowers."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from install import (  # noqa: E402
    CONTRACT_NAMES,
    detect_devin_config_dir,
    detect_hermes_home,
    detect_orca_devin_hook,
)


def run_cmd(cmd: List[str], timeout: int = 15) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def resolve_orca_bin() -> Optional[str]:
    env_cmd = os.environ.get("ORCA_CLI_COMMAND")
    if env_cmd and Path(env_cmd).exists():
        return env_cmd
    return shutil.which("orca") or shutil.which("orca-ide")


def check_all(
    hermes_home: Path,
    devin_config_dir: Path,
    skip_cli: bool = False,
) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str, fix: Optional[str] = None, required: bool = True) -> None:
        checks.append(
            {
                "name": name,
                "ok": ok,
                "required": required,
                "detail": detail,
                "fix": fix,
            }
        )

    worker_dir = devin_config_dir / "worker"
    contracts_dir = worker_dir / "contracts"
    skill_path = hermes_home / "skills" / "autonomous-ai-agents" / "orca-devin-superpowers" / "SKILL.md"

    # 1. CLI & runtime checks
    if not skip_cli:
        orca_bin = resolve_orca_bin()
        if orca_bin:
            rc, out, err = run_cmd([orca_bin, "status", "--json"])
            record(
                "orca_cli",
                rc == 0,
                f"{orca_bin} (status rc={rc})" if rc == 0 else (err or out),
                "Install/start Orca Desktop and ensure `orca` or ORCA_CLI_COMMAND is available.",
            )
            rc_h, out_h, err_h = run_cmd([orca_bin, "agent", "hooks", "status", "--json"])
            hermes_hook_ok = False
            if rc_h == 0:
                try:
                    data = json.loads(out_h)
                    for item in data.get("result", {}).get("statuses", []):
                        if item.get("agent") == "hermes" and item.get("managedHooksPresent"):
                            hermes_hook_ok = True
                except ValueError:
                    pass
            record(
                "orca_hermes_hooks",
                hermes_hook_ok,
                "Orca managed Hermes status hooks active" if hermes_hook_ok else "Hermes hooks not reported as installed",
                'Run `"$ORCA" agent hooks on` (or enable Agent Status Hooks in Orca Desktop).',
            )
        else:
            record(
                "orca_cli",
                False,
                "orca executable not found",
                "Install Orca Desktop and ensure `orca` is on PATH or ORCA_CLI_COMMAND is set.",
            )

        devin_bin = shutil.which("devin")
        if devin_bin:
            rc, out, err = run_cmd([devin_bin, "--version"])
            record(
                "devin_cli",
                rc == 0,
                out or err or devin_bin,
                "Install Devin CLI and ensure `devin` is on PATH.",
            )
        else:
            record("devin_cli", False, "devin not found on PATH", "Install Devin CLI and sign in with `devin`.")

        hermes_bin = shutil.which("hermes")
        record(
            "hermes_cli",
            bool(hermes_bin),
            hermes_bin or "hermes not found on PATH",
            "Install Hermes Agent (v0.23.1+) and ensure `hermes` is on PATH.",
        )

        superpowers_dir = hermes_home / "plugins" / "superpowers"
        record(
            "superpowers_plugin",
            superpowers_dir.is_dir(),
            str(superpowers_dir) if superpowers_dir.is_dir() else f"Missing {superpowers_dir}",
            "Run `hermes plugins install https://github.com/obra/superpowers.git --enable`.",
        )

        # Bundled Orca skills
        agents_skills = Path.home() / ".agents" / "skills"
        hermes_auto_skills = hermes_home / "skills" / "autonomous-ai-agents"
        for skill_name in ("orca-cli", "orchestration"):
            present = (agents_skills / skill_name).exists() or (hermes_auto_skills / skill_name).exists()
            record(
                f"orca_skill_{skill_name}",
                present,
                "installed" if present else f"Missing {skill_name}",
                'Run `"$ORCA" skills install --skill orca-cli --skill orchestration`.',
            )

    # 2. Base Devin config
    base_cfg = devin_config_dir / "config.json"
    base_org_ok = False
    if base_cfg.is_file():
        try:
            data = json.loads(base_cfg.read_text(encoding="utf-8"))
            base_org_ok = bool(isinstance(data.get("devin"), dict) and data["devin"].get("org_id"))
        except (OSError, ValueError):
            pass
    record(
        "devin_base_config",
        base_org_ok,
        f"org_id present in {base_cfg}" if base_org_ok else f"Missing or no org_id in {base_cfg}",
        "Launch `devin` once and sign in so config.json contains your devin.org_id, then re-run install.py.",
    )

    # 3. Worker files
    spec_helper = worker_dir / "write_worker_spec.py"
    record(
        "write_worker_spec",
        spec_helper.is_file(),
        str(spec_helper) if spec_helper.is_file() else f"Missing {spec_helper}",
        "Run `scripts/install.py`.",
    )

    missing_contracts = [c for c in CONTRACT_NAMES if not (contracts_dir / c).is_file()]
    record(
        "worker_contracts",
        not missing_contracts,
        f"All {len(CONTRACT_NAMES)} contracts present" if not missing_contracts else f"Missing: {', '.join(missing_contracts)}",
        "Run `scripts/install.py`.",
    )

    # Implementer config
    impl_cfg_path = worker_dir / "config.implementer.json"
    impl_ok = False
    impl_detail = f"Missing {impl_cfg_path}"
    if impl_cfg_path.is_file():
        try:
            cfg = json.loads(impl_cfg_path.read_text(encoding="utf-8"))
            has_isolation = isinstance(cfg.get("read_config_from"), dict) and cfg["read_config_from"].get("cloud") is False
            denies_edit = "edit" in (cfg.get("permissions", {}).get("deny") or [])
            impl_ok = has_isolation and not denies_edit
            impl_detail = f"valid (hooks={'hooks' in cfg}, org_id={'org_id' in (cfg.get('devin') or {})})"
        except (OSError, ValueError) as exc:
            impl_detail = f"Invalid JSON: {exc}"
    record("config_implementer", impl_ok, impl_detail, "Run `scripts/install.py`.")

    # Reviewer config
    rev_cfg_path = worker_dir / "config.reviewer.json"
    rev_ok = False
    rev_detail = f"Missing {rev_cfg_path}"
    if rev_cfg_path.is_file():
        try:
            cfg = json.loads(rev_cfg_path.read_text(encoding="utf-8"))
            denies_edit = "edit" in (cfg.get("permissions", {}).get("deny") or [])
            rev_ok = denies_edit
            rev_detail = f"valid (edit denied={denies_edit}, hooks={'hooks' in cfg})"
        except (OSError, ValueError) as exc:
            rev_detail = f"Invalid JSON: {exc}"
    record("config_reviewer", rev_ok, rev_detail, "Run `scripts/install.py`.")

    # Orca Devin hook file (recommended)
    hook_path = detect_orca_devin_hook()
    record(
        "orca_devin_hook_script",
        bool(hook_path and hook_path.is_file()),
        str(hook_path) if hook_path else "Not found in ~/.orca/agent-hooks/",
        'Run `"$ORCA" agent hooks on` and re-run `scripts/install.py`.',
        required=not skip_cli,
    )

    # 4. Hermes skill rendered cleanly
    skill_ok = False
    skill_detail = f"Missing {skill_path}"
    if skill_path.is_file():
        text = skill_path.read_text(encoding="utf-8")
        unresolved = "{{" in text and "}}" in text
        has_helper = "write_worker_spec.py" in text
        skill_ok = (not unresolved) and has_helper
        skill_detail = str(skill_path) if skill_ok else f"Unresolved template placeholders or missing helper ref in {skill_path}"
    record("hermes_skill", skill_ok, skill_detail, "Run `scripts/install.py`.")

    # 5. Live smoke test of write_worker_spec.py
    smoke_ok = False
    smoke_detail = "Skipped (helper or contract missing)"
    medium_contract = contracts_dir / "orca-swe-medium.md"
    if spec_helper.is_file() and medium_contract.is_file():
        with tempfile.TemporaryDirectory(prefix="hod-doctor-") as tmp:
            body_p = Path(tmp) / "body.md"
            out_p = Path(tmp) / "spec.md"
            body_p.write_text("## Objective\nSmoke test\n", encoding="utf-8")
            rc, out, err = run_cmd(
                [
                    sys.executable,
                    str(spec_helper),
                    "--contract",
                    str(medium_contract),
                    "--body",
                    str(body_p),
                    "--out",
                    str(out_p),
                ]
            )
            if rc == 0 and out_p.is_file():
                rendered = out_p.read_text(encoding="utf-8")
                smoke_ok = "Orca-dispatched implementation worker" in rendered and "## Objective\nSmoke test" in rendered
                smoke_detail = "write_worker_spec.py concatenation verified"
            else:
                smoke_detail = err or out or f"rc={rc}"
    record("write_worker_spec_smoke", smoke_ok, smoke_detail, "Re-run `scripts/install.py` and verify Python 3.9+.")

    failed_required = [c for c in checks if c["required"] and not c["ok"]]
    return {
        "ok": len(failed_required) == 0,
        "hermes_home": str(hermes_home),
        "devin_config_dir": str(devin_config_dir),
        "checks": checks,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify H-O-D Superpowers installation and dependencies.")
    parser.add_argument("--hermes-home", help="Target HERMES_HOME directory")
    parser.add_argument("--devin-config-dir", help="Target Devin config directory")
    parser.add_argument("--skip-cli", action="store_true", help="Skip live CLI/plugin checks (check installed files only)")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    result = check_all(
        hermes_home=detect_hermes_home(args.hermes_home),
        devin_config_dir=detect_devin_config_dir(args.devin_config_dir),
        skip_cli=args.skip_cli,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in result["checks"]:
            tag = "PASS" if item["ok"] else ("FAIL" if item["required"] else "WARN")
            print(f"[{tag}] {item['name']}: {item['detail']}")
            if not item["ok"] and item.get("fix"):
                print(f"       Fix: {item['fix']}")
        print(f"\nOverall: {'PASS' if result['ok'] else 'FAIL'}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
