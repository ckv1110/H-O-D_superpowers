# H-O-D Superpowers

H-O-D Superpowers combines **Hermes Agent**, **Orca Desktop**, **Devin CLI**, and **Superpowers** into one pipeline.

Hermes plans work, tracks tasks, and checks final results. Devin CLI TUI workers write and review code in Orca terminals. This setup replaces `superpowers:subagent-driven-development` and lowers Hermes token use.

---

## How It Works

```text
HERMES AGENT (Lead Orchestrator in Orca Desktop)
  - Plans work and runs final branch checks
  - Writes short task bodies and joins contracts with write_worker_spec.py
  - Tracks tasks with `orca orchestration` and wakes on worker mail
          |
          | `orca terminal create` -> `wait tui-idle` -> `worker-start --terminal`
          +------------------------------------+
          v                                    v
DEVIN TUI IMPLEMENTER(S)             DEVIN TUI REVIEWER (Fresh Worker)
  - config.implementer.json            - config.reviewer.json (deny: ["edit"])
  - --model swe-2-1-<tier>             - --model swe-2-1-xhigh
  - Embedded tier contract             - Embedded orca-swe-review.md
  - Runs TDD and tests                 - Checks code and spec (read-only)
  - Uses `ask --wait` if blocked       - Sends verdict in `worker_done` mail
  - Writes report and `worker_done`
```

### Key Design Choices

- **Exact `SWE-2.1` model tiers:** `orca orchestration worker-start --agent devin` does not accept `--model`. This pipeline starts `devin` in an Orca terminal with `--model swe-2-1-<tier>`, then attaches that terminal.
- **Low Hermes token use:** Hermes writes only a short task body file. `write_worker_spec.py` joins the contract and task body into one `--spec-file`.
- **Read-only code review:** `config.reviewer.json` sets `"permissions": {"deny": ["edit"]}`. Reviewers can read files and run tests, but they cannot change files.
- **Reliable mail and cleanup:** Idle Devin TUI prompts do not wake on async mail. Workers use `orca orchestration ask --wait`. Fix rounds start fresh terminals, and cleanup runs both `worker-release` and `terminal close`.
- **Isolated worker configs:** Worker configs set `read_config_from.cloud: false` and `agents_standard: true`. The installer copies your `devin.org_id` and adds Orca status hooks. Your base Devin config stays unchanged.

### Model Tiers

| Task Type | Contract | Model | Config |
|---|---|---|---|
| Mechanical | `orca-swe-medium.md` | `swe-2-1-medium` | `config.implementer.json` |
| Routine (default) | `orca-swe-high.md` | `swe-2-1-high` | `config.implementer.json` |
| Complex | `orca-swe-xhigh.md` | `swe-2-1-xhigh` | `config.implementer.json` |
| Escalation | `orca-swe-max.md` | `swe-2-1-max` | `config.implementer.json` |
| Independent review | `orca-swe-review.md` | `swe-2-1-xhigh` | `config.reviewer.json` (`edit` denied) |

---

## Install With an AI Agent

1. Clone this repository.
2. Open it in **Orca Desktop** with **Hermes Agent** (or another local coding agent).
3. Paste this prompt:

> Follow the **Installation Runbook** in `README.md` inside `<path-to>/H-O-D_superpowers`. Install all dependencies and set up H-O-D Superpowers on this machine. Run `scripts/doctor.py` until all checks pass. Do not change my `SOUL.md` or base Devin `config.json` without asking. Report the exact command output.

---

## Installation Runbook

> **Rules for installing agents:** Do Steps 1 to 5 in order from the repository root. Stop and ask the user if Devin sign-in or a desktop app is missing. Do not change the user's base Devin `config.json`, `.env`, or `SOUL.md` without permission.

### Requirements

Install and sign in to these tools first:

- **Orca Desktop** running locally (`orca` on `PATH`, or `ORCA_CLI_COMMAND` set)
- **Hermes Agent** (`v0.23.1+`, `hermes` on `PATH`)
- **Devin CLI** (`devin` on `PATH`, signed in with `devin.org_id` in your base `config.json`)
- **Python 3.10+** (on Windows, use `py -3` or your active `python.exe`, not bare `python3`)

### Step 1: Check CLI Tools

Run these commands to check Orca, Devin, and Hermes:

```bash
ORCA="${ORCA_CLI_COMMAND:-orca}"
"$ORCA" status --json
devin --version
hermes --version || which hermes
```

Set `PYTHON` to a working Python 3.10+ command and check its version:

```bash
# Windows (Git Bash / MSYS):
PYTHON="py -3"
# macOS / Linux:
# PYTHON="python3"

$PYTHON --version
```

### Step 2: Install Dependencies

1. Install and enable the `obra/superpowers` plugin for Hermes:
   ```bash
   hermes plugins install https://github.com/obra/superpowers.git --enable
   ```
   If it is already installed, run `hermes plugins enable superpowers`.

2. Install the Orca `orca-cli` and `orchestration` skills:
   ```bash
   "$ORCA" skills install --skill orca-cli --skill orchestration
   ```

