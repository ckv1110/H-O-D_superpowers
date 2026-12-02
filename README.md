# H-O-D Superpowers (`Hermes` + `Orca` + `Devin` + `Superpowers`)

A customised, token-efficient multi-agent engineering pipeline that pairs **Hermes Agent** (planner, orchestrator, and final spec gate) with **Devin CLI TUI workers** orchestrated through **Orca Desktop** as a drop-in replacement for `superpowers:subagent-driven-development`.

---

## How It Works

```text
┌─────────────────────────────────────────────────────────────────────────┐
│  HERMES AGENT (Lead Orchestrator inside Orca Desktop)                   │
│  • Superpowers: brainstorming -> writing-plans -> final branch finish   │
│  • Writes concise task briefs + progress ledger to disk                 │
│  • Builds worker specs via write_worker_spec.py (zero contract bloat)   │
│  • Registers Run + Task DAG via `orca orchestration`                    │
│  • Ends turn -> Orca wakes Hermes on worker_done / ask mail             │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ `orca terminal create` -> `wait tui-idle`
                                │ -> `orca orchestration worker-start --terminal`
                ┌───────────────┴───────────────┐
                ▼                               ▼
┌───────────────────────────────┐ ┌───────────────────────────────────────┐
│  DEVIN TUI IMPLEMENTER(S)     │ │  DEVIN TUI REVIEWER (Fresh Worker)    │
│  • config.implementer.json    │ │  • config.reviewer.json               │
│  • --model swe-2-1-<tier>     │ │    (permissions.deny: ["edit"])       │
│    (medium|high|xhigh|max)    │ │  • --model swe-2-1-xhigh              │
│  • Embedded tier contract     │ │  • Embedded orca-swe-review.md        │
│  • Inline TDD + verification  │ │  • Adversarial read-only code/spec    │
│  • Sync `ask --wait` if stuck │ │    review with path:line evidence     │
│  • Concise report + <15-line  │ │  • Returns structured verdict in      │
│    `worker_done` envelope     │ │    `worker_done` mail (zero edits)    │
└───────────────────────────────┘ └───────────────────────────────────────┘
```

### Why This Architecture?
1. **Real `SWE-2.1` reasoning-tier control:** `orca orchestration worker-start --agent devin` cannot pass `--model`, and Devin ACP Chat ignores inline skill `model:` frontmatter. Launching Devin inside an Orca terminal (`orca terminal create --command "devin --config ... --model swe-2-1-<tier> --permission-mode dangerous"`) and attaching it via `worker-start --terminal <handle>` enforces exact `medium` / `high` / `xhigh` / `max` tiers.
2. **Contract embedding without Hermes token bloat or broken slash commands:** Instead of invoking `/orca-swe-*` slash commands or pasting 2.5 KB contracts into Hermes's own chat turns, Hermes writes a short task body file and runs `write_worker_spec.py --contract <tier>.md --body <body> --out <spec.md>` to prepend the verbatim worker contract before passing `--spec-file`.
3. **Config-enforced read-only reviews:** `config.reviewer.json` denies the `edit` permission (`"permissions": {"deny": ["edit"]}`), so reviewers physically cannot modify the repo while still running read-only verification commands and `orca orchestration send`.
4. **Reliable Devin TUI mail & cleanup:** Because Orca's PTY observer does not auto-wake idle `devin` TUI prompts on async mail, worker contracts mandate synchronous `orca orchestration ask --wait --timeout-ms 600000`, fix rounds spawn **fresh** Devin TUI terminals, and finished workers are cleaned up with **both** `worker-release` and `terminal close`.
5. **Isolated worker configs with Orca status hooks:** Both worker configs isolate Devin from stray IDE/cloud configs (`read_config_from.cloud: false`, `agents_standard: true`) while preserving your own `devin.org_id` and wiring Orca's `devin-hook` for live status tracking.

### SWE-2.1 Tier Routing

| Difficulty | Embedded Contract | Model | Config |
|---|---|---|---|
| Mechanical | `orca-swe-medium.md` | `swe-2-1-medium` | `config.implementer.json` |
| Routine (default) | `orca-swe-high.md` | `swe-2-1-high` | `config.implementer.json` |
| Complex | `orca-swe-xhigh.md` | `swe-2-1-xhigh` | `config.implementer.json` |
| Escalation | `orca-swe-max.md` | `swe-2-1-max` | `config.implementer.json` |
| Independent Review | `orca-swe-review.md` | `swe-2-1-xhigh` | `config.reviewer.json` (`edit` denied) |

