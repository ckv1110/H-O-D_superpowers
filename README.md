# H-O-D Superpowers

H-O-D Superpowers combines **Hermes Agent**, **Orca Desktop**, **Devin CLI**, and **Superpowers** into one pipeline.

Hermes plans work, controls orchestration, and checks final evidence. Devin CLI TUI workers write and review code in Orca terminals. This design replaces `superpowers:subagent-driven-development` and lowers Hermes token use.

---

## How It Works

```text
HERMES AGENT (Lead Orchestrator in Orca Desktop)
  - Plans work and keeps the task ledger
  - Writes short task bodies
  - Builds worker specs with write_worker_spec.py --validate
  - Builds review inputs with review_package.py
  - Launches workers and waves with hod_orchestrate.py
  - Wakes on Orca worker mail
          |
          | terminal create / split -> wait tui-idle -> worker-start
          +------------------------------------+
          v                                    v
DEVIN TUI IMPLEMENTER                 DEVIN TUI REVIEWER
  - config.implementer.json           - config.reviewer.json
  - --model swe-2-1-<tier>            - read-only deny rules
  - Role-scoped contract              - Role-scoped review contract
  - Runs tests                        - Returns evidence in worker_done
```

### Key Design Choices

- **Two currencies:** Hermes context is paid currency. Devin TUI worker turns are free currency.
- **Exact model tiers:** `worker-start --agent devin` cannot pin a model. The pipeline starts Devin with `--model swe-2-1-<tier>` before attachment.
- **Nine role-scoped contracts:** Each worker receives only the rules for its role. This limits context use and read amplification.
- **Three deterministic helpers:** Helper scripts validate specs, build review packages, and control Orca launches.
- **Progressive disclosure:** The core skill stays small. Hermes loads four focused references only when needed.
- **No worker subagents:** Both worker configs set top-level `"subagents_enabled": false`. Hermes controls all multi-agent orchestration through Orca.
- **Read-only review:** `config.reviewer.json` denies file edits, web search, and mutating git or shell commands.
- **Isolated worker configs:** Worker configs disable cloud config inheritance. The installer copies only selected local values.
- **Safe base files:** The installer never changes base Devin `config.json`, Hermes `.env`, `config.yaml`, or `SOUL.md`.

## SWE-2.1 Tier and Contract Routing

Use this table to select the contract and model. Review cost scales with risk.

| Work | Contract | Model | Use |
|---|---|---|---|
| Mechanical implementation | `orca-swe-medium.md` | `swe-2-1-medium` | Same-shape edits, renames, and transcription |
| Routine implementation | `orca-swe-high.md` | `swe-2-1-high` | Default features, tests, and bugfixes |
| Complex implementation | `orca-swe-xhigh.md` | `swe-2-1-xhigh` | Multi-file refactors, invariants, and subtle bugs |
| Escalation | `orca-swe-max.md` | `swe-2-1-max` | Stalled work and round 4-5 escalation |
| Fix rounds 1-3 | `orca-swe-fix.md` | `swe-2-1-high` | Findings-scoped fixes and regression tests |
| Subtle concurrent fixes | `orca-swe-fix.md` | `swe-2-1-xhigh` | High-risk defects with interaction effects |
| Initial review | `orca-swe-review.md` | `swe-2-1-high` | Mechanical or small low-risk diffs |
| Initial review | `orca-swe-review.md` | `swe-2-1-xhigh` | Standard, complex, or high-risk diffs |
| Re-review | `orca-swe-reverify.md` | `swe-2-1-high` | Scoped `FIX_BASE..HEAD` verdicts |
| Final review | `orca-swe-final-review.md` | `swe-2-1-max` | Whole-branch `MERGE_BASE..HEAD` review |
| Plan audit | `orca-swe-plan-audit.md` | `swe-2-1-xhigh` | Read-only plan and dependency audit |

Route failures by cause. Add missing context and retry the same tier for `NEEDS_CONTEXT`. Raise the tier for reasoning limits. Split oversized work. Correct the plan before redispatch when the plan is wrong.

## Worker Helpers

The installer writes three helper scripts into `<devin-config-dir>/worker/`.

| Helper | Purpose | Common command |
|---|---|---|
| `write_worker_spec.py` | Joins a contract and task body into one spec. `--validate` rejects empty objectives, unresolved placeholders, and missing required paths. | `write_worker_spec.py --contract <contract> --body <body> --out <spec> --validate` |
| `review_package.py` | Builds deterministic review packages for git ranges or explicit files. It prints only the output path. | `review_package.py --mode git --repo <repo> --base <BASE> --head HEAD --out <package>` |
| `hod_orchestrate.py` | Creates terminals, waits for TUI idle, starts workers, launches waves, and releases workers. | `hod_orchestrate.py launch-wave --layout grid --manifest <manifest> --json` |

