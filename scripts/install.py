#!/usr/bin/env python3
"""Install H-O-D Superpowers (Hermes + Orca + Devin TUI worker pipeline).

Idempotently installs:
  1. <devin-config-dir>/worker/{write_worker_spec,review_package,hod_orchestrate}.py
  2. <devin-config-dir>/worker/contracts/orca-swe-*.md (9 contracts)
  3. <devin-config-dir>/worker/config.implementer.json
  4. <devin-config-dir>/worker/config.reviewer.json
  5. <hermes-home>/skills/autonomous-ai-agents/orca-devin-superpowers/SKILL.md
  6. <hermes-home>/skills/autonomous-ai-agents/orca-devin-superpowers/references/*.md (4 references)

Never modifies base Devin config.json, Hermes .env, config.yaml, or SOUL.md.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_NAMES = (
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
HELPER_SCRIPTS = ("write_worker_spec.py", "review_package.py", "hod_orchestrate.py")
SKILL_REFERENCES = ("preflight.md", "fix-loop.md", "final-review.md", "parallel-waves.md")
HOOK_EVENTS = (
    "SessionStart",
    "PreToolUse",
    "PostToolUse",
    "Stop",
    "SessionEnd",
    "UserPromptSubmit",
    "PostCompaction",
    "PermissionRequest",
)


def to_posix_path(path: Path) -> str:
    return path.resolve().as_posix()


def detect_hermes_home(override: Optional[str] = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    env_home = os.environ.get("HERMES_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidate = Path(local_app) / "hermes"
            if candidate.exists():
                return candidate.resolve()
    return (Path.home() / ".hermes").resolve()


def detect_devin_config_dir(override: Optional[str] = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return (Path(appdata) / "devin").resolve()
        return (Path.home() / "AppData" / "Roaming" / "devin").resolve()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return (Path(xdg) / "devin").resolve()
    return (Path.home() / ".config" / "devin").resolve()


def detect_orca_devin_hook(override: Optional[str] = None) -> Optional[Path]:
    if override:
        p = Path(override).expanduser().resolve()
        return p if p.exists() else p
    hooks_dir = Path.home() / ".orca" / "agent-hooks"
    candidates = ["devin-hook.cmd", "devin-hook.sh", "devin-hook"] if os.name == "nt" else ["devin-hook.sh", "devin-hook", "devin-hook.cmd"]
    for name in candidates:
        candidate = hooks_dir / name
        if candidate.is_file():
            return candidate.resolve()
    return None


def detect_python_cmd(override: Optional[str] = None) -> str:
    if override:
        return override
    if os.name == "nt":
        py_launcher = shutil.which("py")
        if py_launcher:
            major, minor = sys.version_info[:2]
            cmd = [py_launcher, f"-{major}.{minor}", "-c", "print('ok')"]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
                if proc.returncode == 0:
                    return f"py -{major}.{minor}"
            except OSError:
                pass
            return "py -3"
        return Path(sys.executable).resolve().as_posix()
    return "python3"


def load_json_if_exists(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def build_hooks_block(hook_path: Path) -> Dict[str, Any]:
    hook_cmd = to_posix_path(hook_path)
    entry = [
        {
            "hooks": [
                {
                    "type": "command",
                    "command": hook_cmd,
                    "timeout": 10,
                }
            ]
        }
    ]
    return {event: entry for event in HOOK_EVENTS}


def render_worker_config(
    template_path: Path,
    base_devin_config: Dict[str, Any],
    hook_path: Optional[Path],
) -> Dict[str, Any]:
    with open(template_path, "r", encoding="utf-8") as handle:
        config: Dict[str, Any] = json.load(handle)

    if isinstance(base_devin_config.get("devin"), dict):
        devin_section = dict(base_devin_config["devin"])
        if devin_section:
            config["devin"] = devin_section

    if isinstance(base_devin_config.get("shell"), dict):
        config["shell"] = dict(base_devin_config["shell"])

    if isinstance(base_devin_config.get("theme_mode"), str):
        config["theme_mode"] = base_devin_config["theme_mode"]

    if hook_path is not None and hook_path.is_file():
        config["hooks"] = build_hooks_block(hook_path)

    return config


def render_skill(
    template_path: Path,
    worker_dir: Path,
    python_cmd: str,
    hermes_home: Path,
) -> str:
    with open(template_path, "r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    scratch_example = to_posix_path(hermes_home / "cache" / "scratch") + "/sdd-<plan-slug>/"
    replacements = {
        "{{DEVIN_WORKER_DIR}}": to_posix_path(worker_dir),
        "{{PYTHON_CMD}}": python_cmd,
        "{{HERMES_SCRATCH_EXAMPLE}}": scratch_example,
    }
    for key, value in replacements.items():
        text = text.replace(key, value)
    if "{{" in text:
        raise ValueError(f"Unresolved template placeholder remained in rendered {template_path.name}")
    return text


def write_text_file(path: Path, content: str, dry_run: bool) -> None:
    if dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def copy_file(src: Path, dst: Path, dry_run: bool) -> None:
    if dry_run:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def copy_helper_script(src: Path, dst: Path, dry_run: bool) -> None:
    copy_file(src, dst, dry_run)
    if dry_run or os.name == "nt":
        return
    try:
        dst.chmod(0o755)
    except OSError:
        pass


def install(
    hermes_home: Path,
    devin_config_dir: Path,
    orca_hook: Optional[Path],
    python_cmd: str,
    dry_run: bool = False,
) -> Dict[str, Any]:
    worker_dir = devin_config_dir / "worker"
    contracts_dst = worker_dir / "contracts"
    skill_dir = hermes_home / "skills" / "autonomous-ai-agents" / "orca-devin-superpowers"
    skill_dst = skill_dir / "SKILL.md"
    references_dst = skill_dir / "references"

    base_config_path = devin_config_dir / "config.json"
    base_devin_config = load_json_if_exists(base_config_path)
    warnings: List[str] = []

    if not base_devin_config:
        warnings.append(
            f"Base Devin config not found at {base_config_path}. "
            "Run `devin` and sign in first, then re-run install.py so worker configs inherit your org_id."
        )
    elif not (isinstance(base_devin_config.get("devin"), dict) and base_devin_config["devin"].get("org_id")):
        warnings.append(
            f"No devin.org_id found in {base_config_path}. "
            "Sign in with `devin` and re-run install.py if workers report an auth/org error."
        )

    if orca_hook is None or not orca_hook.is_file():
        warnings.append(
            "Orca Devin status hook (~/.orca/agent-hooks/devin-hook.{cmd,sh}) not found; "
            "worker configs installed without hooks. Run `orca agent hooks on` and re-run install.py."
        )

    actions: List[str] = []

    # 1. Worker helper scripts
    for name in HELPER_SCRIPTS:
        src = REPO_ROOT / "worker" / name
        dst = worker_dir / name
        copy_helper_script(src, dst, dry_run)
        actions.append(to_posix_path(dst))

    # 2. contracts/*.md
    for name in CONTRACT_NAMES:
        src = REPO_ROOT / "worker" / "contracts" / name
        dst = contracts_dst / name
        copy_file(src, dst, dry_run)
        actions.append(to_posix_path(dst))

    # 3. Worker configs
    for role in ("implementer", "reviewer"):
        tmpl = REPO_ROOT / "worker" / f"config.{role}.template.json"
        dst = worker_dir / f"config.{role}.json"
        rendered_cfg = render_worker_config(tmpl, base_devin_config, orca_hook)
        write_text_file(dst, json.dumps(rendered_cfg, indent=2) + "\n", dry_run)
        actions.append(to_posix_path(dst))

    # 4. Hermes skill and reference docs
    skill_source_dir = REPO_ROOT / "skill" / "orca-devin-superpowers"
    skill_tmpl = skill_source_dir / "SKILL.md.tmpl"
    rendered_skill = render_skill(skill_tmpl, worker_dir, python_cmd, hermes_home)
    write_text_file(skill_dst, rendered_skill, dry_run)
    actions.append(to_posix_path(skill_dst))

    for name in SKILL_REFERENCES:
        reference_tmpl = skill_source_dir / "references" / f"{name}.tmpl"
        rendered_reference = render_skill(reference_tmpl, worker_dir, python_cmd, hermes_home)
        reference_dst = references_dst / name
        write_text_file(reference_dst, rendered_reference, dry_run)
        actions.append(to_posix_path(reference_dst))

    return {
        "ok": True,
        "dry_run": dry_run,
        "hermes_home": to_posix_path(hermes_home),
        "devin_config_dir": to_posix_path(devin_config_dir),
        "devin_worker_dir": to_posix_path(worker_dir),
        "python_cmd": python_cmd,
        "orca_hook": to_posix_path(orca_hook) if (orca_hook and orca_hook.is_file()) else None,
        "org_id_inherited": bool(isinstance(base_devin_config.get("devin"), dict) and base_devin_config["devin"].get("org_id")),
        "files": actions,
        "warnings": warnings,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Install H-O-D Superpowers pipeline files.")
    parser.add_argument("--hermes-home", help="Target HERMES_HOME directory (auto-detected if omitted)")
    parser.add_argument("--devin-config-dir", help="Target Devin config directory (auto-detected if omitted)")
    parser.add_argument("--orca-hook", help="Explicit path to Orca's devin-hook script")
    parser.add_argument("--python-cmd", help="Python command embedded in SKILL.md (e.g. 'py -3.13' or 'python3')")
    parser.add_argument("--dry-run", action="store_true", help="Print planned changes without writing files")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    hermes_home = detect_hermes_home(args.hermes_home)
    devin_config_dir = detect_devin_config_dir(args.devin_config_dir)
    orca_hook = detect_orca_devin_hook(args.orca_hook)
    python_cmd = detect_python_cmd(args.python_cmd)

    result = install(
        hermes_home=hermes_home,
        devin_config_dir=devin_config_dir,
        orca_hook=orca_hook,
        python_cmd=python_cmd,
        dry_run=args.dry_run,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        mode = "[DRY-RUN] " if args.dry_run else ""
        print(f"{mode}H-O-D Superpowers install complete")
        print(f"  HERMES_HOME:      {result['hermes_home']}")
        print(f"  DEVIN_WORKER_DIR: {result['devin_worker_dir']}")
        print(f"  PYTHON_CMD:       {result['python_cmd']}")
        print(f"  ORCA_HOOK:        {result['orca_hook'] or 'not found'}")
        print(f"  ORG_ID_INHERITED: {result['org_id_inherited']}")
        print(f"  Files ({len(result['files'])}):")
        for f in result["files"]:
            print(f"    - {f}")
        print("  Recommended: merge snippets/hermes-soul-snippet.md into SOUL.md.")
        for w in result["warnings"]:
            print(f"  WARNING: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
