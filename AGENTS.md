# Agent Instructions (Antigravity / Codex / Claude Code / Universal)

This repository is a portable **Local-Only vs. Hybrid AI Showdown** harness.

- Read `SPEC.md` for the complete game specification (**PRISM VAULT**) and deterministic rules.
- If you are executing the **Hybrid** track, follow `HYBRID_PLAYBOOK.md` and delegate high-volume level generation/verification/mutation loops to the local model via `tools/local_worker.py`.
- Never modify `tools/verifier.mjs` to weaken verification rules during a run.
- Always run `node tools/verifier.mjs runs/<track>/levels.json` and `python3 tools/metrics.py report` before finishing.