3. Enable Orca status hooks for Hermes and Devin:
   ```bash
   "$ORCA" agent hooks on
   "$ORCA" agent hooks status --json
   ```
   Do not pass `--environment` to `orca agent hooks`.

### Step 3: Run the Installer

Preview the install with `--dry-run`, then run it live:

```bash
$PYTHON scripts/install.py --dry-run
$PYTHON scripts/install.py
```

`scripts/install.py` writes only these files:

- `<devin-config-dir>/worker/write_worker_spec.py`
- `<devin-config-dir>/worker/contracts/orca-swe-{medium,high,xhigh,max,review}.md`
- `<devin-config-dir>/worker/config.implementer.json` (copies `devin.org_id`, `theme_mode`, and `shell`; adds Orca hooks; disables cloud config)
- `<devin-config-dir>/worker/config.reviewer.json` (same as above, plus `"permissions": {"deny": ["edit"]}`)
- `<hermes-home>/skills/autonomous-ai-agents/orca-devin-superpowers/SKILL.md` (sets your local worker path and Python command)

If your machine uses custom paths, pass explicit flags:

```bash
$PYTHON scripts/install.py \
  --hermes-home "<path/to/hermes>" \
  --devin-config-dir "<path/to/devin>" \
  --python-cmd "py -3.13"
```

### Step 4: Check the Installation

Run the doctor script and unit tests:

```bash
$PYTHON scripts/doctor.py
$PYTHON -m unittest discover -s tests -v
```

Both commands must exit `0` (`Overall: PASS` and all tests `OK`). If a check fails, run its printed `Fix:` command, then run `scripts/doctor.py` again.

### Step 5: Optional Setup and Restart

1. **Optional:** Ask the user before adding `snippets/hermes-soul-snippet.md` to `$HERMES_HOME/SOUL.md`. That line tells Hermes to prefer `orca-devin-superpowers` over `delegate_task` for coding and review tasks.
2. Open a **new Hermes chat** in Orca Desktop so Hermes loads the new plugin and skill.

### Step 6: Optional Smoke Test

In a new Hermes chat inside Orca Desktop, run this prompt:

> Use `orca-devin-superpowers` for a minimal smoke test in `out/hod-smoke`:
> 1. Dispatch a `SWE-2.1 Medium` implementer to create `clamp01.py` and `test_clamp01.py` (`unittest`), run the tests, and write `task-1-report.md`.
> 2. Dispatch a fresh `SWE-2.1 XHigh` read-only reviewer (`config.reviewer.json` + `orca-swe-review.md`) to review those files without editing them.
> 3. Release all workers and close all worker terminals afterward.

Expected result:

- Hermes builds worker specs with `write_worker_spec.py`.
- Both workers send `worker_done` mail.
- The reviewer returns `APPROVED` without changing files.
- Hermes closes both worker terminals (`ptyKilled: true`).

---

## Repository Layout

```text
H-O-D_superpowers/
├── .github/workflows/ci.yml               # Cross-platform unittest CI (Ubuntu/Windows/macOS)
├── README.md                              # Overview and installation runbook
├── LICENSE                                # MIT license
├── skill/
│   └── orca-devin-superpowers/
│       └── SKILL.md.tmpl                  # Portable Hermes orchestrator skill template
├── worker/
│   ├── write_worker_spec.py               # Joins contract + task body -> --spec-file
│   ├── config.implementer.template.json   # Implementer profile template
│   ├── config.reviewer.template.json      # Read-only reviewer profile template (edit denied)
│   └── contracts/
│       ├── orca-swe-medium.md
│       ├── orca-swe-high.md
│       ├── orca-swe-xhigh.md
│       ├── orca-swe-max.md
│       └── orca-swe-review.md
├── snippets/
│   └── hermes-soul-snippet.md             # Optional SOUL.md line
├── scripts/
│   ├── install.py                         # Cross-platform idempotent installer
│   └── doctor.py                          # Installation checker
└── tests/
    └── test_install_and_spec.py           # Stdlib unittest suite
```

---

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| Windows `python3` exits with code `49` | Bare `python3` runs the Microsoft Store stub. | Pass `--python-cmd "py -3.13"` (or your venv `python.exe`) to `scripts/install.py`. |
| `selector_ambiguous` on terminal create | Multiple Orca workspaces share one folder. | Use `name:<worktree>` or `identity:<key>` for git repos. For non-git folders, find `folder:<uuid>` with `"$ORCA" status --json` and `"$ORCA" agent show <orcaSessionId> --environment local --json`. |
| `blockedReason: "agent-trust-workspace"` | Devin asks to trust the workspace on first run. | Read the screen with `orca terminal read --screen`, press Enter with `orca terminal send --enter`, and wait for `tui-idle`. |
| Worker terminals stay open after completion | `worker-release` does not close the PTY. | Run both `orca orchestration worker-release --dispatch <id>` and `orca terminal close --terminal <handle>`. |
| Devin TUI stalls on follow-up mail | Idle Devin TUI prompts do not wake on async mail. | Use `orca orchestration ask --wait --timeout-ms 600000` in workers, and start a fresh terminal for fix rounds. |
