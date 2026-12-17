# PRISM HYBRID — Best Frontier + Local AI Combos

![PRISM HYBRID — Local-Only vs. Hybrid vs. Frontier-Only Scorecard](compare/prism-vault-x-card.png)

> **Thesis:** Frontier judgment (architecture, scoping, surgical escalation) × Local compute abundance (parallel search & deterministic verification) delivers **100/100 Frontier quality at a fraction of the cloud cost** — discovering the best Frontier + Local model combinations across Benchmark Task #1 (**PRISM VAULT**).

This repository is a **portable, zero-dependency benchmark & playable showcase** comparing:
- **Track A (`runs/local-only/`):** A local model acting as **both Orchestrator and Worker Swarm** (`0` Frontier tokens) using the exact same 3-phase pipeline.
- **Track B (`runs/hybrid/`):** Any frontier coding agent (**Antigravity**, **Claude Code**, **Codex**, etc.) orchestrating the **exact same local model** for high-volume parallel level generation, BFS verification, and iterative repair.

Every single LLM call is metered to JSONL with **separate Local vs. Frontier token accounting** (`uncached_input`, `output`, `reasoning`, `cache_read`, `tok/s`, and estimated cloud cost) and graded objectively by the shared deterministic BFS solver & 50-bot anti-cheese verifier (`tools/verifier.mjs`).

---

## Complete Metered Benchmark Matrix (`Local-Only` vs. `Hybrid` vs. `Frontier-Only`)

We tested **Local-Only**, **Hybrid**, and **Frontier-Only** across `DeepSeek-V4.1-Flash-1017` (`none → low → high → max`) and **`DeepSeek-V4.1-Flash-1214`** on DGX, paired with **`Gemini 4 Neon`** (`Neon-high` and `Neon-medium`) — including a **100% matched-harness 3-way flagship comparison** (`local-only-ds41-1214-max` vs. `hybrid-ds41-1214-neonmed-max` vs. `frontier-only-neonmed`) plus an interactive single-session Frontier baseline, all with exact per-turn USD pricing (`$2.50/1M uncached in · $0.625/1M cache read · $15.00/1M out`) and automated headless Chromium replay verification (`tools/verify_replays.py`):

