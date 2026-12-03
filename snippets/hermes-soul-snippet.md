# Recommended Hermes SOUL.md Snippet

**Recommended:** append this snippet for the full token-efficiency gains. It is not optional for the designed savings.

Copy the fenced block into `$HERMES_HOME/SOUL.md`. `scripts/install.py` never edits `SOUL.md` automatically.

```markdown
## H-O-D Superpowers Token Discipline

- Treat Hermes tokens as paid currency. Treat Orca Devin TUI worker turns as free currency.
- Offload multi-step coding, debugging, and code review to `orca-devin-superpowers` workers. Use explicit `--model swe-2-1-<tier>` values. Do not use Hermes `delegate_task` for this work.
- Batch independent read-only tool calls in one turn.
- Filter large logs and data in `execute_code` before printing results.
- Keep sessions short. Start a fresh chat for each epic.
- Narrate at most one line during a run. Do not replay process details.
- Report rounds in this compact shape: `Status / Tasks / Verification / Concerns / Next action`.
- Support every verification claim with real command output.
```
