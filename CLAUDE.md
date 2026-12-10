# Claude Code Instructions

Follow `AGENTS.md`, `SPEC.md`, and `HYBRID_PLAYBOOK.md`.

When finishing a Hybrid run in Claude Code, import this session's exact frontier token usage automatically with:

```bash
python3 tools/metrics.py import-frontier --run hybrid --agent claude-code --latest
python3 tools/metrics.py report
```