| Combo / Track | Score | Passed (Avg Par) | Browser Replays | Wall Time | Active Local | Active Frontier | Cloud Cost | Takeaway |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Hybrid · `ds41-1214-max / Neon-medium`** 🏆 | **100 / 100** | **15 / 15** *(18.7)* | **15 / 15 PASS** *(73 KB)* | `47m 51s` | `526.8K` *(15/15 Try 1!)* | **80.6K** *(2 calls)* | **`$0.6380`** | **Best value · 7.4× cheaper (matched) · 4.6× cheaper (interactive) · 0 esc** |
| **Frontier-Only · `Neon-medium`** *(matched 3-phase)* | **100 / 100** | **15 / 15** *(16.9)* | **15 / 15 PASS** *(89 KB)* | **`12m 04s`** | `0` | **554.1K** *(17 calls)* | **`$4.7413`** | **Matched-harness Frontier baseline · 4.0× faster, 7.4× pricier** |
| **Local-Only · `ds41-1214-max`** *(matched 3-phase)* | **100 / 100** | **15 / 15** *(14.7)* | **14 / 15** *(129 KB)* | `1h 05m` | `610.4K` *(178K on UI)* | `0` | **`$0.0000`** | **Matched-harness Local baseline · L15 UI drone bug caught by Chromium** |
| **Frontier-Only · `Gemini 4 Neon`** *(interactive)* | **100 / 100** | **15 / 15** *(19.3)* | **15 / 15 PASS** | **`11m 13s`** | `0` | **254.0K** *(23 turns)* | **`$2.9238`** | Interactive multi-turn Frontier baseline (prefix-cached), 4.6× pricier |
| **Hybrid · `ds41-1017-max / Neon-high`** | **100 / 100** | **15 / 15** *(14.9)* | **15 / 15 PASS** | `30m 18s` | `375.4K` *(14/15 loc)* | **50.8K** *(6 calls)* | **`$0.8547`** | **3.4× cheaper vs. interactive · 1 escalation** |
| **Hybrid · `ds41-1214-max / Neon-high`** | **100 / 100** | **15 / 15** *(16.3)* | **15 / 15 PASS** *(101 KB)* | `37m 31s` | `389.1K` *(15/15 Try 1!)* | **98.5K** *(2 calls)* | **`$0.9064`** | **5.2× cheaper (matched) · 15/15 first-try local · 0 escalations** |
| **Hybrid · `ds41-1017-low / Neon-high`** | **100 / 100** | **15 / 15** *(15.4)* | **15 / 15 PASS** | `25m 09s` | `251.7K` *(14/15 loc)* | `50.8K` *(6 calls)* | `$1.5013`* | Lowest combined active tokens (`302.5K`) |
| **Hybrid · `ds41-1017-high / Neon-high`** | **100 / 100** | **15 / 15** *(15.7)* | **15 / 15 PASS** | `31m 15s` | `361.4K` *(14/15 loc)* | `59.7K` *(9 calls)* | `$2.0844`* | 2.0× fewer tokens & 2.3× faster than Local `high` |
| **Hybrid · `ds41-1214-low / Neon-high`** *(32K cap)* | 99 / 100 | 15 / 15 *(18.7)* | **15 / 15 PASS** *(101 KB)* | `1h 08m` | `555.6K` *(11/15 loc)* | `338.6K` *(6 calls)* | `$3.6913` | 4 escalations on `Neon-high` burned 176K thinking tok |
| **Local-Only · `ds41-1017-high`** *(64K cap)* | 93 / 100 | 14 / 15 *(16.0)* | **14 / 14 PASS** *(58 KB)* | `1h 13m` | `848.0K` | `0` | `$0.0000` | Best `1017` Local-Only; missing L15 |
| **Local-Only · `ds41-1017-low`** *(64K cap)* | 92 / 100 | 15 / 15 *(14.9)* | **NO UI** *(0 B)* | `52m 44s` | `572.6K` | `0` | `$0.0000` | Solved puzzles, hit 64K loop on UI |
| **Local-Only · `ds41-1017-max`** *(64K cap)* | 87 / 100 | 13 / 15 *(14.1)* | **NO UI** *(0 B)* | `1h 53m` | `1,144.6K` | `0` | `$0.0000` | Overthinking cliff without orchestration |
| **Local-Only · `ds41-1017-none`** *(0 thinking)* | 42 / 100 | 1 / 15 *(13.0)* | `7 / 8` *(40 KB)* | `5m 10s` | `83.6K` | `0` | `$0.0000` | 0 thinking fails spatial puzzles |
| **Hybrid · `ds41-1017-none`** *(no esc)* | 38 / 100 | 2 / 15 *(23.9)* | `3 / 7` | `2m 16s` | `21.2K` | `37.7K` | `$0.4315` | Measures 0-thinking worker floor |

*\*`ds41-1017` Hybrid `low`/`high` cloud costs reflect higher cache-read volume from running inside a longer shared chat session; all `ds41-1214` and `frontier-only-neonmed` runs executed in clean isolated `agy` CLI sessions through the exact same `local_orchestrator.py` harness. Every individual Frontier turn's exact `input $ / cache $ / output $ / cumulative $` breakdown is auditable in the live dashboard.*

