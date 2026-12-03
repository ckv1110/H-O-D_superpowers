"""Tests for the Orca orchestration wrapper."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "worker" / "hod_orchestrate.py"
SPEC = importlib.util.spec_from_file_location("hod_orchestrate", HELPER)
assert SPEC is not None and SPEC.loader is not None
hod_orchestrate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hod_orchestrate)


def _completed(
    payload: dict | None = None,
    returncode: int = 0,
    stderr: str = "",
    stdout: str | None = None,
) -> subprocess.CompletedProcess[str]:
    if stdout is None:
        stdout = json.dumps(payload if payload is not None else {"result": {}})
    return subprocess.CompletedProcess(["orca"], returncode, stdout=stdout, stderr=stderr)


class FakeRunner:
    def __init__(self, handler) -> None:
        self.handler = handler
        self.calls: list[list[str]] = []
        self.kwargs: list[dict] = []

    def __call__(self, argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        call = list(argv)
        self.calls.append(call)
        self.kwargs.append(kwargs)
        return self.handler(call, len(self.calls) - 1, kwargs)


def _is_command(argv: list[str], *parts: str) -> bool:
    return argv[1 : 1 + len(parts)] == list(parts)


def _value_after(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


class TestHodOrchestrate(unittest.TestCase):
    def test_plan_grid_splits_topologies_for_1_to_4_panes(self) -> None:
        self.assertEqual(hod_orchestrate.plan_grid_splits(1), [])
        self.assertEqual(hod_orchestrate.plan_grid_splits(2), [(0, "horizontal")])
        self.assertEqual(
            hod_orchestrate.plan_grid_splits(3),
            [(0, "horizontal"), (1, "vertical")],
        )
        self.assertEqual(
            hod_orchestrate.plan_grid_splits(4),
            [(0, "horizontal"), (0, "vertical"), (1, "vertical")],
        )
        for count in (0, 5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                hod_orchestrate.plan_grid_splits(count)

    def test_build_devin_command_includes_trust_flag_and_optional_cwd(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "child one"
        command = hod_orchestrate.build_devin_command(
            Path("configs/worker config.implementer.json"),
            "swe-2-1-xhigh",
            cwd=child_cwd,
        )

        self.assertTrue(command.startswith(f"cd '{child_cwd.as_posix()}' && "))
        self.assertIn("--config 'configs/worker config.implementer.json'", command)
        self.assertIn("--model swe-2-1-xhigh", command)
        self.assertIn("--permission-mode normal", command)
        self.assertTrue(command.endswith("--respect-workspace-trust false"))

        trusted = hod_orchestrate.build_devin_command(
            Path("configs/worker.json"),
            "swe-2-1-high",
            permission_mode="plan",
            respect_workspace_trust=True,
        )
        self.assertIn("--permission-mode plan", trusted)
        self.assertNotIn("--respect-workspace-trust false", trusted)

    def test_build_devin_command_quotes_shell_metacharacters(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "child;$(id) $HOME"
        command = hod_orchestrate.build_devin_command(
            Path("configs/worker;$(id)$HOME config.json"),
            "swe-2-1-high",
            cwd=child_cwd,
        )

        self.assertEqual(
            command,
            f"cd '{child_cwd.as_posix()}' && "
            "devin --config 'configs/worker;$(id)$HOME config.json' "
            "--model swe-2-1-high --permission-mode normal --respect-workspace-trust false",
        )

    def test_build_devin_command_supports_reviewer_normal_permission_mode(self) -> None:
        command = hod_orchestrate.build_devin_command(
            Path("worker/config.reviewer.json"),
            "swe-2-1-high",
            permission_mode="normal",
        )

        self.assertIn("--permission-mode normal", command)
        self.assertNotIn("--permission-mode dangerous", command)

    def test_helper_default_permission_mode_is_normal(self) -> None:
        command = hod_orchestrate.build_devin_command(
            Path("worker/config.implementer.json"),
            "swe-2-1-high",
        )
        self.assertIn("--permission-mode normal", command)
        self.assertNotIn("--permission-mode dangerous", command)

        result = hod_orchestrate.launch_worker(
            worktree="wave-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            task_id="task-123",
            dry_run=True,
            orca_cmd="orca-test",
        )
        terminal_create = result["commands"][0]
        devin_command = _value_after(terminal_create, "--command")
        self.assertIn("--permission-mode normal", devin_command)
        self.assertNotIn("--permission-mode dangerous", devin_command)

        item = hod_orchestrate._normalize_wave_item(
            {
                "title": "Implement API",
                "config": "worker/config.implementer.json",
                "model": "swe-2-1-high",
                "task_id": "task-123",
            },
            0,
            require_worktree=False,
        )
        self.assertEqual(item["permission_mode"], "normal")

        args = hod_orchestrate._build_parser().parse_args(
            [
                "launch",
                "--worktree",
                "wave-worktree",
                "--title",
                "Implement API",
                "--config",
                "worker/config.implementer.json",
                "--model",
                "swe-2-1-high",
                "--task",
                "task-123",
            ]
        )
        self.assertEqual(args.permission_mode, "normal")

    def test_implementer_launch_accepts_explicit_dangerous_permission_mode(self) -> None:
        result = hod_orchestrate.launch_worker(
            worktree="wave-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            task_id="task-123",
            permission_mode="dangerous",
            dry_run=True,
            orca_cmd="orca-test",
        )
        terminal_create = result["commands"][0]
        devin_command = _value_after(terminal_create, "--command")
        self.assertIn("--permission-mode dangerous", devin_command)
        self.assertNotIn("--permission-mode normal", devin_command)

        item = hod_orchestrate._normalize_wave_item(
            {
                "title": "Implement API",
                "config": "worker/config.implementer.json",
                "model": "swe-2-1-high",
                "task_id": "task-123",
                "permission_mode": "dangerous",
            },
            0,
            require_worktree=False,
        )
        self.assertEqual(item["permission_mode"], "dangerous")

        args = hod_orchestrate._build_parser().parse_args(
            [
                "launch",
                "--worktree",
                "wave-worktree",
                "--title",
                "Implement API",
                "--config",
                "worker/config.implementer.json",
                "--model",
                "swe-2-1-high",
                "--task",
                "task-123",
                "--permission-mode",
                "dangerous",
            ]
        )
        self.assertEqual(args.permission_mode, "dangerous")

    def test_cli_deps_accepts_json_array_or_comma_values(self) -> None:
        self.assertEqual(hod_orchestrate._parse_deps("task-a, task-b"), ["task-a", "task-b"])
        self.assertEqual(hod_orchestrate._parse_deps('["task-a", "task-b"]'), ["task-a", "task-b"])
        with self.assertRaises(ValueError):
            hod_orchestrate._parse_deps("[not-json")

    def test_launch_dry_run_emits_planned_commands_without_exec(self) -> None:
        def fail_if_run(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            raise AssertionError("dry-run must not execute subprocesses")

        runner = FakeRunner(fail_if_run)
        result = hod_orchestrate.launch_worker(
            worktree="wave-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            run_id="run-123",
            spec_file=Path("specs/task.md"),
            deps=["task-a", "task-b"],
            dry_run=True,
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"])
        self.assertIsNone(result["task_id"])
        self.assertIsNone(result["terminal_handle"])
        self.assertIsNone(result["dispatch_id"])
        self.assertEqual(runner.calls, [])
        self.assertEqual(len(result["commands"]), 4)
        self.assertEqual(result["commands"][0][0], "orca-test")
        self.assertIn("task-create", result["commands"][0])
        deps_value = result["commands"][0][result["commands"][0].index("--deps") + 1]
        self.assertEqual(json.loads(deps_value), ["task-a", "task-b"])
        self.assertIn("terminal", result["commands"][1])
        self.assertIn("create", result["commands"][1])
        self.assertIn("wait", result["commands"][2])
        self.assertIn("worker-start", result["commands"][3])

    def test_launch_happy_path_preserves_orca_env_and_parses_ids(self) -> None:
        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "orchestration", "task-create"):
                return _completed({"result": {"task": {"id": "task-123"}}})
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "term-123"}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatch": {"id": "dispatch-123", "stage": "attached"}}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        with mock.patch.dict(
            os.environ,
            {"ORCA_TERMINAL_HANDLE": "parent-terminal", "ORCA_CLI_COMMAND": "orca-custom"},
        ):
            result = hod_orchestrate.launch_worker(
                worktree="wave-worktree",
                title="Implement API",
                config=Path("worker/config.implementer.json"),
                model="swe-2-1-high",
                run_id="run-123",
                spec_file=Path("specs/task.md"),
                runner=runner,
            )

        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["task_id"], "task-123")
        self.assertEqual(result["terminal_handle"], "term-123")
        self.assertEqual(result["dispatch_id"], "dispatch-123")
        self.assertEqual(result["stage"], "attached")
        self.assertFalse(result["trust_confirmed"])
        for kwargs in runner.kwargs:
            self.assertEqual(kwargs["env"]["ORCA_TERMINAL_HANDLE"], "parent-terminal")
            self.assertEqual(kwargs["env"]["ORCA_CLI_COMMAND"], "orca-custom")
        worker_start = next(call for call in runner.calls if "worker-start" in call)
        self.assertNotIn("--worktree", worker_start)

    def test_launch_with_cwd_uses_resolved_child_worktree_and_omits_cd(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "child one"
        child_selector = "identity:wt2:local:child-instance"

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "worktree", "show"):
                self.assertEqual(_value_after(argv, "--worktree"), child_cwd.as_posix())
                return _completed(
                    {
                        "result": {
                            "worktree": {
                                "id": f"repo-123::{child_cwd.as_posix()}",
                                "identity": {"key": "wt2:local:child-instance"},
                                "address": {"worktree": child_selector},
                            }
                        }
                    }
                )
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "term-child"}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-child", "stage": "attached"}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.launch_worker(
            worktree="parent-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            task_id="task-child-cwd",
            cwd=child_cwd,
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result["error"])
        create_call = next(call for call in runner.calls if _is_command(call, "terminal", "create"))
        self.assertEqual(_value_after(create_call, "--worktree"), child_selector)
        devin_command = _value_after(create_call, "--command")
        self.assertTrue(devin_command.startswith("devin "))
        self.assertNotIn(f"cd '{child_cwd.as_posix()}' &&", devin_command)

    def test_launch_with_unresolved_cwd_falls_back_to_parent_and_keeps_cd(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "folder one"

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "worktree", "show"):
                self.assertEqual(_value_after(argv, "--worktree"), child_cwd.as_posix())
                return _completed(returncode=1, stderr="no git worktree at path", stdout="{}")
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "term-fallback"}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-fallback", "stage": "attached"}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.launch_worker(
            worktree="parent-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            task_id="task-unresolved-cwd",
            cwd=child_cwd,
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result["error"])
        create_call = next(call for call in runner.calls if _is_command(call, "terminal", "create"))
        self.assertEqual(_value_after(create_call, "--worktree"), "parent-worktree")
        devin_command = _value_after(create_call, "--command")
        self.assertTrue(devin_command.startswith(f"cd '{child_cwd.as_posix()}' && devin "))

    def test_launch_recovers_from_agent_trust_workspace_when_auto_trust_enabled(self) -> None:
        wait_calls = 0

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            nonlocal wait_calls
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"handle": "term-trust"}})
            if _is_command(argv, "terminal", "wait"):
                wait_calls += 1
                if wait_calls == 1:
                    return _completed({"result": {"blockedReason": "agent-trust-workspace"}})
                return _completed({"result": {}})
            if _is_command(argv, "terminal", "send"):
                return _completed({"result": {"sent": True}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-trust", "stage": "attached"}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.launch_worker(
            worktree="wave-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            task_id="task-trust",
            auto_trust=True,
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result["error"])
        self.assertTrue(result["trust_confirmed"])
        self.assertEqual(wait_calls, 2)
        send_calls = [call for call in runner.calls if "send" in call]
        self.assertEqual(len(send_calls), 1)
        self.assertIn("--enter", send_calls[0])
        self.assertEqual(result["dispatch_id"], "dispatch-trust")

    def test_launch_fails_cleanly_on_wait_timeout_returning_terminal_handle(self) -> None:
        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminal": {"id": "term-timeout"}}})
            if _is_command(argv, "terminal", "wait"):
                return _completed(returncode=1, stderr="terminal wait timed out", stdout="not json")
            raise AssertionError(f"unexpected command after wait failure: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.launch_worker(
            worktree="wave-worktree",
            title="Implement API",
            config=Path("worker/config.implementer.json"),
            model="swe-2-1-high",
            task_id="task-timeout",
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["task_id"], "task-timeout")
        self.assertEqual(result["terminal_handle"], "term-timeout")
        self.assertIsNone(result["dispatch_id"])
        self.assertIn("timed out", result["error"])
        self.assertEqual(len(runner.calls), 2)
        self.assertNotIn("worker-start", [part for call in runner.calls for part in call])

    def test_launch_wave_grid_splits_sets_pane_titles_and_attaches_four_workers(self) -> None:
        split_count = 0

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            nonlocal split_count
            if _is_command(argv, "worktree", "show"):
                return _completed(returncode=1, stderr="not an Orca git worktree", stdout="{}")
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "pane-0"}})
            if _is_command(argv, "terminal", "split"):
                split_count += 1
                return _completed({"result": {"split": {"handle": f"pane-{split_count}"}}})
            if _is_command(argv, "terminal", "set-pane-title"):
                return _completed({"result": {"titleSet": True}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                terminal = _value_after(argv, "--terminal")
                return _completed({"result": {"dispatch": {"id": f"dispatch-{terminal}", "stage": "attached"}}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        manifest = [
            {
                "title": f"Worker {index}",
                "config": "worker/config.implementer.json",
                "model": "swe-2-1-high",
                "task_id": f"task-{index}",
                "cwd": f"child-{index}",
            }
            for index in range(4)
        ]

        result = hod_orchestrate.launch_wave(
            manifest,
            layout="grid",
            parent_worktree="parent-worktree",
            tab_title="Wave Tab",
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["layout"], "grid")
        self.assertEqual(result["tab_anchor_handle"], "pane-0")
        self.assertEqual(len(result["results"]), 4)
        self.assertEqual(len(result["succeeded"]), 4)
        self.assertEqual(result["failed"], [])

        split_calls = [call for call in runner.calls if _is_command(call, "terminal", "split")]
        self.assertEqual(len(split_calls), 3)
        self.assertEqual(
            [(_value_after(call, "--terminal"), _value_after(call, "--direction")) for call in split_calls],
            [("pane-0", "horizontal"), ("pane-0", "vertical"), ("pane-1", "vertical")],
        )

        title_calls = [call for call in runner.calls if _is_command(call, "terminal", "set-pane-title")]
        self.assertEqual(len(title_calls), 4)
        self.assertEqual(
            {(_value_after(call, "--terminal"), _value_after(call, "--title")) for call in title_calls},
            {(f"pane-{index}", f"Worker {index}") for index in range(4)},
        )

        start_calls = [call for call in runner.calls if _is_command(call, "orchestration", "worker-start")]
        self.assertEqual(len(start_calls), 4)
        self.assertEqual(
            {_value_after(call, "--terminal") for call in start_calls},
            {"pane-0", "pane-1", "pane-2", "pane-3"},
        )
        for call in start_calls:
            self.assertNotIn("--worktree", call)
        self.assertEqual(
            {receipt["dispatch_id"] for receipt in result["results"]},
            {"dispatch-pane-0", "dispatch-pane-1", "dispatch-pane-2", "dispatch-pane-3"},
        )

    def test_launch_wave_grid_pane_zero_uses_resolved_cwd_worktree(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "grid child"
        child_selector = "identity:wt2:local:grid-child"

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "worktree", "show"):
                self.assertEqual(_value_after(argv, "--worktree"), child_cwd.as_posix())
                return _completed(
                    {
                        "result": {
                            "worktree": {
                                "id": f"repo-123::{child_cwd.as_posix()}",
                                "address": {"worktree": child_selector},
                            }
                        }
                    }
                )
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "pane-0"}})
            if _is_command(argv, "terminal", "set-pane-title"):
                return _completed({"result": {"titleSet": True}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-grid", "stage": "attached"}})
            raise AssertionError(f"unexpected command: {argv}")

        result = hod_orchestrate.launch_wave(
            [
                {
                    "title": "Worker 0",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-grid-cwd",
                    "cwd": child_cwd.as_posix(),
                }
            ],
            layout="grid",
            parent_worktree="parent-worktree",
            tab_title="Wave Tab",
            orca_cmd="orca-test",
            runner=FakeRunner(handler),
        )

        self.assertTrue(result["ok"], result)
        create_call = next(
            call for call in result["commands"] if _is_command(call, "terminal", "create")
        )
        self.assertEqual(_value_after(create_call, "--worktree"), child_selector)
        devin_command = _value_after(create_call, "--command")
        self.assertTrue(devin_command.startswith("devin "))
        self.assertNotIn(f"cd '{child_cwd.as_posix()}' &&", devin_command)

    def test_launch_wave_grid_mixed_cwd_keeps_no_cwd_item_in_parent(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "mixed child"
        child_selector = "identity:wt2:local:mixed-child"

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "worktree", "show"):
                self.assertEqual(_value_after(argv, "--worktree"), child_cwd.as_posix())
                return _completed(
                    {
                        "result": {
                            "worktree": {
                                "id": f"repo-123::{child_cwd.as_posix()}",
                                "address": {"worktree": child_selector},
                            }
                        }
                    }
                )
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "pane-0"}})
            if _is_command(argv, "terminal", "split"):
                return _completed({"result": {"split": {"handle": "pane-1"}}})
            if _is_command(argv, "terminal", "set-pane-title"):
                return _completed({"result": {"titleSet": True}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-grid", "stage": "attached"}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.launch_wave(
            [
                {
                    "title": "Child worker",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-child",
                    "cwd": child_cwd.as_posix(),
                },
                {
                    "title": "Parent worker",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-parent",
                },
            ],
            layout="grid",
            parent_worktree="parent-worktree",
            tab_title="Wave Tab",
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result)
        create_call = next(call for call in runner.calls if _is_command(call, "terminal", "create"))
        self.assertEqual(_value_after(create_call, "--worktree"), "parent-worktree")
        anchor_command = _value_after(create_call, "--command")
        self.assertTrue(anchor_command.startswith(f"cd '{child_cwd.as_posix()}' && devin "))
        split_call = next(call for call in runner.calls if _is_command(call, "terminal", "split"))
        split_command = _value_after(split_call, "--command")
        self.assertTrue(split_command.startswith("devin "))

    def test_launch_wave_grid_probes_first_cwd_item_when_pane_zero_has_no_cwd(self) -> None:
        child_cwd = Path.cwd() / "worktrees" / "late child"
        child_selector = "identity:wt2:local:late-child"
        probe_count = 0

        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            nonlocal probe_count
            if _is_command(argv, "worktree", "show"):
                probe_count += 1
                self.assertEqual(_value_after(argv, "--worktree"), child_cwd.as_posix())
                return _completed(
                    {
                        "result": {
                            "worktree": {
                                "id": f"repo-123::{child_cwd.as_posix()}",
                                "address": {"worktree": child_selector},
                            }
                        }
                    }
                )
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "pane-0"}})
            if _is_command(argv, "terminal", "split"):
                return _completed({"result": {"split": {"handle": "pane-1"}}})
            if _is_command(argv, "terminal", "set-pane-title"):
                return _completed({"result": {"titleSet": True}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-grid", "stage": "attached"}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.launch_wave(
            [
                {
                    "title": "Parent worker",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-parent",
                },
                {
                    "title": "Child worker",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-child",
                    "cwd": child_cwd.as_posix(),
                },
            ],
            layout="grid",
            parent_worktree="parent-worktree",
            tab_title="Wave Tab",
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result)
        self.assertEqual(probe_count, 1)
        create_call = next(call for call in runner.calls if _is_command(call, "terminal", "create"))
        self.assertEqual(_value_after(create_call, "--worktree"), "parent-worktree")
        split_call = next(call for call in runner.calls if _is_command(call, "terminal", "split"))
        split_command = _value_after(split_call, "--command")
        self.assertTrue(split_command.startswith(f"cd '{child_cwd.as_posix()}' && devin "))

    def test_launch_with_cwd_normalizes_before_probe_and_cd(self) -> None:
        probed_cwds = []

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            child_cwd = base / "child one"
            other = base / "other"
            child_cwd.mkdir()
            other.mkdir()
            messy_cwd = other / ".." / "child one"

            def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
                if _is_command(argv, "worktree", "show"):
                    probed_cwds.append(_value_after(argv, "--worktree"))
                    return _completed(returncode=1, stderr="no git worktree at path", stdout="{}")
                if _is_command(argv, "terminal", "create"):
                    return _completed({"result": {"terminalHandle": "term-normalized"}})
                if _is_command(argv, "terminal", "wait"):
                    return _completed({"result": {}})
                if _is_command(argv, "orchestration", "worker-start"):
                    return _completed({"result": {"dispatchId": "dispatch-normalized", "stage": "attached"}})
                raise AssertionError(f"unexpected command: {argv}")

            runner = FakeRunner(handler)
            result = hod_orchestrate.launch_worker(
                worktree="parent-worktree",
                title="Implement API",
                config=Path("worker/config.implementer.json"),
                model="swe-2-1-high",
                task_id="task-normalized-cwd",
                cwd=messy_cwd,
                orca_cmd="orca-test",
                runner=runner,
            )

            self.assertTrue(result["ok"], result["error"])
            self.assertEqual(probed_cwds, [child_cwd.as_posix()])
            create_call = next(call for call in runner.calls if _is_command(call, "terminal", "create"))
            devin_command = _value_after(create_call, "--command")
            self.assertTrue(devin_command.startswith(f"cd '{child_cwd.as_posix()}' && devin "))

    def test_launch_wave_tabs_partial_failure_returns_all_receipts_and_exits_1(self) -> None:
        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "terminal", "create"):
                title = _value_after(argv, "--title")
                if title == "bad worker":
                    return _completed(returncode=1, stderr="terminal create failed", stdout="{}")
                return _completed({"result": {"terminalHandle": "term-good"}})
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatch": {"id": "dispatch-good", "stage": "attached"}}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        with tempfile.TemporaryDirectory() as tmp:
            manifest_path = Path(tmp) / "wave.json"
            manifest_path.write_text(
                json.dumps(
                    [
                        {
                            "worktree": "wt-good",
                            "title": "good worker",
                            "config": "worker/config.implementer.json",
                            "model": "swe-2-1-high",
                            "task_id": "task-good",
                        },
                        {
                            "worktree": "wt-bad",
                            "title": "bad worker",
                            "config": "worker/config.implementer.json",
                            "model": "swe-2-1-high",
                            "task_id": "task-bad",
                        },
                    ]
                ),
                encoding="utf-8",
            )

            stdout = io.StringIO()
            with (
                mock.patch.object(hod_orchestrate.subprocess, "run", runner),
                contextlib.redirect_stdout(stdout),
            ):
                exit_code = hod_orchestrate.main(
                    ["launch-wave", "--manifest", str(manifest_path), "--layout", "tabs", "--json"]
                )

        self.assertEqual(exit_code, 1)
        output = json.loads(stdout.getvalue())
        self.assertFalse(output["ok"])
        self.assertEqual(len(output["results"]), 2)
        self.assertEqual(len(output["succeeded"]), 1)
        self.assertEqual(len(output["failed"]), 1)
        good = next(receipt for receipt in output["results"] if receipt["task_id"] == "task-good")
        bad = next(receipt for receipt in output["results"] if receipt["task_id"] == "task-bad")
        self.assertTrue(good["ok"])
        self.assertEqual(good["terminal_handle"], "term-good")
        self.assertEqual(good["dispatch_id"], "dispatch-good")
        self.assertFalse(bad["ok"])
        self.assertIn("terminal create failed", bad["error"])

    def test_cli_launch_wave_rejects_malformed_deps_with_exit_2(self) -> None:
        def fail_if_run(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            raise AssertionError("malformed deps must be rejected before executing Orca")

        for deps_value in (123, ["task-a", 123]):
            with self.subTest(deps_value=deps_value), tempfile.TemporaryDirectory() as tmp:
                manifest_path = Path(tmp) / "wave.json"
                manifest_path.write_text(
                    json.dumps(
                        [
                            {
                                "worktree": "wt-0",
                                "title": "worker",
                                "config": "worker/config.implementer.json",
                                "model": "swe-2-1-high",
                                "task_id": "task-0",
                                "deps": deps_value,
                            }
                        ]
                    ),
                    encoding="utf-8",
                )
                stderr = io.StringIO()
                with (
                    mock.patch.object(hod_orchestrate.subprocess, "run", FakeRunner(fail_if_run)),
                    contextlib.redirect_stderr(stderr),
                ):
                    exit_code = hod_orchestrate.main(["launch-wave", "--manifest", str(manifest_path)])

                self.assertEqual(exit_code, 2)
                self.assertIn("deps", stderr.getvalue())

    def test_cli_release_wave_rejects_malformed_manifest_entries_with_exit_2(self) -> None:
        def fail_if_run(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            raise AssertionError("malformed release entries must be rejected before executing Orca")

        malformed_items = (
            "not-an-object",
            {},
            {"dispatch_id": 123},
            {"dispatchId": ""},
            {"dispatch": "dispatch-without-sanctioned-key"},
        )
        for item in malformed_items:
            with self.subTest(item=item), tempfile.TemporaryDirectory() as tmp:
                manifest_path = Path(tmp) / "release.json"
                manifest_path.write_text(json.dumps([item]), encoding="utf-8")
                stderr = io.StringIO()
                with (
                    mock.patch.object(hod_orchestrate.subprocess, "run", FakeRunner(fail_if_run)),
                    contextlib.redirect_stderr(stderr),
                ):
                    exit_code = hod_orchestrate.main(["release-wave", "--manifest", str(manifest_path)])

                self.assertEqual(exit_code, 2)
                self.assertIn("release item", stderr.getvalue())

    def test_run_orca_json_reports_invalid_json_and_oserror(self) -> None:
        def invalid_json_runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            self.assertEqual(kwargs["env"], {"ORCA_TERMINAL_HANDLE": "parent"})
            return _completed(returncode=1, stderr="stderr detail", stdout="not json")

        rc, payload, error = hod_orchestrate.run_orca_json(
            "orca-test",
            ["terminal", "wait"],
            env={"ORCA_TERMINAL_HANDLE": "parent"},
            runner=invalid_json_runner,
        )

        self.assertEqual(rc, 1)
        self.assertIsNone(payload)
        self.assertIn("not json", error)
        self.assertIn("stderr detail", error)

        def missing_executable(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            raise OSError("executable missing")

        rc, payload, error = hod_orchestrate.run_orca_json(
            "orca-test", ["status"], env={}, runner=missing_executable
        )
        self.assertEqual((rc, payload), (127, None))
        self.assertIn("executable missing", error)

    def test_launch_wave_grid_dry_run_emits_full_plan_without_exec(self) -> None:
        def fail_if_run(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            raise AssertionError("dry-run must not execute subprocesses")

        runner = FakeRunner(fail_if_run)
        result = hod_orchestrate.launch_wave(
            [
                {
                    "title": "Worker 0",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-0",
                },
                {
                    "title": "Worker 1",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-1",
                },
            ],
            layout="grid",
            parent_worktree="parent-worktree",
            dry_run=True,
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(runner.calls, [])
        self.assertIsNone(result["tab_anchor_handle"])
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(len(result["commands"]), 8)
        self.assertEqual(len([call for call in result["commands"] if "create" in call]), 1)
        self.assertEqual(len([call for call in result["commands"] if "split" in call]), 1)
        self.assertEqual(len([call for call in result["commands"] if "set-pane-title" in call]), 2)
        self.assertEqual(len([call for call in result["commands"] if "wait" in call]), 2)
        self.assertEqual(len([call for call in result["commands"] if "worker-start" in call]), 2)

    def test_grid_pane_title_failure_is_nonfatal_warning(self) -> None:
        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "terminal", "create"):
                return _completed({"result": {"terminalHandle": "pane-0"}})
            if _is_command(argv, "terminal", "set-pane-title"):
                return _completed(returncode=1, stderr="headless", stdout="{}")
            if _is_command(argv, "terminal", "wait"):
                return _completed({"result": {}})
            if _is_command(argv, "orchestration", "worker-start"):
                return _completed({"result": {"dispatchId": "dispatch-0"}})
            raise AssertionError(f"unexpected command: {argv}")

        result = hod_orchestrate.launch_wave(
            [
                {
                    "title": "Worker 0",
                    "config": "worker/config.implementer.json",
                    "model": "swe-2-1-high",
                    "task_id": "task-0",
                }
            ],
            layout="grid",
            parent_worktree="parent-worktree",
            orca_cmd="orca-test",
            runner=FakeRunner(handler),
        )

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["results"][0]["dispatch_id"], "dispatch-0")
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("headless", result["warnings"][0])

    def test_release_and_release_wave_close_tab(self) -> None:
        def release_handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "orchestration", "worker-release"):
                return _completed({"result": {"released": True}})
            if _is_command(argv, "terminal", "close"):
                return _completed({"result": {"closed": True}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(release_handler)
        single = hod_orchestrate.release_worker(
            "dispatch-one",
            terminal_handle="term-one",
            close_tab=True,
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(single["ok"], single["error"])
        self.assertEqual(single["dispatch_id"], "dispatch-one")
        close_calls = [call for call in runner.calls if _is_command(call, "terminal", "close")]
        self.assertEqual(len(close_calls), 1)
        self.assertIn("--tab", close_calls[0])

        wave_runner = FakeRunner(release_handler)
        wave = hod_orchestrate.release_wave(
            [
                {"dispatch_id": "dispatch-one", "terminal_handle": "pane-0"},
                {"dispatch_id": "dispatch-two", "terminal_handle": "pane-1"},
            ],
            close_tab=True,
            tab_anchor_handle="pane-0",
            orca_cmd="orca-test",
            runner=wave_runner,
        )

        self.assertTrue(wave["ok"], wave["error"])
        self.assertTrue(wave["tab_closed"])
        release_calls = [call for call in wave_runner.calls if _is_command(call, "orchestration", "worker-release")]
        close_calls = [call for call in wave_runner.calls if _is_command(call, "terminal", "close")]
        self.assertEqual(len(release_calls), 2)
        self.assertEqual(len(close_calls), 1)
        self.assertEqual(_value_after(close_calls[0], "--terminal"), "pane-0")
        self.assertIn("--tab", close_calls[0])

        individual_runner = FakeRunner(release_handler)
        individual = hod_orchestrate.release_wave(
            [
                {"dispatch_id": "dispatch-one", "terminal_handle": "pane-0"},
                {"dispatch_id": "dispatch-two", "terminal_handle": "pane-1"},
            ],
            close_tab=False,
            orca_cmd="orca-test",
            runner=individual_runner,
        )

        self.assertTrue(individual["ok"], individual["error"])
        individual_close_calls = [
            call for call in individual_runner.calls if _is_command(call, "terminal", "close")
        ]
        self.assertEqual(len(individual_close_calls), 2)
        self.assertEqual(
            {_value_after(call, "--terminal") for call in individual_close_calls},
            {"pane-0", "pane-1"},
        )
        for call in individual_close_calls:
            self.assertNotIn("--tab", call)

    def test_release_wave_skips_failed_launch_receipt_and_releases_valid_dispatch(self) -> None:
        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "orchestration", "worker-release"):
                return _completed({"result": {"released": True}})
            if _is_command(argv, "terminal", "close"):
                return _completed({"result": {"closed": True}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.release_wave(
            [
                {
                    "ok": True,
                    "task_id": "task-good",
                    "dispatch_id": "dispatch-good",
                    "terminal_handle": "pane-0",
                },
                {
                    "ok": False,
                    "task_id": "task-bad",
                    "error": "terminal create failed",
                    "terminal_handle": "pane-1",
                },
            ],
            close_tab=True,
            tab_anchor_handle="pane-0",
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertTrue(result["ok"], result["error"])
        self.assertTrue(result["tab_closed"])
        release_calls = [call for call in runner.calls if _is_command(call, "orchestration", "worker-release")]
        self.assertEqual(len(release_calls), 1)
        self.assertIn("dispatch-good", release_calls[0])
        skipped = result["results"][1]
        self.assertFalse(skipped["ok"])
        self.assertTrue(skipped["skipped"])
        self.assertEqual(skipped["reason"], "no dispatch_id (failed launch)")

    def test_release_wave_does_not_close_shared_tab_after_release_failure(self) -> None:
        def handler(argv: list[str], index: int, kwargs: dict) -> subprocess.CompletedProcess[str]:
            if _is_command(argv, "orchestration", "worker-release") and "dispatch-bad" in argv:
                return _completed(returncode=1, stderr="release failed", stdout="{}")
            if _is_command(argv, "orchestration", "worker-release"):
                return _completed({"result": {"released": True}})
            if _is_command(argv, "terminal", "close"):
                return _completed({"result": {"closed": True}})
            raise AssertionError(f"unexpected command: {argv}")

        runner = FakeRunner(handler)
        result = hod_orchestrate.release_wave(
            [
                {"dispatch_id": "dispatch-good", "terminal_handle": "pane-0"},
                {"dispatch_id": "dispatch-bad", "terminal_handle": "pane-1"},
            ],
            close_tab=True,
            tab_anchor_handle="pane-0",
            orca_cmd="orca-test",
            runner=runner,
        )

        self.assertFalse(result["ok"])
        self.assertFalse(result["tab_closed"])
        close_calls = [call for call in runner.calls if _is_command(call, "terminal", "close")]
        self.assertEqual(close_calls, [])


if __name__ == "__main__":
    unittest.main()
