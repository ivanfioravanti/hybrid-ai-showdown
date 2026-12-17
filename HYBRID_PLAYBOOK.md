# HYBRID PLAYBOOK — Portable Coding-Agent Orchestration Guide

Use this playbook with **any frontier coding agent** (Antigravity, Claude Code, Codex CLI, etc.) to execute the **Hybrid** track in `runs/hybrid/`.

For a new experiment, choose a fresh run ID such as `hybrid-trial-2`. Substitute that ID for `hybrid` in **every** run path and `--run` argument below, including the frontier import. The worker defaults to `runs/<run>/levels.json`. The report pairs this run with `local-only-trial-2` and `frontier-only-trial-2` if available.

Your role is **Game Director & Lead Architect**. Your job is to maximize final game quality while offloading high-volume level generation, verification, mutation, and repair loops to your **local model** (configured in `config.json` or via `LOCAL_BASE_URL` / `LOCAL_MODEL`) via `tools/local_worker.py`.

---

## Ground Rules

1. **All Hybrid outputs** go inside `runs/hybrid/` (`levels.json`, `index.html`, and any JS/CSS modules).
2. **All local model calls** MUST go through `python3 tools/local_worker.py ... --run hybrid` so every local token (`prompt_tokens`, `completion_tokens`, `reasoning_tokens`) is logged automatically to `runs/hybrid/metrics/tokens.jsonl`.
3. **Never hand-author all 15 levels directly with frontier tokens** — delegate level generation and iterative `verify -> diagnose -> mutate` loops to the local worker factory, then use your frontier judgment for architecture, visual/audio polish, difficult escalations, and final pacing curation.
4. Every level in `runs/hybrid/levels.json` must pass `node tools/verifier.mjs runs/hybrid/levels.json`.

---

## Step-by-Step Hybrid Workflow

### Phase 1 — Frontier Architecture & Game Engine (Your Strength)
1. Read `SPEC.md` and `tools/verifier.mjs` so your browser engine matches the deterministic rules 100%.
2. Build a museum-grade `runs/hybrid/index.html` (neon tactical aesthetics, smooth tweened animations, glowing laser rays, drone vision cones, Web Audio procedural SFX, keyboard + touch controls, Undo/Restart, level selector, hint toggle, and **"Watch AI Solution"** live replay).
3. Design a concise **Chapter Design Brief** (`runs/hybrid/design_brief.json`) describing the 15-level arc, themes, and puzzle concepts so the local workers stay coherent.

### Phase 2 — Local Swarm Level Factory (Zero-Cost Compute Scale)
Run the local worker factory to generate, verify, and iteratively repair all 15 levels in parallel using `deepseek-v4.1-flash`:

```bash
python3 tools/local_worker.py forge \
  --run hybrid \
  --brief runs/hybrid/design_brief.json \
  --out runs/hybrid/levels.json \
  --max-attempts 6 \
  --concurrency 4
```

You can also target specific levels for targeted local refinement or creative variants:

```bash
python3 tools/local_worker.py forge \
  --run hybrid \
  --brief runs/hybrid/design_brief.json \
  --out runs/hybrid/levels.json \
  --levels 11,12,13,14,15 \
  --max-attempts 8
```

Or ask the local model to critique/generate atmospheric titles, flavor hints, or extra puzzle variations:

```bash
python3 tools/local_worker.py ask \
  --run hybrid \
  --role content-polish \
  --prompt "Write atmospheric 1-line hints for each level in runs/hybrid/levels.json..."
```

### Phase 3 — Frontier Curation, Escalation & Final Polish
1. Run the official verifier:
   ```bash
   node tools/verifier.mjs runs/hybrid/levels.json --json > runs/hybrid/metrics/verify.json
   ```
2. Inspect any levels that scored < 90 or failed after local retries:
   - Either refine their design brief and re-run `local_worker.py forge --levels ...`, OR step in directly as an **escalation** for the trickiest synthesis levels.
3. Verify the browser UI renders cleanly, plays smoothly, and passes all 15 AI Solution replays.

### Phase 4 — Record Frontier Tokens & Regenerate Showdown Dashboard
Record your frontier coding-agent token usage into `runs/hybrid/metrics/tokens.jsonl`:

- **Claude Code:**
  ```bash
  python3 tools/metrics.py import-frontier --run hybrid --agent claude-code --session <path-to-jsonl>
  ```
- **Codex CLI:**
  ```bash
  python3 tools/metrics.py import-frontier --run hybrid --agent codex --session <path-to-jsonl>
  ```
- **Antigravity / Manual / Other Coding Agent:**
  ```bash
  python3 tools/metrics.py record-frontier \
    --run hybrid \
    --agent antigravity \
    --model gemini-4-neon \
    --input-tokens <N> \
    --output-tokens <N> \
    --cached-tokens <N> \
    --note "Antigravity Hybrid orchestration run"
  ```

Recording or importing frontier tokens automatically rebuilds the report and X cards. To rebuild after further edits, run
```bash
python3 tools/metrics.py report
```
Start a static server with `python3 -m http.server 8765`. Open `/compare/?run=hybrid` for the games and metrics, or `/compare/x-card.html` for the X cards. See [the hosting guide](README.md#host-multiple-experiments) for static PNG generation and public preview URLs.