### Key Takeaways
1. **Matched-Harness Flagship (`$0.6380` vs. `$4.7413` — 7.4× Lower Cloud Cost):** On the identical stateless 3-phase pipeline (`local_orchestrator.py`), **`Hybrid (ds41-1214-max / Neon-medium)`** matched **`Frontier-Only (Neon-medium)`** at **`100/100` (`15/15` Try 1, `15/15` Chromium replays, `0` JS errors)** with higher puzzle depth (`Avg Par 18.7` vs. `16.9`), **7.4× lower marginal cloud API cost (`-86.5%`)**, and **6.9× fewer Frontier active tokens (`80.6K` vs. `554.1K`)** — trading off **4.0× longer wall time (`47m 51s` vs. `12m 04s`)**. Even against the prefix-cached interactive Frontier baseline (`$2.9238`), Hybrid is **4.6× cheaper (`-78.2%`)**.
2. **Why Hybrid Still Beats Local-Only Even When Local Hits 100/100 on Puzzles:** `DeepSeek-V4.1-Flash-1214` (`max`, unlimited) was remarkably strong solo — scoring `100/100` on `levels.json` and `14/15` Chromium replays at `$0.00` cloud spend — **but** burned `177.9K` tokens (~24 min) building a `129 KB` `index.html`, ran `1h 05m` total, and shipped a subtle patrol-drone rule bug on Level 15 (`14/15` replays) that `tools/verify_replays.py` caught automatically. Letting `Gemini 4 Neon-medium` author the architecture + `index.html` (`$0.64`) and offloading the 15-level forge to DGX eliminated that bug (`15/15` replays) and cut 18 minutes off Local-Only wall time.
3. **Why Removing `max_tokens` Unlocked 100% First-Try Local Success:** At true `reasoning_effort=max`, complex Chapter 2–3 levels naturally use `26K–77K` local reasoning tokens (at `$0.00` on DGX). Removing artificial `24K`/`32K` output caps eliminated mid-thought truncations and drove Frontier escalations down to **0** (`30/30` consecutive Try-1 passes across both unlimited `ds41-1214-max` Hybrid runs).
4. **Full Transparency:** Open [the live dashboard](https://ivanfioravanti.github.io/hybrid-ai-showdown/) to play every build side-by-side, inspect per-turn USD prices and Chromium replay logs (`metrics/replays.json`), or build custom multi-run comparison cards.

---

## How the Benchmark Works (Methodology & Ground Truth)

To keep every score, token count, Wall time, and dollar figure **grounded in deterministic truth** (zero LLM-as-a-judge, zero subjective "vibes"), every run follows the exact same specification, pipeline, verifier, and JSONL ledger.

### 1. The Task: PRISM HYBRID (`SPEC.md`)
Each track must build the **PRISM HYBRID** tactical puzzle game from scratch — a complete, self-contained HTML5 Canvas turn-based game (`index.html`) plus a 15-level campaign (`levels.json`) spanning three escalating chapters:
- **Chapter 1 — Spatial Vaults (`L01–L05`):** Pushable crates (`B`), pressure plates (`P`), energy gates (`G`), and data keys (`K`).
- **Chapter 2 — Optics & Portals (`L06–L10`):** Continuous laser emitters, rotatable mirrors (`/` / `\`), laser receivers (`R`), and paired teleporter portals (`1` / `2`).
- **Chapter 3 — Patrol Synthesis (`L11–L15`):** Deterministic patrol drones (`pingpong` / `loop`) with lethal forward vision tiles combined with Chapter 1 & 2 mechanics.

Because every grid must be compact (`7×5` to `13×11`), mathematically solvable, mechanically non-trivial, and resistant to simple bots, models cannot recite memorized training solutions — they must reason over multi-step state spaces and synthesize a working deterministic engine.

### 2. Fair 3-Phase Execution Pipeline
Every track (`Local-Only`, `Hybrid`, and CLI-driven `Frontier-Only`) executes the same three-phase protocol via `tools/local_orchestrator.py`:
1. **Phase 1A — Design Brief (`design_brief.json`):** The orchestrator reads `SPEC.md` and authors a cohesive 15-level concept arc across the 3 chapters.
2. **Phase 1B — Playable Canvas Engine (`index.html`):** The orchestrator reads `SPEC.md` + `tools/verifier.mjs` and emits a standalone single-file HTML5 Canvas game implementing every deterministic rule 1:1 (including keyboard/button controls, Undo, Reset, Hint, Web Audio SFX, and a live **"Watch AI Solution"** replay mode).
3. **Phase 2 — Parallel Level Forge (`levels.json`):** Workers (up to 5 concurrent slots) generate levels in parallel. After each candidate, `tools/verifier.mjs` runs immediately and feeds exact structured failure diagnostics back into a `verify → diagnose → mutate` retry loop (up to `max_attempts`).
4. **Phase 3 — Surgical Escalation & Final Verification:** Only levels that still fail or remain missing after worker retries escalate to the orchestrator. Finally, `tools/verifier.mjs --write-solutions` computes and embeds the exact optimal BFS move sequence for every solvable level.

**Clean-Room Isolation:** Both CLI adapters (`tools/agy_worker.py` for Antigravity `agy` and `tools/codex_worker.py` for Codex CLI) execute every single prompt inside a fresh temporary directory (`tempfile.TemporaryDirectory`) with slash commands disabled so models can never inspect or copy existing `runs/`.

### 3. Zero-Vibes Deterministic Grading (`tools/verifier.mjs`)
Every campaign is graded objectively by `tools/verifier.mjs` (zero external dependencies — re-runnable anytime with `node tools/verifier.mjs runs/<run>/levels.json`):
- **Schema & Tile Integrity:** Rectangular grid (`7..13 × 5..11`), valid tile symbols, exactly 1 start (`S`) and 1 exit (`E`), paired portals (`0` or `2`), valid emitter walls and orthogonal drone paths, and safe spawn check (player cannot start inside a beam or drone vision).
- **Exact BFS Shortest-Path Solver:** Performs an exact breadth-first search over the full discrete state space (player position, crate coordinates, collected keys, mirror orientations, and drone step indices, up to `120,000` visited states) to prove solvability and compute the exact optimal move count (`minMoves` / par).
- **Par Window & Difficulty Ramp:** Each level has a chapter-calibrated par window (`L01: 5–10` up to `L15: 18–36`). At the campaign level, average par must increase monotonically (`Ch1 < Ch2 < Ch3`) or incur a ramp penalty.
- **Chapter Mechanic Proof:** Replays the exact optimal BFS path and verifies it genuinely exercises the required mechanics (Ch1: crate pushed onto plate opening a gate; Ch2: laser optics used + mirror rotation or portal traversal; Ch3: active proximity/blocking interaction with patrol drones + a Ch1/Ch2 mechanic).
- **50-Bot Anti-Cheese Suite:** Runs **25 greedy-heuristic bots + 25 random-walk bots** against every level. Bots must win `≤ 25%` of runs, and `minMoves` must satisfy `minMoves ≥ Manhattan(S, E) + 2` so direct-walk shortcuts are rejected automatically.
- **Campaign Score (`0–100`):** Mean score across all 15 slots (missing levels score `0`) minus any chapter ramp penalty.

### 4. Exact Token, Wall Time & USD Cost Accounting
Every single LLM call appends one immutable JSON record to `runs/<run>/metrics/tokens.jsonl`, tagged with `tier` (`"local"` vs. `"frontier"`), `provider`, `model`, `role`, `prompt_tokens`, `cached_tokens`, `completion_tokens`, `reasoning_tokens`, `latency_ms`, and `tok_per_sec`:
- **Active Tokens:** Defined as `max(0, prompt_tokens - cached_tokens) + completion_tokens` (including thinking/reasoning tokens). Separating cache reads prevents long prompt-cache prefixes from artificially inflating compute totals.
- **Marginal Cloud API Cost (USD):** Computed per turn from exact logged usage using the reference rates in `config.json` (for `gemini-4-neon`: `$2.50 / 1M` uncached input, `$0.625 / 1M` cache read, `$15.00 / 1M` output including thinking tokens). Local DGX inference is metered at `$0.00` marginal cloud API spend.
- **Wall Time:** End-to-end active wall-clock seconds across all phases, recorded in `runs/<run>/metrics/run_meta.json` and displayed right beside Cloud Cost so the speed-vs-cost tradeoff is always transparent.
- **Browser UI Replay Verification (`metrics/replays.json`):** `Campaign Score (0–100)` grades `levels.json` deterministically. To also prove that each generated `index.html` faithfully implements every game rule without JS bugs, `tools/verify_replays.py` runs every level's optimal BFS solution in headless Chromium and records observed wins, move counts, console errors, and SHA-256 hashes of `index.html` + `levels.json`.
- **Independent Audit:** Every run's raw `levels.json`, `design_brief.json`, `index.html`, `metrics/tokens.jsonl`, `metrics/verify.json`, and `metrics/run_meta.json` is committed in `runs/<run>/` and linked directly in the dashboard:
  ```bash
  node tools/verifier.mjs runs/hybrid-ds41-1214-neonmed-max/levels.json
  python3 tools/metrics.py report
  ```

### 5. Scope, Cost Model & Limitations (Threats to Validity)
- **Marginal Cloud API Cost ≠ Zero Total Cost:** Local `$0.00` tracks marginal cloud API expenditure only — it excludes local GPU hardware amortization, electricity, and higher wall-clock latency (which is why **Wall Time** is reported alongside cost on every card).
- **Matched-Harness Flagship vs. Historical Runs:** The flagship `ds41-1214-max / Neon-medium` 3-way comparison runs all three tracks (`Local-Only`, `Hybrid`, `Frontier-Only`) through the exact same stateless 3-phase `local_orchestrator.py` harness with identical prompts and `max_tokens=unlimited`. Earlier `ds41-1017` runs used an interactive agent session and 24K/64K caps and are clearly separated.
- **Workload Scope:** PRISM HYBRID is a *decomposable architecture + parallel verification* task (1 game engine + 15 independent search-heavy puzzles). Hybrid AI delivers the largest savings on workloads with this shape (parallel test/data/level synthesis, multi-module migrations, search-and-verify loops) and smaller savings on purely sequential single-file tasks.
- **Sample Size:** Most individual entries are `n = 1` trials with fresh model-generated briefs (with `30/30` consecutive Try-1 replication across both unlimited `ds41-1214-max` Hybrid runs).

---

## Play the Included Game & Inspect the Dashboard

Requires only Python 3 and Node.js 18+ (zero `npm install` or `pip install` needed):

```bash
git clone https://github.com/ivanfioravanti/hybrid-ai-showdown.git
cd hybrid-ai-showdown
python3 -m http.server 8787
```

Then open:
- **Side-by-side comparison & Token HUD:** http://localhost:8787/compare/
- **Full-screen playable PRISM VAULT (Hybrid 15/15):** http://localhost:8787/runs/hybrid/ *(try **▶ Watch AI Solution** on Level 15!)*
- **X card gallery** at http://localhost:8787/compare/x-card.html

---

## Host multiple experiments

A **run** is one folder under `runs/`. An **experiment** compares up to three runs. Start each trial with a fresh name so previous games and token logs stay available. For example, these folders automatically form the experiment `trial-2`.

| Run folder | Track |
| --- | --- |
| `runs/local-only-trial-2/` | Local-Only |
| `runs/hybrid-trial-2/` | Hybrid |
| `runs/frontier-only-trial-2/` | Frontier-Only |

Start with any one track. The comparison grows as you add the others. Other folder names appear as standalone results. Use letters, digits, dots, underscores and hyphens, starting with a letter or digit. The report discovers folders containing `levels.json`, `index.html`, `metrics/tokens.jsonl` or `metrics/run_meta.json`. It skips `ping-test`, hidden folders and symlinks. Missing measurements appear as dashes.

To choose a display name, compare differently named runs, or reuse a baseline, add an entry to the `experiments` object in [experiments.json](experiments.json). For example, this entry reuses the bundled Frontier-Only run.

```json
{
  "trial-2": {
    "label": "Second trial",
    "local-only": "local-only-trial-2",
    "hybrid": "hybrid-trial-2",
    "frontier-only": "frontier-only"
  }
}
```

Set `default` to the experiment ID you want visitors to see first. The dashboard follows manifest order, then lists discovered experiments alphabetically. The default and named comparisons are independent. Existing links such as `/compare/?preset=high` still work.

### Generate and share X cards

Both local runners and the frontier recording and import commands rebuild the report when they finish. After manually adding or editing results, run `python3 tools/metrics.py report`. The command verifies each campaign once and generates a 1600 × 900 SVG and a static HTML page per run and per multi-run experiment. Rebuilding updates those files in place.

- [Open the dashboard](compare/index.html) at `/compare/?experiment=trial-2` or select a specific result with `/compare/?run=hybrid-trial-2`.
- Browse [all X cards](compare/x-card.html) at `/compare/x-card.html`. Open a card to download its PNG or SVG.
- For a link preview, share the generated HTML page, such as `/compare/cards/runs/hybrid-trial-2.html` or `/compare/cards/experiments/trial-2.html`. Each page includes its own X and Open Graph metadata.

For **static PNGs and social previews**, install `rsvg-convert` on the machine that builds the report (`brew install librsvg` on macOS or `sudo apt install librsvg2-bin` on Debian/Ubuntu). The report generates PNGs automatically when the tool is available. Without it, SVG cards and in-browser PNG downloads still work. Set `site_url` in [config.json](config.json) to your public site root, including the repository path. Rebuild and host `index.html`, `compare/` and the corresponding `runs/` together. Check the token logs and run metadata for private information before publishing.

---

## Replicate This on Your Own Machine

Works with any OpenAI-compatible local server (**Ollama**, **LM Studio**, **mlx-lm**, **llama.cpp**, **vLLM**, **SGLang**).

### 1. Point to Your Local Model
Edit `config.json` **or** export environment variables:

```bash
# Example: Ollama
export LOCAL_BASE_URL="http://localhost:11434/v1"
export LOCAL_MODEL="qwen3:32b"
export LOCAL_THINKING_LEVEL=""   # leave empty if your server doesn't use thinking_level

# Example: LM Studio
export LOCAL_BASE_URL="http://localhost:1234/v1"
export LOCAL_MODEL="deepseek-v4.1-flash"

# Example: vLLM / SGLang / DGX (with custom reasoning_effort, max_tokens & timeout)
export LOCAL_BASE_URL="http://localhost:8000/v1"
export LOCAL_MODEL="deepseek-v4.1-flash"
export LOCAL_REASONING_EFFORT="high"
export LOCAL_MAX_TOKENS="65536"
export LOCAL_TIMEOUT_SECONDS="2100"
```

Verify connectivity and exact token usage reporting:
```bash
python3 tools/local_worker.py ping
```

### 2. Run Track A — Local-Only Orchestrator (Zero Frontier Tokens)
Runs the exact same 3-phase pipeline (Phase 1: brief + `index.html`, Phase 2: parallel 15-level forge, Phase 3: local escalation) using **only your local model**. Pass `--reasoning-effort` and `--max-tokens` directly on the CLI:

```bash
python3 tools/local_orchestrator.py --run local-only-trial-2 --reasoning-effort high --concurrency 5 --max-attempts 3 --max-tokens 65536
```

Use `--reset` only to replace the contents of the selected run.

*(There is also an autonomous tool-calling single-agent runner at `tools/local_agent_runner.py` if you want to compare against a monolithic local coding loop.)*

### 3. Run Track B — Hybrid (Antigravity, Claude Code, or Codex)
Open this repo in your frontier coding agent and prompt:

> *"Follow `HYBRID_PLAYBOOK.md` and `SPEC.md` to execute Track B in `runs/hybrid-trial-2/`, delegating level generation and verification loops to `tools/local_worker.py forge --run hybrid-trial-2`."*

After finishing Track B, import exact Frontier tokens into the unified ledger:

```bash
# Antigravity
python3 tools/metrics.py import-frontier --run hybrid-trial-2 --agent antigravity --latest

# Claude Code
python3 tools/metrics.py import-frontier --run hybrid-trial-2 --agent claude-code --latest

# Codex CLI
python3 tools/metrics.py import-frontier --run hybrid-trial-2 --agent codex --latest

# Any other agent (manual)
python3 tools/metrics.py record-frontier --run hybrid-trial-2 --agent custom --model my-frontier --input-tokens 30000 --output-tokens 20000
```

### 4. Verify & Rebuild the Comparison Report
```bash
node tools/verifier.mjs runs/hybrid-trial-2/levels.json
python3 tools/metrics.py report
```

---

## Repository Structure

```text
hybrid-ai-showdown/
├── SPEC.md                     # Shared PRISM VAULT game rules & deterministic grading bar
├── HYBRID_PLAYBOOK.md          # Agent-agnostic orchestration guide (Antigravity / Claude Code / Codex)
├── AGENTS.md / CLAUDE.md       # Agent entry instructions
├── config.json                 # Local endpoint, model, frontier pricing and public site URL
├── experiments.json            # Optional named comparisons and default experiment
├── tools/
│   ├── verifier.mjs            # Deterministic engine, exact BFS solver & 50-bot anti-cheese grader
│   ├── local_worker.py         # OpenAI-compatible client, parallel Level Forge & JSONL token logger
│   ├── local_orchestrator.py   # Fair 3-phase Local-Only orchestrator (apples-to-apples Track A)
│   ├── local_agent_runner.py   # Optional monolithic tool-calling local agent runner
│   ├── experiments.py          # Run discovery and comparison groups
│   ├── scorecards.py           # X card SVG, PNG and static preview generation
│   └── metrics.py              # Unified token ledger (Antigravity / Claude Code / Codex adapters)
├── runs/
│   ├── local-only/             # Reference Local-Only artifacts + sanitized metrics/tokens.jsonl
│   └── hybrid/                 # Reference Hybrid playable game + 15/15 levels + metrics/tokens.jsonl
└── compare/
    ├── index.html              # Side-by-side playable showdown & live Token HUD
    ├── x-card.html             # X card gallery
    ├── cards/                  # Generated run and experiment cards
    ├── prism-vault-x-card.png  # Historical nine-run graphic used in this README
    └── report.json             # Generated showdown telemetry
```

## License

MIT — see [LICENSE](LICENSE).