---

## Repository Contents

```text
H-O-D_superpowers/
├── README.md                              # Architecture + agent-executable install runbook
├── LICENSE                                # MIT
├── skill/
│   └── orca-devin-superpowers/
│       └── SKILL.md.tmpl                  # Portable Hermes orchestrator skill template
├── worker/
│   ├── write_worker_spec.py               # Concatenates contract + task body -> --spec-file
│   ├── config.implementer.template.json   # Isolated implementer worker profile
│   ├── config.reviewer.template.json      # Isolated read-only reviewer profile (edit denied)
│   └── contracts/
│       ├── orca-swe-medium.md
│       ├── orca-swe-high.md
│       ├── orca-swe-xhigh.md
│       ├── orca-swe-max.md
│       └── orca-swe-review.md
├── snippets/
│   └── hermes-soul-snippet.md             # Optional SOUL.md token-discipline line
├── scripts/
│   ├── install.py                         # Cross-platform idempotent installer
│   └── doctor.py                          # Prerequisite & installation verifier
└── tests/
    └── test_install_and_spec.py           # Stdlib unittest suite for installer & spec helper
```

---

## Install With an AI Agent (Copy-Paste Prompt)

Clone this repository, open it (or any workspace) in **Orca Desktop** with **Hermes Agent** (or another local coding agent), and paste:

> Follow the **Agent-Executable Installation Runbook** in `README.md` inside `<path-to>/H-O-D_superpowers` to install all dependencies and configure H-O-D Superpowers on this machine. Run `scripts/doctor.py` until every check passes, do not overwrite my `SOUL.md` or base Devin `config.json` without asking, and report exact verification output.

---

## Agent-Executable Installation Runbook

> **Instructions for the installing agent:** Execute Steps 1–5 in order from the `H-O-D_superpowers` repository root. Stop and ask the human only if an external login (`devin` sign-in) or missing desktop app (Orca Desktop / Hermes / Devin CLI) is required. Never edit the user's base Devin `config.json`, `.env`, or `SOUL.md` without explicit consent.

### Prerequisites (Human Must Have Installed & Signed In)
- **Orca Desktop** running locally (`orca` CLI available or `ORCA_CLI_COMMAND` set)
- **Hermes Agent** (`v0.23.1+`, `hermes` on PATH, configured inside Orca)
- **Devin CLI** (`devin` on PATH, already signed in so your base Devin `config.json` has `devin.org_id` and access to `swe-2-1-*` models)
- **Python 3.9+** (on Windows, avoid bare `python3` if it hits the Microsoft Store stub — use `py -3.13` / `py -3` or your active `python.exe`)

### Step 1 — Preflight: Resolve `ORCA` and `PYTHON`

```bash
ORCA="${ORCA_CLI_COMMAND:-orca}"
"$ORCA" status --json
devin --version
hermes --version || which hermes
```

Pick a working Python command (`PYTHON="py -3.13"` or `"py -3"` on Windows; `PYTHON="python3"` on macOS/Linux) and verify it prints Python 3.9+:

```bash
# Windows (Git Bash / MSYS):
PYTHON="py -3"
# macOS / Linux:
# PYTHON="python3"

$PYTHON --version
```

### Step 2 — Install Upstream Dependencies (Superpowers Plugin, Orca Skills, Orca Hooks)

1. **Install & enable `obra/superpowers` plugin for Hermes:**
   ```bash
   hermes plugins install https://github.com/obra/superpowers.git --enable
   ```
   *(If already installed but disabled, run `hermes plugins enable superpowers`.)*

2. **Install Orca's bundled `orca-cli` and `orchestration` skills:**
   ```bash
   "$ORCA" skills install --skill orca-cli --skill orchestration
   ```

3. **Enable Orca-managed agent status hooks** (installs `orca-status` for Hermes and `~/.orca/agent-hooks/devin-hook.{cmd,sh}`):
   ```bash
   "$ORCA" agent hooks on
   "$ORCA" agent hooks status --json
   ```
   *(Note: do not pass `--environment` to `orca agent hooks`.)*

