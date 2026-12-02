# Optional Hermes SOUL.md Snippet

Append this paragraph to `$HERMES_HOME/SOUL.md` (optional — `scripts/install.py` never edits your `SOUL.md` automatically) if you want Hermes to default to Orca Devin TUI workers for multi-step coding, debugging, and code review:

```markdown
Token discipline: batch independent read-only tool calls in one turn and use `execute_code` to filter large files/logs before printing. Offload multi-step coding, debugging, and code review to Orca Devin TUI workers (`orca-devin-superpowers`) instead of Hermes `delegate_task`.
```
