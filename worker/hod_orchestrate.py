#!/usr/bin/env python3
"""Wrap Orca CLI worker launch, wave, and release operations."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


def resolve_orca_cmd(override: str | None = None) -> str:
    if override:
        return override
    env_command = os.environ.get("ORCA_CLI_COMMAND")
    return env_command if env_command else "orca"


def _normalize_cwd(cwd: str | Path) -> Path:
    s = str(cwd)
    if os.name == "nt":
        match = re.match(r"^/([A-Za-z])/(.*)$", s)
        if match:
            s = f"{match.group(1).upper()}:/{match.group(2)}"
    path = Path(s).expanduser()
    if path.is_absolute():
        return path.resolve()
    return path


def build_devin_command(
    config_path: Path,
    model: str,
    permission_mode: str = "normal",
    respect_workspace_trust: bool = False,
    cwd: Path | None = None,
) -> str:
    config_posix = Path(config_path).as_posix()
    command = (
        f"devin --config {shlex.quote(config_posix)} --model {shlex.quote(str(model))} "
        f"--permission-mode {shlex.quote(str(permission_mode))}"
    )
    if not respect_workspace_trust:
        command += " --respect-workspace-trust false"
    if cwd is not None:
        command = f"cd {shlex.quote(_normalize_cwd(cwd).as_posix())} && {command}"
    return command


def plan_grid_splits(count: int) -> list[tuple[int, str]]:
    topologies = {
        1: [],
        2: [(0, "horizontal")],
        3: [(0, "horizontal"), (1, "vertical")],
        4: [(0, "horizontal"), (0, "vertical"), (1, "vertical")],
    }
    if not isinstance(count, int) or isinstance(count, bool) or count not in topologies:
        raise ValueError("grid layout supports 1 to 4 panes")
    return list(topologies[count])


def run_orca_json(
    orca_cmd: str,
    args: list[str],
    env: dict[str, str] | None = None,
    runner=subprocess.run,
) -> tuple[int, dict | None, str]:
    run_env = env if env is not None else os.environ.copy()
    try:
        proc = runner(
            [orca_cmd, *[str(arg) for arg in args]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=run_env,
        )
    except OSError as exc:
        return 127, None, str(exc)

    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    try:
        parsed = json.loads(stdout)
    except json.JSONDecodeError as exc:
        detail = f"invalid JSON output: {exc}; stdout: {stdout.strip()}; stderr: {stderr.strip()}"
        return proc.returncode, None, detail
    if not isinstance(parsed, dict):
        detail = f"JSON output is not an object; stdout: {stdout.strip()}; stderr: {stderr.strip()}"
        return proc.returncode, None, detail

    error = ""
    if proc.returncode != 0:
        error = stderr.strip() or _payload_error(parsed) or stdout.strip() or f"exit code {proc.returncode}"
    return proc.returncode, parsed, error


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _first(*values: Any) -> str | None:
    for value in values:
        if isinstance(value, str) and value:
            return value
        if value is not None and not isinstance(value, (bool, dict, list)):
            return str(value)
    return None


def _nested(value: Any, *keys: str) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _extract_terminal_handle(payload: dict | None) -> str | None:
    data = _dict(payload)
    result = _dict(data.get("result"))
    return _first(
        result.get("terminalHandle"),
        result.get("handle"),
        _nested(result, "split", "handle"),
        _nested(result, "terminal", "terminalHandle"),
        _nested(result, "terminal", "handle"),
        _nested(result, "terminal", "id"),
        data.get("terminalHandle"),
        data.get("handle"),
    )


def _extract_task_id(payload: dict | None) -> str | None:
    data = _dict(payload)
    result = _dict(data.get("result"))
    return _first(
        _nested(result, "task", "id"),
        result.get("taskId"),
        result.get("id"),
        data.get("taskId"),
    )


def _extract_dispatch_id(payload: dict | None) -> str | None:
    data = _dict(payload)
    result = _dict(data.get("result"))
    return _first(
        _nested(result, "dispatch", "id"),
        result.get("dispatchId"),
        result.get("id"),
        data.get("dispatchId"),
    )


def _extract_blocked_reason(payload: dict | None) -> str | None:
    data = _dict(payload)
    return _first(_nested(data, "result", "blockedReason"), data.get("blockedReason"))


def _extract_stage(payload: dict | None) -> str | None:
    data = _dict(payload)
    result = _dict(data.get("result"))
    return _first(_nested(result, "dispatch", "stage"), result.get("stage"), data.get("stage"))


def _payload_error(payload: dict | None) -> str | None:
    data = _dict(payload)
    for container in (data, _dict(data.get("result"))):
        error = container.get("error")
        if isinstance(error, str) and error:
            return error
        if isinstance(error, dict):
            message = _first(error.get("message"), error.get("detail"), error.get("reason"))
            if message:
                return message
        if container.get("ok") is False:
            message = _first(container.get("message"), container.get("detail"))
            if message:
                return message
    return None


def _operation_failed(returncode: int, payload: dict | None) -> bool:
    if returncode != 0 or payload is None:
        return True
    result = _dict(payload.get("result"))
    return bool(
        payload.get("ok") is False
        or payload.get("error")
        or result.get("ok") is False
        or result.get("error")
    )


def _failure_message(action: str, returncode: int, payload: dict | None, error: str) -> str:
    detail = error or _payload_error(payload)
    if detail:
        return f"{action} failed: {detail}"
    return f"{action} failed with exit code {returncode}"


def _argv(orca_cmd: str, args: list[str]) -> list[str]:
    return [orca_cmd, *[str(arg) for arg in args]]


def _execute_orca(
    orca_cmd: str,
    args: list[str],
    commands: list[list[str]],
    env: dict[str, str] | None,
    runner,
) -> tuple[int, dict | None, str]:
    commands.append(_argv(orca_cmd, args))
    return run_orca_json(orca_cmd, args, env=env, runner=runner)


def _launch_receipt(
    ok: bool,
    task_id: str | None,
    terminal_handle: str | None = None,
    dispatch_id: str | None = None,
    stage: str | None = None,
    trust_confirmed: bool = False,
    error: str | None = None,
    commands: list[list[str]] | None = None,
) -> dict:
    return {
        "ok": ok,
        "task_id": task_id,
        "terminal_handle": terminal_handle,
        "dispatch_id": dispatch_id,
        "stage": stage,
        "trust_confirmed": trust_confirmed,
        "error": error,
        "commands": list(commands or []),
    }


def _validate_launch_inputs(
    worktree: str | None,
    title: str | None,
    config: Path | str | None,
    model: str | None,
    task_id: str | None,
    run_id: str | None,
    spec_file: Path | str | None,
) -> None:
    if not worktree:
        raise ValueError("worktree is required")
    if not title:
        raise ValueError("title is required")
    if not config:
        raise ValueError("config is required")
    if not model:
        raise ValueError("model is required")
    if task_id and (run_id or spec_file):
        raise ValueError("provide either task_id or run_id with spec_file, not both")
    if not task_id and not (run_id and spec_file):
        raise ValueError("provide either task_id or both run_id and spec_file")


def _task_create_args(title: str, run_id: str, spec_file: Path, deps: list[str] | None) -> list[str]:
    args = [
        "orchestration", "task-create", "--environment", "local",
        "--run", str(run_id), "--task-title", title, "--display-name", title,
        "--spec-file", Path(spec_file).as_posix(),
    ]
    if deps:
        args.extend(["--deps", json.dumps([str(dep) for dep in deps])])
    return [*args, "--json"]


def _effective_shell(shell: str | None, cwd: Path | None) -> str | None:
    if shell:
        return shell
    return "git-bash" if os.name == "nt" and cwd is not None else None


def _worktree_show_args(cwd: Path) -> list[str]:
    return [
        "worktree", "show", "--environment", "local", "--worktree", _normalize_cwd(cwd).as_posix(), "--json",
    ]


def _extract_worktree_selector(payload: dict | None) -> str | None:
    data = _dict(payload)
    result = _dict(data.get("result"))
    worktree = _dict(result.get("worktree")) or _dict(data.get("worktree"))
    if not worktree:
        return None

    worktree_id = _first(worktree.get("id"))
    if not worktree_id or "::" not in worktree_id:
        return None

    selector = _first(_nested(worktree, "address", "worktree"), worktree.get("selector"))
    if selector:
        return selector

    identity_key = _nested(worktree, "identity", "key")
    if isinstance(identity_key, str) and identity_key:
        if identity_key.startswith("identity:"):
            return identity_key
        return f"identity:{identity_key}"

    if worktree_id.startswith(("id:", "identity:")):
        return worktree_id
    return f"id:{worktree_id}"


def _resolve_cwd_worktree(
    orca_cmd: str,
    cwd: Path,
    commands: list[list[str]],
    env: dict[str, str] | None,
    runner,
) -> str | None:
    rc, payload, _error = _execute_orca(orca_cmd, _worktree_show_args(cwd), commands, env, runner)
    if _operation_failed(rc, payload):
        return None
    return _extract_worktree_selector(payload)


def _terminal_create_args(worktree: str, title: str, devin_command: str, shell: str | None) -> list[str]:
    return [
        "terminal", "create", "--environment", "local", "--worktree", worktree,
        "--title", title,
        *(["--shell", shell] if shell else []),
        "--command", devin_command, "--json",
    ]


def _terminal_split_args(anchor_handle: str, direction: str, devin_command: str) -> list[str]:
    return [
        "terminal", "split", "--environment", "local", "--terminal", anchor_handle,
        "--direction", direction, "--command", devin_command, "--json",
    ]


def _terminal_wait_args(terminal_handle: str, wait_timeout_ms: int) -> list[str]:
    return [
        "terminal", "wait", "--environment", "local", "--terminal", terminal_handle,
        "--for", "tui-idle", "--timeout-ms", str(wait_timeout_ms), "--json",
    ]


def _terminal_send_enter_args(terminal_handle: str) -> list[str]:
    return [
        "terminal", "send", "--environment", "local", "--terminal", terminal_handle,
        "--enter", "--json",
    ]


def _worker_start_args(task_id: str, terminal_handle: str, retry_of: str | None) -> list[str]:
    return [
        "orchestration", "worker-start", "--environment", "local",
        "--task", str(task_id), "--terminal", terminal_handle,
        *(["--retry-of", retry_of] if retry_of else []),
        "--json",
    ]


def _set_pane_title_args(terminal_handle: str, title: str) -> list[str]:
    return [
        "terminal", "set-pane-title", "--environment", "local", "--terminal", terminal_handle,
        "--title", title, "--json",
    ]


def _terminal_close_args(terminal_handle: str, close_tab: bool) -> list[str]:
    return [
        "terminal", "close", "--environment", "local", "--terminal", terminal_handle,
        *(["--tab"] if close_tab else []),
        "--json",
    ]


def _worker_release_args(dispatch_id: str) -> list[str]:
    return [
        "orchestration", "worker-release", "--environment", "local",
        "--dispatch", dispatch_id, "--json",
    ]


def _wait_for_terminal(
    orca_cmd: str,
    terminal_handle: str,
    wait_timeout_ms: int,
    auto_trust: bool,
    commands: list[list[str]],
    env: dict[str, str] | None,
    runner,
) -> tuple[bool, bool, str | None]:
    wait_args = _terminal_wait_args(terminal_handle, wait_timeout_ms)
    returncode, payload, error = _execute_orca(orca_cmd, wait_args, commands, env, runner)
    trust_confirmed = False

    if _extract_blocked_reason(payload) == "agent-trust-workspace":
        if not auto_trust:
            return False, False, "terminal wait blocked by agent-trust-workspace; enable auto_trust to confirm"
        send_rc, send_payload, send_error = _execute_orca(
            orca_cmd, _terminal_send_enter_args(terminal_handle), commands, env, runner
        )
        if _operation_failed(send_rc, send_payload):
            return False, False, _failure_message("terminal send", send_rc, send_payload, send_error)
        trust_confirmed = True
        returncode, payload, error = _execute_orca(orca_cmd, wait_args, commands, env, runner)
        if _extract_blocked_reason(payload) == "agent-trust-workspace":
            return False, trust_confirmed, "terminal remained blocked by agent-trust-workspace after confirmation"

    if _operation_failed(returncode, payload):
        return False, trust_confirmed, _failure_message("terminal wait", returncode, payload, error)
    return True, trust_confirmed, None


def launch_worker(
    worktree: str,
    title: str,
    config: Path,
    model: str,
    task_id: str | None = None,
    run_id: str | None = None,
    spec_file: Path | None = None,
    deps: list[str] | None = None,
    retry_of: str | None = None,
    cwd: Path | None = None,
    shell: str | None = None,
    permission_mode: str = "normal",
    respect_workspace_trust: bool = False,
    wait_timeout_ms: int = 60000,
    auto_trust: bool = False,
    dry_run: bool = False,
    orca_cmd: str | None = None,
    env: dict[str, str] | None = None,
    runner=subprocess.run,
) -> dict:
    _validate_launch_inputs(worktree, title, config, model, task_id, run_id, spec_file)
    resolved_orca = resolve_orca_cmd(orca_cmd)
    cwd_path = _normalize_cwd(cwd) if cwd is not None else None
    commands: list[list[str]] = []
    task_args = [] if task_id else _task_create_args(title, str(run_id), Path(spec_file), deps)

    if dry_run:
        devin_command = build_devin_command(
            Path(config), model, permission_mode, respect_workspace_trust, cwd_path
        )
        create_args = _terminal_create_args(
            worktree, title, devin_command, _effective_shell(shell, cwd_path)
        )
        terminal_ref = "<terminal-handle>"
        task_ref = task_id or "<task-id>"
        planned = []
        if task_args:
            planned.append(_argv(resolved_orca, task_args))
        planned.extend(
            [
                _argv(resolved_orca, create_args),
                _argv(resolved_orca, _terminal_wait_args(terminal_ref, wait_timeout_ms)),
                _argv(resolved_orca, _worker_start_args(task_ref, terminal_ref, retry_of)),
            ]
        )
        return _launch_receipt(True, task_id, commands=planned)

    effective_task_id = task_id
    if task_args:
        rc, payload, error = _execute_orca(resolved_orca, task_args, commands, env, runner)
        if _operation_failed(rc, payload):
            message = _failure_message("orchestration task-create", rc, payload, error)
            return _launch_receipt(False, None, error=message, commands=commands)
        effective_task_id = _extract_task_id(payload)
        if effective_task_id is None:
            return _launch_receipt(
                False, None, error="orchestration task-create did not return a task id", commands=commands
            )

    terminal_worktree = worktree
    command_cwd = cwd_path
    if cwd_path is not None:
        cwd_worktree = _resolve_cwd_worktree(resolved_orca, cwd_path, commands, env, runner)
        if cwd_worktree:
            terminal_worktree = cwd_worktree
            command_cwd = None

    devin_command = build_devin_command(
        Path(config), model, permission_mode, respect_workspace_trust, command_cwd
    )
    create_args = _terminal_create_args(
        terminal_worktree, title, devin_command, _effective_shell(shell, cwd_path)
    )
    rc, payload, error = _execute_orca(resolved_orca, create_args, commands, env, runner)
    if _operation_failed(rc, payload):
        message = _failure_message("terminal create", rc, payload, error)
        return _launch_receipt(False, effective_task_id, error=message, commands=commands)
    terminal_handle = _extract_terminal_handle(payload)
    if terminal_handle is None:
        return _launch_receipt(
            False,
            effective_task_id,
            error="terminal create did not return a terminal handle",
            commands=commands,
        )

    wait_ok, trust_confirmed, wait_error = _wait_for_terminal(
        resolved_orca, terminal_handle, wait_timeout_ms, auto_trust, commands, env, runner
    )
    if not wait_ok:
        return _launch_receipt(
            False,
            effective_task_id,
            terminal_handle,
            trust_confirmed=trust_confirmed,
            error=wait_error,
            commands=commands,
        )

    start_args = _worker_start_args(str(effective_task_id), terminal_handle, retry_of)
    rc, payload, error = _execute_orca(resolved_orca, start_args, commands, env, runner)
    if _operation_failed(rc, payload):
        message = _failure_message("orchestration worker-start", rc, payload, error)
        return _launch_receipt(
            False,
            effective_task_id,
            terminal_handle,
            trust_confirmed=trust_confirmed,
            error=message,
            commands=commands,
        )
    dispatch_id = _extract_dispatch_id(payload)
    if dispatch_id is None:
        return _launch_receipt(
            False,
            effective_task_id,
            terminal_handle,
            trust_confirmed=trust_confirmed,
            error="orchestration worker-start did not return a dispatch id",
            commands=commands,
        )
    return _launch_receipt(
        True,
        effective_task_id,
        terminal_handle,
        dispatch_id,
        _extract_stage(payload),
        trust_confirmed,
        commands=commands,
    )


def _validate_deps_list(value: list[Any]) -> list[str]:
    if any(not isinstance(dep, str) for dep in value):
        raise ValueError("deps entries must be strings")
    return list(value)


def _deps_from_string(value: str) -> list[str]:
    stripped = value.strip()
    if stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"deps must be a comma-separated list or JSON array: {exc}") from exc
        if not isinstance(parsed, list):
            raise ValueError("deps JSON value must be an array")
        return _validate_deps_list(parsed)
    return [part.strip() for part in stripped.split(",") if part.strip()]


def _normalize_deps(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _deps_from_string(value)
    if not isinstance(value, list):
        raise ValueError("deps must be a comma-separated string or a list of strings")
    return _validate_deps_list(value)


def _normalize_wave_item(item: dict, index: int, require_worktree: bool) -> dict:
    if not isinstance(item, dict):
        raise ValueError(f"manifest item {index} is not an object")
    task_id = item.get("task_id") or item.get("task")
    run_id = item.get("run_id") or item.get("run")
    spec_file = item.get("spec_file") or item.get("spec-file")
    worktree = item.get("worktree")
    if require_worktree and not worktree:
        raise ValueError(f"manifest item {index} is missing worktree")
    _validate_launch_inputs(
        worktree or "grid-parent", item.get("title"), item.get("config"), item.get("model"),
        task_id, run_id, spec_file,
    )
    return {
        "worktree": worktree,
        "title": item.get("title"),
        "config": Path(item.get("config")),
        "model": item.get("model"),
        "task_id": task_id,
        "run_id": run_id,
        "spec_file": Path(spec_file) if spec_file is not None else None,
        "deps": _normalize_deps(item.get("deps")),
        "retry_of": item.get("retry_of") or item.get("retry-of"),
        "cwd": _normalize_cwd(item["cwd"]) if item.get("cwd") is not None else None,
        "shell": item.get("shell"),
        "permission_mode": item.get("permission_mode", item.get("permission-mode", "normal")),
        "respect_workspace_trust": bool(
            item.get("respect_workspace_trust", item.get("respect-workspace-trust", False))
        ),
        "wait_timeout_ms": int(item.get("wait_timeout_ms", item.get("wait-timeout-ms", 60000))),
    }


def _combined_commands(setup_commands: list[list[str]], results: list[dict]) -> list[list[str]]:
    commands = list(setup_commands)
    for result in results:
        commands.extend(result.get("commands", []))
    return commands


def _wave_output(
    layout: str,
    tab_anchor_handle: str | None,
    results: list[dict],
    setup_commands: list[list[str]],
    warnings: list[str] | None = None,
) -> dict:
    output = {
        "ok": all(result.get("ok") for result in results),
        "layout": layout,
        "tab_anchor_handle": tab_anchor_handle,
        "results": results,
        "succeeded": [result for result in results if result.get("ok")],
        "failed": [result for result in results if not result.get("ok")],
        "commands": _combined_commands(setup_commands, results),
    }
    if warnings:
        output["warnings"] = list(warnings)
    return output


def _launch_tabs_wave(
    items: list[dict],
    clamped_workers: int,
    auto_trust: bool,
    dry_run: bool,
    orca_cmd: str | None,
    env: dict[str, str] | None,
    runner,
) -> dict:
    results: list[dict | None] = [None] * len(items)

    def invoke(item: dict) -> dict:
        try:
            return launch_worker(
                worktree=item["worktree"], title=item["title"], config=item["config"], model=item["model"],
                task_id=item["task_id"], run_id=item["run_id"], spec_file=item["spec_file"],
                deps=item["deps"], retry_of=item["retry_of"], cwd=item["cwd"], shell=item["shell"],
                permission_mode=item["permission_mode"],
                respect_workspace_trust=item["respect_workspace_trust"],
                wait_timeout_ms=item["wait_timeout_ms"], auto_trust=auto_trust, dry_run=dry_run,
                orca_cmd=orca_cmd, env=env, runner=runner,
            )
        except Exception as exc:
            return _launch_receipt(False, item.get("task_id"), error=f"launch_worker raised: {exc}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=clamped_workers) as executor:
        futures = {executor.submit(invoke, item): index for index, item in enumerate(items)}
        for future in concurrent.futures.as_completed(futures):
            index = futures[future]
            try:
                results[index] = future.result()
            except Exception as exc:
                results[index] = _launch_receipt(
                    False, items[index].get("task_id"), error=f"launch_worker raised: {exc}"
                )
    return _wave_output("tabs", None, [result for result in results if result is not None], [])


def _wait_and_attach(
    orca_cmd: str,
    task_id: str,
    terminal_handle: str,
    retry_of: str | None,
    wait_timeout_ms: int,
    auto_trust: bool,
    env: dict[str, str] | None,
    runner,
) -> dict:
    commands: list[list[str]] = []
    wait_ok, trust_confirmed, wait_error = _wait_for_terminal(
        orca_cmd, terminal_handle, wait_timeout_ms, auto_trust, commands, env, runner
    )
    if not wait_ok:
        return _launch_receipt(
            False, task_id, terminal_handle, trust_confirmed=trust_confirmed,
            error=wait_error, commands=commands,
        )

    rc, payload, error = _execute_orca(
        orca_cmd, _worker_start_args(task_id, terminal_handle, retry_of), commands, env, runner
    )
    if _operation_failed(rc, payload):
        message = _failure_message("orchestration worker-start", rc, payload, error)
        return _launch_receipt(
            False, task_id, terminal_handle, trust_confirmed=trust_confirmed,
            error=message, commands=commands,
        )
    dispatch_id = _extract_dispatch_id(payload)
    if dispatch_id is None:
        return _launch_receipt(
            False, task_id, terminal_handle, trust_confirmed=trust_confirmed,
            error="orchestration worker-start did not return a dispatch id", commands=commands,
        )
    return _launch_receipt(
        True, task_id, terminal_handle, dispatch_id, _extract_stage(payload),
        trust_confirmed, commands=commands,
    )


def _grid_dry_run(
    items: list[dict],
    parent_worktree: str,
    tab_title: str,
    devin_commands: list[str],
    shell: str | None,
    resolved_orca: str,
) -> dict:
    commands: list[list[str]] = []
    task_refs = []
    for index, item in enumerate(items):
        if item["task_id"]:
            task_refs.append(item["task_id"])
        else:
            commands.append(_argv(resolved_orca, _task_create_args(
                item["title"], item["run_id"], item["spec_file"], item["deps"]
            )))
            task_refs.append(f"<task-id-{index}>")

    pane_refs = [f"<pane-{index}>" for index in range(len(items))]
    commands.append(_argv(
        resolved_orca, _terminal_create_args(parent_worktree, tab_title, devin_commands[0], shell)
    ))
    for item_index, (anchor_index, direction) in enumerate(plan_grid_splits(len(items)), start=1):
        commands.append(_argv(
            resolved_orca,
            _terminal_split_args(pane_refs[anchor_index], direction, devin_commands[item_index]),
        ))
    for item, pane_ref in zip(items, pane_refs):
        commands.append(_argv(resolved_orca, _set_pane_title_args(pane_ref, item["title"])))
    for item, pane_ref, task_ref in zip(items, pane_refs, task_refs):
        commands.append(_argv(resolved_orca, _terminal_wait_args(pane_ref, item["wait_timeout_ms"])))
        commands.append(_argv(resolved_orca, _worker_start_args(task_ref, pane_ref, item["retry_of"])))

    results = [_launch_receipt(True, item["task_id"]) for item in items]
    return _wave_output("grid", None, results, commands)


def _all_failed_receipts(task_ids: list[str | None], error: str) -> list[dict]:
    return [_launch_receipt(False, task_id, error=error) for task_id in task_ids]


def _launch_grid_wave(
    items: list[dict],
    parent_worktree: str,
    tab_title: str,
    clamped_workers: int,
    auto_trust: bool,
    dry_run: bool,
    orca_cmd: str | None,
    env: dict[str, str] | None,
    runner,
) -> dict:
    resolved_orca = resolve_orca_cmd(orca_cmd)
    shell = next((item["shell"] for item in items if item.get("shell")), None)
    if shell is None and os.name == "nt" and any(item["cwd"] is not None for item in items):
        shell = "git-bash"
    if dry_run:
        devin_commands = [
            build_devin_command(
                item["config"], item["model"], item["permission_mode"],
                item["respect_workspace_trust"], item["cwd"],
            )
            for item in items
        ]
        return _grid_dry_run(items, parent_worktree, tab_title, devin_commands, shell, resolved_orca)

    setup_commands: list[list[str]] = []
    task_ids: list[str | None] = []
    results: list[dict | None] = [None] * len(items)
    task_creation_failed = False
    for index, item in enumerate(items):
        if item["task_id"]:
            task_ids.append(item["task_id"])
            continue
        task_args = _task_create_args(item["title"], item["run_id"], item["spec_file"], item["deps"])
        rc, payload, error = _execute_orca(resolved_orca, task_args, setup_commands, env, runner)
        if _operation_failed(rc, payload):
            message = _failure_message("orchestration task-create", rc, payload, error)
            task_id = None
        else:
            task_id = _extract_task_id(payload)
            message = "orchestration task-create did not return a task id"
        if task_id is None:
            results[index] = _launch_receipt(False, None, error=message)
            task_creation_failed = True
        task_ids.append(task_id)

    if task_creation_failed:
        for index, result in enumerate(results):
            if result is None:
                results[index] = _launch_receipt(
                    False, task_ids[index], error="wave aborted because task creation failed"
                )
        return _wave_output("grid", None, [result for result in results if result is not None], setup_commands)

    terminal_worktree = parent_worktree
    pane_zero_command_cwd = items[0]["cwd"]
    first_cwd_item = next((item for item in items if item["cwd"] is not None), None)
    has_no_cwd_item = any(item["cwd"] is None for item in items)
    if first_cwd_item is not None:
        cwd_worktree = _resolve_cwd_worktree(
            resolved_orca, first_cwd_item["cwd"], setup_commands, env, runner
        )
        if cwd_worktree and not has_no_cwd_item:
            terminal_worktree = cwd_worktree
            pane_zero_command_cwd = None

    devin_commands = [
        build_devin_command(
            item["config"], item["model"], item["permission_mode"],
            item["respect_workspace_trust"],
            pane_zero_command_cwd if index == 0 else item["cwd"],
        )
        for index, item in enumerate(items)
    ]
    create_args = _terminal_create_args(terminal_worktree, tab_title, devin_commands[0], shell)
    rc, payload, error = _execute_orca(resolved_orca, create_args, setup_commands, env, runner)
    if _operation_failed(rc, payload):
        message = _failure_message("terminal create", rc, payload, error)
        return _wave_output("grid", None, _all_failed_receipts(task_ids, message), setup_commands)
    anchor_handle = _extract_terminal_handle(payload)
    if anchor_handle is None:
        message = "terminal create did not return a terminal handle"
        return _wave_output("grid", None, _all_failed_receipts(task_ids, message), setup_commands)

    handles: list[str | None] = [anchor_handle, *[None] * (len(items) - 1)]
    split_error = None
    for item_index, (anchor_index, direction) in enumerate(plan_grid_splits(len(items)), start=1):
        anchor = handles[anchor_index]
        if anchor is None:
            split_error = "grid split anchor pane was not created"
            break
        split_args = _terminal_split_args(anchor, direction, devin_commands[item_index])
        rc, payload, error = _execute_orca(resolved_orca, split_args, setup_commands, env, runner)
        if _operation_failed(rc, payload):
            split_error = _failure_message("terminal split", rc, payload, error)
            break
        split_handle = _extract_terminal_handle(payload)
        if split_handle is None:
            split_error = "terminal split did not return a terminal handle"
            break
        handles[item_index] = split_handle

    title_warnings = []
    for handle, item in zip(handles, items):
        if handle is None:
            continue
        title_args = _set_pane_title_args(handle, item["title"])
        rc, payload, error = _execute_orca(resolved_orca, title_args, setup_commands, env, runner)
        if _operation_failed(rc, payload):
            title_warnings.append(_failure_message("terminal set-pane-title", rc, payload, error))

    attach_indices = []
    for index, handle in enumerate(handles):
        if handle is None:
            results[index] = _launch_receipt(
                False, task_ids[index], error=split_error or "grid pane was not created"
            )
        else:
            attach_indices.append(index)

    def attach(index: int) -> dict:
        item = items[index]
        return _wait_and_attach(
            resolved_orca, str(task_ids[index]), str(handles[index]), item["retry_of"],
            item["wait_timeout_ms"], auto_trust, env, runner,
        )

    if attach_indices:
        with concurrent.futures.ThreadPoolExecutor(max_workers=clamped_workers) as executor:
            futures = {executor.submit(attach, index): index for index in attach_indices}
            for future in concurrent.futures.as_completed(futures):
                index = futures[future]
                try:
                    results[index] = future.result()
                except Exception as exc:
                    results[index] = _launch_receipt(
                        False, task_ids[index], handles[index], error=f"worker attach raised: {exc}"
                    )

    final_results = [result for result in results if result is not None]
    return _wave_output("grid", anchor_handle, final_results, setup_commands, warnings=title_warnings)


def launch_wave(
    manifest: list[dict],
    layout: str = "grid",
    parent_worktree: str | None = None,
    tab_title: str | None = None,
    max_workers: int = 4,
    auto_trust: bool = False,
    dry_run: bool = False,
    orca_cmd: str | None = None,
    env: dict[str, str] | None = None,
    runner=subprocess.run,
) -> dict:
    if not isinstance(manifest, list) or not manifest:
        raise ValueError("manifest must be a non-empty list")
    if layout not in ("grid", "tabs"):
        raise ValueError("layout must be grid or tabs")
    clamped_workers = max(1, min(int(max_workers), 4))
    if layout == "grid" and len(manifest) > 4:
        raise ValueError("grid layout supports at most 4 manifest items")

    items = [
        _normalize_wave_item(item, index, require_worktree=layout == "tabs")
        for index, item in enumerate(manifest)
    ]
    if layout == "tabs":
        return _launch_tabs_wave(items, clamped_workers, auto_trust, dry_run, orca_cmd, env, runner)
    selected_parent = parent_worktree or items[0].get("worktree")
    if not selected_parent:
        raise ValueError("grid layout requires parent_worktree or manifest[0].worktree")
    selected_parent = _normalize_cwd(selected_parent).as_posix()
    return _launch_grid_wave(
        items, selected_parent, tab_title or "Wave", clamped_workers,
        auto_trust, dry_run, orca_cmd, env, runner,
    )


def _release_receipt(
    ok: bool,
    dispatch_id: str | None,
    terminal_handle: str | None,
    close_tab: bool,
    release: dict | None,
    close: dict | None,
    error: str | None,
    commands: list[list[str]],
) -> dict:
    return {
        "ok": ok,
        "dispatch_id": dispatch_id,
        "terminal_handle": terminal_handle,
        "close_tab": close_tab,
        "release": release,
        "close": close,
        "error": error,
        "commands": list(commands),
    }


def release_worker(
    dispatch_id: str,
    terminal_handle: str | None = None,
    close_tab: bool = False,
    dry_run: bool = False,
    orca_cmd: str | None = None,
    env: dict[str, str] | None = None,
    runner=subprocess.run,
) -> dict:
    resolved_orca = resolve_orca_cmd(orca_cmd)
    commands: list[list[str]] = []
    release_args = _worker_release_args(dispatch_id)
    close_args = _terminal_close_args(terminal_handle, close_tab) if terminal_handle else None
    if dry_run:
        commands.append(_argv(resolved_orca, release_args))
        if close_args:
            commands.append(_argv(resolved_orca, close_args))
        return _release_receipt(True, dispatch_id, terminal_handle, close_tab, None, None, None, commands)

    rc, release_payload, error = _execute_orca(resolved_orca, release_args, commands, env, runner)
    if _operation_failed(rc, release_payload):
        message = _failure_message("orchestration worker-release", rc, release_payload, error)
        return _release_receipt(
            False, dispatch_id, terminal_handle, close_tab, release_payload, None, message, commands
        )

    close_payload = None
    if close_args:
        rc, close_payload, error = _execute_orca(resolved_orca, close_args, commands, env, runner)
        if _operation_failed(rc, close_payload):
            message = _failure_message("terminal close", rc, close_payload, error)
            return _release_receipt(
                False, dispatch_id, terminal_handle, close_tab,
                release_payload, close_payload, message, commands,
            )
    return _release_receipt(
        True, dispatch_id, terminal_handle, close_tab, release_payload, close_payload, None, commands
    )


def _release_value(item: dict, *names: str) -> str | None:
    for name in names:
        value = item.get(name)
        if isinstance(value, str) and value:
            return value
    return None


def _is_failed_launch_receipt(item: dict) -> bool:
    if "ok" in item and not item["ok"]:
        return True
    error = item.get("error")
    return isinstance(error, str) and bool(error)


def _validate_release_items(items: list[dict]) -> None:
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"release item {index} is not an object")
        if _is_failed_launch_receipt(item):
            continue
        if _release_value(item, "dispatch_id", "dispatchId") is None:
            raise ValueError(f"release item {index} must include a non-empty string dispatch_id")


def release_wave(
    items: list[dict],
    close_tab: bool = False,
    tab_anchor_handle: str | None = None,
    dry_run: bool = False,
    orca_cmd: str | None = None,
    env: dict[str, str] | None = None,
    runner=subprocess.run,
) -> dict:
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    _validate_release_items(items)
    resolved_orca = resolve_orca_cmd(orca_cmd)
    commands: list[list[str]] = []
    results: list[dict] = []
    errors: list[str] = []
    terminal_handles: list[str] = []

    for item in items:
        dispatch_id = _release_value(item, "dispatch_id", "dispatchId")
        terminal_handle = _release_value(item, "terminal_handle", "terminalHandle", "terminal")
        if terminal_handle:
            terminal_handles.append(terminal_handle)
        if _is_failed_launch_receipt(item):
            skipped = {
                "ok": False,
                "skipped": True,
                "reason": "no dispatch_id (failed launch)",
                "task_id": item.get("task_id", item.get("taskId")),
                "dispatch_id": dispatch_id,
                "terminal_handle": terminal_handle,
                "commands": [],
            }
            launch_error = item.get("error")
            if isinstance(launch_error, str) and launch_error:
                skipped["launch_error"] = launch_error
            results.append(skipped)
            continue
        receipt = release_worker(
            dispatch_id,
            terminal_handle=terminal_handle if not close_tab else None,
            close_tab=False,
            dry_run=dry_run,
            orca_cmd=resolved_orca,
            env=env,
            runner=runner,
        )
        if close_tab and terminal_handle:
            receipt["terminal_handle"] = terminal_handle
        results.append(receipt)
        commands.extend(receipt["commands"])
        if not receipt["ok"] and receipt.get("error"):
            errors.append(str(receipt["error"]))

    tab_closed = False
    release_results = [result for result in results if not result.get("skipped")]
    if close_tab and all(result.get("ok") for result in release_results):
        close_handle = tab_anchor_handle or next((handle for handle in terminal_handles if handle), None)
        if close_handle is None:
            errors.append("close_tab requested but no terminal handle is available")
        else:
            close_args = _terminal_close_args(close_handle, True)
            if dry_run:
                commands.append(_argv(resolved_orca, close_args))
                tab_closed = True
            else:
                rc, payload, error = _execute_orca(resolved_orca, close_args, commands, env, runner)
                if _operation_failed(rc, payload):
                    errors.append(_failure_message("terminal close", rc, payload, error))
                else:
                    tab_closed = True

    return {
        "ok": not errors,
        "results": results,
        "tab_closed": tab_closed,
        "commands": commands,
        "error": "; ".join(errors) if errors else None,
    }


def _print_json_utf8(payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        print(text)
        return
    buffer.write((text + "\n").encode("utf-8"))
    buffer.flush()


def _emit_result(result: dict, json_output: bool) -> None:
    if json_output:
        _print_json_utf8(result)
        return
    if result.get("ok"):
        print("ok")
        return
    error = result.get("error")
    if not error and "failed" in result:
        error = f"{len(result['failed'])} worker(s) failed"
    print(f"error: {error or 'operation failed'}", file=sys.stderr)


def _load_json_manifest(path: str) -> Any:
    manifest_path = Path(path)
    try:
        text = manifest_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read manifest {manifest_path}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"manifest {manifest_path} is not valid JSON: {exc}") from exc


def _launch_manifest_parts(data: Any) -> tuple[list[dict], str | None, str | None]:
    if isinstance(data, list):
        return data, None, None
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data["items"], data.get("parent_worktree"), data.get("tab_title")
    raise ValueError("launch-wave manifest must be a list or an object with an items list")


def _release_manifest_parts(data: Any) -> tuple[list[dict], str | None]:
    if isinstance(data, list):
        return data, None
    if isinstance(data, dict):
        for key in ("items", "tasks", "results"):
            if isinstance(data.get(key), list):
                return data[key], data.get("tab_anchor_handle")
    raise ValueError("release-wave manifest must be a list or an object with items, tasks, or results")


def _parse_deps(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return _deps_from_string(value)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Launch, monitor, and release Orca Devin workers.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    launch = subparsers.add_parser("launch", help="launch one worker")
    launch.add_argument("--worktree", required=True)
    launch.add_argument("--title", required=True)
    launch.add_argument("--config", required=True)
    launch.add_argument("--model", required=True)
    launch.add_argument("--task")
    launch.add_argument("--run")
    launch.add_argument("--spec-file")
    launch.add_argument("--deps")
    launch.add_argument("--retry-of")
    launch.add_argument("--cwd")
    launch.add_argument("--shell")
    launch.add_argument("--permission-mode", default="normal")
    launch.add_argument("--respect-workspace-trust", action="store_true", default=False)
    launch.add_argument("--wait-timeout-ms", type=int, default=60000)
    launch.add_argument("--auto-trust", action="store_true")
    launch.add_argument("--dry-run", action="store_true")
    launch.add_argument("--json", dest="json_output", action="store_true")

    launch_wave_parser = subparsers.add_parser("launch-wave", help="launch a wave of workers")
    launch_wave_parser.add_argument("--manifest", required=True)
    launch_wave_parser.add_argument("--layout", choices=("grid", "tabs"), default="grid")
    launch_wave_parser.add_argument("--parent-worktree")
    launch_wave_parser.add_argument("--tab-title")
    launch_wave_parser.add_argument("--max-workers", type=int, default=4)
    launch_wave_parser.add_argument("--auto-trust", action="store_true")
    launch_wave_parser.add_argument("--dry-run", action="store_true")
    launch_wave_parser.add_argument("--json", dest="json_output", action="store_true")

    release = subparsers.add_parser("release", help="release one worker")
    release.add_argument("--dispatch", required=True)
    release.add_argument("--terminal")
    release.add_argument("--close-tab", action="store_true")
    release.add_argument("--dry-run", action="store_true")
    release.add_argument("--json", dest="json_output", action="store_true")

    release_wave_parser = subparsers.add_parser("release-wave", help="release a wave of workers")
    release_wave_parser.add_argument("--manifest", required=True)
    release_wave_parser.add_argument("--close-tab", action="store_true")
    release_wave_parser.add_argument("--dry-run", action="store_true")
    release_wave_parser.add_argument("--json", dest="json_output", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    try:
        if args.command == "launch":
            result = launch_worker(
                worktree=args.worktree,
                title=args.title,
                config=Path(args.config),
                model=args.model,
                task_id=args.task,
                run_id=args.run,
                spec_file=Path(args.spec_file) if args.spec_file else None,
                deps=_parse_deps(args.deps),
                retry_of=args.retry_of,
                cwd=Path(args.cwd) if args.cwd else None,
                shell=args.shell,
                permission_mode=args.permission_mode,
                respect_workspace_trust=args.respect_workspace_trust,
                wait_timeout_ms=args.wait_timeout_ms,
                auto_trust=args.auto_trust,
                dry_run=args.dry_run,
                runner=subprocess.run,
            )
        elif args.command == "launch-wave":
            items, manifest_parent, manifest_tab_title = _launch_manifest_parts(
                _load_json_manifest(args.manifest)
            )
            result = launch_wave(
                items,
                layout=args.layout,
                parent_worktree=args.parent_worktree if args.parent_worktree is not None else manifest_parent,
                tab_title=args.tab_title if args.tab_title is not None else manifest_tab_title,
                max_workers=args.max_workers,
                auto_trust=args.auto_trust,
                dry_run=args.dry_run,
                runner=subprocess.run,
            )
        elif args.command == "release":
            result = release_worker(
                args.dispatch,
                terminal_handle=args.terminal,
                close_tab=args.close_tab,
                dry_run=args.dry_run,
                runner=subprocess.run,
            )
        else:
            items, tab_anchor_handle = _release_manifest_parts(_load_json_manifest(args.manifest))
            result = release_wave(
                items,
                close_tab=args.close_tab,
                tab_anchor_handle=tab_anchor_handle,
                dry_run=args.dry_run,
                runner=subprocess.run,
            )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    _emit_result(result, args.json_output)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