### Step 3 — Run the H-O-D Superpowers Installer

Preview first with `--dry-run`, then run live:

```bash
$PYTHON scripts/install.py --dry-run
$PYTHON scripts/install.py
```

What `scripts/install.py` writes (and nothing else):
- `<devin-config-dir>/worker/write_worker_spec.py`
- `<devin-config-dir>/worker/contracts/orca-swe-{medium,high,xhigh,max,review}.md`
- `<devin-config-dir>/worker/config.implementer.json` *(inherits your `devin.org_id`, `theme_mode`, `shell` from base Devin `config.json`, wires Orca's `devin-hook`, isolates `read_config_from`)*
- `<devin-config-dir>/worker/config.reviewer.json` *(same + `"permissions": {"deny": ["edit"]}`)*
- `<hermes-home>/skills/autonomous-ai-agents/orca-devin-superpowers/SKILL.md` *(rendered with your machine's exact `<devin-config-dir>/worker` path and Python command)*

Optional explicit flags if your host uses non-default locations:
```bash
$PYTHON scripts/install.py \
  --hermes-home "<path/to/hermes>" \
  --devin-config-dir "<path/to/devin>" \
  --python-cmd "py -3.13"
```

### Step 4 — Verify Everything With `doctor.py` and Repo Tests

```bash
$PYTHON scripts/doctor.py
$PYTHON -m unittest discover -s tests -v
```

Both commands must exit `0` (`Overall: PASS` and all unit tests `OK`). If any check fails, apply the printed `Fix:` command and re-run `$PYTHON scripts/doctor.py`.

### Step 5 — Optional `SOUL.md` Default + Restart Hermes Chat

- *(Optional — ask the user first)* Append the token-discipline line from `snippets/hermes-soul-snippet.md` to `$HERMES_HOME/SOUL.md` so Hermes automatically prefers `orca-devin-superpowers` over `delegate_task` for coding/review work.
- Open a **fresh Hermes chat** in Orca Desktop so Hermes loads the newly installed `superpowers` plugin and `orca-devin-superpowers` skill.

### Step 6 — Optional 2-Minute Live Smoke Test

In a fresh Hermes chat inside Orca Desktop, run:

> Use `orca-devin-superpowers` for a minimal smoke test in a temporary directory `out/hod-smoke`:
> 1. Dispatch a `SWE-2.1 Medium` implementer to create `clamp01.py` and `test_clamp01.py` (`unittest`), verify tests pass, and write `task-1-report.md`.
> 2. Dispatch a fresh `SWE-2.1 XHigh` read-only reviewer (`config.reviewer.json` + `orca-swe-review.md`) to review those files without editing anything.
> 3. Release all workers and close all worker terminals afterward.

Confirm that Hermes builds specs with `write_worker_spec.py`, receives `worker_done` from both workers, reports `APPROVED`, and closes both worker terminals (`ptyKilled: true`).

---

## Troubleshooting & Host Quirks

- **Windows `python3` exits with code 49:** Bare `python3` invokes the Microsoft Store stub. Pass `--python-cmd "py -3.13"` (or your conda/venv `python.exe`) to `scripts/install.py`.
- **`selector_ambiguous` when creating terminals:** Never rely on `--worktree active` or `path:<dir>` when multiple Orca workspaces share a directory. For git repos use `name:<worktree>` or `identity:<key>`; for non-git folder workspaces resolve `folder:<uuid>` via `"$ORCA" status --json` → `"$ORCA" agent show <orcaSessionId> --environment local --json`.
- **`blockedReason: "agent-trust-workspace"` on first Devin launch:** Inspect the terminal with `orca terminal read --screen`, confirm a trusted repo via `orca terminal send --enter`, then re-wait for `tui-idle`.
- **Worker terminals stay open after `worker-release`:** Always run **both** `orca orchestration worker-release --dispatch <id>` and `orca terminal close --terminal <handle>`.
- **Devin TUI stalls on follow-up mail:** Workers must always use `orca orchestration ask --wait --timeout-ms 600000`, and fix rounds should launch a **fresh** Devin TUI terminal rather than sending follow-up mail to an idle dispatch.