Use these helpers instead of hand-written shell plumbing. Keep specs, packages, reports, and manifests as files on disk.

## Grid-Tab Monitoring Workflow

Use grid waves only for 2-4 independent tasks with disjoint write ownership.

1. Create one Orca child worktree for each task.
2. Write a JSON launch manifest. Include each title, config, model, task, child path, and implementer `"permission_mode": "dangerous"` override.
3. Launch the wave. Save the complete launch JSON receipt as the release manifest:

```bash
$PYTHON <devin-config-dir>/worker/hod_orchestrate.py launch-wave \
  --layout grid \
  --parent-worktree <parent> \
  --tab-title "Wave K: <name>" \
  --manifest <plan-workspace>/wave<K>-launch-manifest.json \
  --json > <plan-workspace>/wave<K>-release-manifest.json
```

The release manifest must contain the complete launch JSON receipt. The `results` list contains one `dispatch_id` for each worker. The top-level `tab_anchor_handle` identifies the shared tab. Do not pass the input launch manifest to `release-wave`; it does not contain dispatch IDs.

`--layout grid` creates one labeled monitoring tab beside the current tab. The pane layout is deterministic:

| Workers | Layout |
|---|---|
| 1 | One pane |
| 2 | `1×2` side-by-side |
| 3 | `1+2`: one left pane and two stacked right panes |
| 4 | `2×2` grid |

Each pane receives a label with the task and tier. Example: `T4: api tests [SWE-2.1 High]`.

After launch, end the turn. Do not poll the panes. Orca wakes Hermes when worker mail arrives.

When all workers finish, release the wave once:

```bash
$PYTHON <devin-config-dir>/worker/hod_orchestrate.py release-wave \
  --close-tab \
  --manifest <plan-workspace>/wave<K>-release-manifest.json \
  --json
```

`release-wave --close-tab` reads `results` from the saved receipt. It releases every `dispatch_id` and closes the shared tab once through `tab_anchor_handle`. Remove child worktrees only after integration or deliberate parking.

`--deps` controls task order only. It does not prove review quality. Integrate accepted upstream work before starting dependent work.

---

## Quick Start

1. Clone this repository.
2. Open it in **Orca Desktop** with **Hermes Agent** or another local coding agent.
3. Paste this prompt:

> Follow the **Installation Runbook** in `README.md` inside `<path-to>/H-O-D_superpowers`. Install all dependencies and set up H-O-D Superpowers on this machine. Run `scripts/doctor.py` until all checks pass. Do not change my `SOUL.md` or base Devin `config.json` without asking. Report the exact command output.

### Recommended SOUL.md Snippet

The `snippets/hermes-soul-snippet.md` snippet is **Recommended**. It gives Hermes the token-discipline and reporting rules. Append it only after user approval.

From the repository root in a POSIX shell or Git Bash, run:

```bash
HERMES_HOME="${HERMES_HOME:-${LOCALAPPDATA:+$LOCALAPPDATA/hermes}}"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
awk '/^```markdown$/{flag=1;next} flag && /^```$/{exit} flag' snippets/hermes-soul-snippet.md >> "$HERMES_HOME/SOUL.md"
```

These commands append only the fenced markdown content. The first two lines preserve a set `HERMES_HOME`. They use the Windows installer default when `LOCALAPPDATA` exists. They use `$HOME/.hermes` otherwise. If the installer printed a custom `HERMES_HOME`, set `HERMES_HOME` to that path before the append. The installer never edits `SOUL.md` automatically.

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

The dry run must list 19 installed files. These files are:

- 3 helper scripts: `write_worker_spec.py`, `review_package.py`, and `hod_orchestrate.py`
- 9 contracts: `orca-swe-{medium,high,xhigh,max,fix,review,reverify,final-review,plan-audit}.md`
- 2 worker configs: `config.implementer.json` and `config.reviewer.json`
- 1 Hermes skill: `orca-devin-superpowers/SKILL.md`
- 4 skill references: `references/{preflight,fix-loop,final-review,parallel-waves}.md`

The installer copies your `devin.org_id`, `theme_mode`, and `shell` values into worker configs. It adds Orca status hooks when they exist. It does not copy secrets into this repository.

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

Both commands must exit `0`. Doctor must print `Overall: PASS`. Tests must print `OK`.

If a check fails, run its printed `Fix:` command. Then run `scripts/doctor.py` again.

### Step 5: Restart Hermes

Open a **new Hermes chat** in Orca Desktop. Hermes then loads the new plugin, skill, and references.

### Optional Smoke Test

In a new Hermes chat inside Orca Desktop, run this prompt:

