# PRISM VAULT — Local-Only vs. Hybrid AI Showdown

![PRISM VAULT Local-Only vs. Hybrid AI Scorecard](compare/prism-vault-x-card.png)

> **Thesis:** Frontier judgment (architecture, scoping, surgical escalation) × Local compute abundance (parallel search & deterministic verification) beats either alone — and in this benchmark, **Hybrid AI actually used *fewer* total active tokens and finished 2.9× faster than Local-Only.**

This repository is a **portable, zero-dependency benchmark & playable showcase** comparing:
- **Track A (`runs/local-only/`):** A local model acting as **both Orchestrator and Worker Swarm** (`0` Frontier tokens) using the exact same 3-phase pipeline.
- **Track B (`runs/hybrid/`):** Any frontier coding agent (**Antigravity**, **Claude Code**, **Codex**, etc.) orchestrating the **exact same local model** for high-volume parallel level generation, BFS verification, and iterative repair.

Every single LLM call is metered to JSONL with **separate Local vs. Frontier token accounting** (`uncached_input`, `output`, `reasoning`, `cache_read`, `tok/s`, and estimated cloud cost) and graded objectively by the shared deterministic BFS solver & 50-bot anti-cheese verifier (`tools/verifier.mjs`).

---

## Complete 8-Run Reasoning-Effort Sweep (`DeepSeek V4.1 Flash` on DGX)

We ran **Local-Only** vs. **Hybrid** across all four vLLM `reasoning_effort` levels (`none → low → high → max/default`) using the exact same 3-phase orchestrator + parallel forge harness:

| `reasoning_effort` | Track | Score | Passed | Playable UI | Wall-Clock | Active Local | Active Frontier | Combined Active | Hybrid Advantage |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`none`** *(0 thinking)* | Local-Only | 42 / 100 | 1 / 15 | YES *(39.6 KB)* | 5m 10s | 83.6K | 0 | 83.6K | *Lower floor: 0 thinking* |
| **`none`** *(0 thinking)* | Hybrid *(no esc)* | 38 / 100 | 2 / 15 | YES | ~1m | 21.2K | 37.7K | 59.0K | *fails spatial puzzles* |
| **`low`** ⭐ **Sweet Spot** | Local-Only | 92 / 100 | 15 / 15 | **NO** *(0 bytes)* | 52m 44s | 572.6K | 0 | 572.6K | — |
| **`low`** ⭐ **Sweet Spot** | **Hybrid** | **100 / 100** | **15 / 15** | **YES** | **~22m** | **251.7K** | **50.8K** *(16.8%)* | **302.5K** | **1.9× fewer tok · 2.4× faster** |
| **`high`** *(Both UI)* | Local-Only | 93 / 100 | 14 / 15 | **YES** *(57.9 KB)* | 1h 13m | 848.0K | 0 | 848.0K | — |
| **`high`** *(Both UI)* | **Hybrid** | **100 / 100** | **15 / 15** | **YES** | **~29m** | **361.4K** | **59.7K** *(14.2%)* | **421.1K** | **2.0× fewer tok · 2.5× faster** |
| **`max` / default** | Local-Only | 87 / 100 | 13 / 15 | **NO** *(0 bytes)* | 1h 53m | 1,144.6K | 0 | 1,144.6K | — |
| **`max` / default** | **Hybrid** | **100 / 100** | **15 / 15** | **YES** | **~29m** | **375.4K** | **50.8K** *(11.9%)* | **426.2K** | **2.7× fewer tok · 3.9× faster** |

### Key Takeaways
1. **Hybrid Unlocks the `reasoning_effort: "low"` Goldilocks Zone:** With Frontier scoping & architecture, the local swarm only needs **`low`** reasoning to hit **100/100 (`15/15` + full playable UI)** in **~22 minutes** and **302.5K combined active tokens** — **2.8× fewer tokens & 3.3× faster** than Local-Only's best playable run (`high`: `848.0K`, `1h 13m`, `93/100`).
2. **Local-Only's Painful Tradeoff:** At `none`, Local-Only builds a 39.6 KB UI in 92s (`reason=0`) but collapses on puzzles (`1/15`). At `low` and `max`, it solves puzzles (`13–15/15`) but gets trapped in 64K reasoning loops on `index.html` (`0 bytes`). Only `high` emits both UI + puzzles (`93/100`), at 848K tokens and 74 minutes while still missing `L15`.
3. **Toggle All 4 Experiments Live:** Open [the live GitHub Pages dashboard](https://ivanfioravanti.github.io/hybrid-ai-showdown/) and switch between **`high`**, **`low`**, **`max`**, and **`none`** right in the top bar!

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
- **1600×900 X Scorecard:** http://localhost:8787/compare/x-card.html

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
python3 tools/local_orchestrator.py --reset --reasoning-effort high --concurrency 5 --max-attempts 3 --max-tokens 65536
```

*(There is also an autonomous tool-calling single-agent runner at `tools/local_agent_runner.py` if you want to compare against a monolithic local coding loop.)*

### 3. Run Track B — Hybrid (Antigravity, Claude Code, or Codex)
Open this repo in your frontier coding agent and prompt:

> *"Follow `HYBRID_PLAYBOOK.md` and `SPEC.md` to execute Track B in `runs/hybrid/`, delegating level generation and verification loops to `tools/local_worker.py forge`."*

After finishing Track B, import exact Frontier tokens into the unified ledger:

```bash
# Antigravity
python3 tools/metrics.py import-frontier --run hybrid --agent antigravity --latest

# Claude Code
python3 tools/metrics.py import-frontier --run hybrid --agent claude-code --latest

# Codex CLI
python3 tools/metrics.py import-frontier --run hybrid --agent codex --latest

# Any other agent (manual)
python3 tools/metrics.py record-frontier --run hybrid --agent custom --model my-frontier --input-tokens 30000 --output-tokens 20000
```

### 4. Verify & Rebuild the Comparison Report
```bash
node tools/verifier.mjs runs/hybrid/levels.json
python3 tools/metrics.py report
```

---

## Repository Structure

```text
hybrid-ai-showdown/
├── SPEC.md                     # Shared PRISM VAULT game rules & deterministic grading bar
├── HYBRID_PLAYBOOK.md          # Agent-agnostic orchestration guide (Antigravity / Claude Code / Codex)
├── AGENTS.md / CLAUDE.md       # Agent entry instructions
├── config.json                 # Local endpoint + model + frontier pricing config
├── tools/
│   ├── verifier.mjs            # Deterministic engine, exact BFS solver & 50-bot anti-cheese grader
│   ├── local_worker.py         # OpenAI-compatible client, parallel Level Forge & JSONL token logger
│   ├── local_orchestrator.py   # Fair 3-phase Local-Only orchestrator (apples-to-apples Track A)
│   ├── local_agent_runner.py   # Optional monolithic tool-calling local agent runner
│   └── metrics.py              # Unified token ledger (Antigravity / Claude Code / Codex adapters)
├── runs/
│   ├── local-only/             # Reference Local-Only artifacts + sanitized metrics/tokens.jsonl
│   └── hybrid/                 # Reference Hybrid playable game + 15/15 levels + metrics/tokens.jsonl
└── compare/
    ├── index.html              # Side-by-side playable showdown & live Token HUD
    ├── x-card.html             # 1600×900 dark-mode Bento scorecard
    ├── prism-vault-x-card.png  # Exported 2× Retina X graphic
    └── report.json             # Generated showdown telemetry
```

## License

MIT — see [LICENSE](LICENSE).