> Use `orca-devin-superpowers` for a minimal smoke test in `out/hod-smoke`:
> 1. Dispatch a `SWE-2.1 Medium` implementer to create `clamp01.py` and `test_clamp01.py` (`unittest`), run the tests, and write `task-1-report.md`.
> 2. Dispatch a fresh `SWE-2.1 XHigh` read-only reviewer (`config.reviewer.json` + `orca-swe-review.md`) to review those files without editing them.
> 3. Release all workers and close all worker terminals afterward.

Expected result:

- Hermes builds worker specs with `write_worker_spec.py --validate`.
- Both workers send `worker_done` mail.
- The reviewer returns `APPROVED` without changing files.
- Hermes closes both worker terminals.

### Optional Interactive Devin Model Tip

For interactive Devin use, `agent.pinned_models` can cycle through pinned SWE-2.1 tiers:

```json
{
  "agent": {
    "pinned_models": [
      "swe-2-1-medium",
      "swe-2-1-high",
      "swe-2-1-xhigh",
      "swe-2-1-max"
    ]
  }
}
```

Do not add this setting to worker configs. Worker launches already pin one exact model with `--model`.

---

## Repository Layout

```text
H-O-D_superpowers/
├── .github/workflows/ci.yml               # Cross-platform unittest CI
├── README.md                              # Overview and installation runbook
├── LICENSE                                # MIT license
├── skill/
│   └── orca-devin-superpowers/
│       ├── SKILL.md.tmpl                  # Lean Hermes orchestrator template
│       └── references/
│           ├── preflight.md.tmpl          # Plan audit workflow
│           ├── fix-loop.md.tmpl           # Bounded fix and reverify loop
│           ├── final-review.md.tmpl       # Whole-branch final review
│           └── parallel-waves.md.tmpl     # Grid-tab parallel waves
├── worker/
│   ├── write_worker_spec.py               # Contract + task body spec builder
│   ├── review_package.py                  # Deterministic review package builder
│   ├── hod_orchestrate.py                 # Orca launch and release wrapper
│   ├── config.implementer.template.json   # Implementer profile template
│   ├── config.reviewer.template.json      # Read-only reviewer profile template
│   └── contracts/
│       ├── orca-swe-medium.md
│       ├── orca-swe-high.md
│       ├── orca-swe-xhigh.md
│       ├── orca-swe-max.md
│       ├── orca-swe-fix.md
│       ├── orca-swe-review.md
│       ├── orca-swe-reverify.md
│       ├── orca-swe-final-review.md
│       └── orca-swe-plan-audit.md
├── snippets/
│   └── hermes-soul-snippet.md             # Recommended SOUL.md snippet
├── scripts/
│   ├── install.py                         # Cross-platform idempotent installer
│   └── doctor.py                          # Installation checker
└── tests/                                 # Stdlib unittest suite
```

---

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| Windows `python3` exits with code `49` | Bare `python3` runs the Microsoft Store stub. | Pass `--python-cmd "py -3.13"` or your venv `python.exe` to `scripts/install.py`. |
| `selector_ambiguous` on terminal create | Multiple Orca workspaces share one folder. | Use `name:<worktree>` or `identity:<key>` for git repos. For non-git folders, use the correct `folder:<uuid>` selector. |
| `blockedReason: "agent-trust-workspace"` | Devin asks to trust the workspace on first run. | Inspect the screen. Confirm only the intended workspace. Add `--auto-trust` to the failed launch command, for example `hod_orchestrate.py launch --auto-trust ...`, to confirm once. |
| Worker terminals stay open | `worker-release` does not close the PTY. | Use `hod_orchestrate.py release` or run both `worker-release` and `terminal close`. |
| A grid tab remains open | The wave used one shared tab. | Use `hod_orchestrate.py release-wave --close-tab`. |
| Devin TUI stalls on follow-up mail | Idle Devin TUI prompts do not wake on async mail. | Use `orca orchestration ask --wait --timeout-ms 600000` in workers. Start a fresh terminal for fix rounds. |
| Doctor reports `subagents_enabled` | A worker config drifted or is old. | Re-run `scripts/install.py`. The correct value is top-level `"subagents_enabled": false`. |
| Doctor reports reviewer deny rules | The reviewer config is incomplete. | Re-run `scripts/install.py`. Do not remove `edit`, `web_search`, or mutating `Exec(...)` denies. |
| Doctor reports missing helpers | One of the 3 helper scripts is absent. | Re-run `scripts/install.py`. Then run doctor again. |
| Doctor reports missing contracts | One of the 9 contracts is absent. | Re-run `scripts/install.py`. Then run doctor again. |
| Doctor reports unresolved templates | A rendered skill file still contains `{{...}}`. | Re-run `scripts/install.py` with explicit `--hermes-home`, `--devin-config-dir`, and `--python-cmd`. |
| Helper smoke checks fail | Python cannot run a helper, or a helper input is invalid. | Run the printed command. Fix the Python command or reinstall the helper files. |
