# PRISM VAULT — Local-Only vs. Hybrid AI Showdown

![PRISM VAULT Local-Only vs. Hybrid AI Scorecard](compare/prism-vault-x-card.png)

> **Thesis:** Frontier judgment (architecture, scoping, surgical escalation) × Local compute abundance (parallel search & deterministic verification) beats either alone — and in this benchmark, **Hybrid AI actually used *fewer* total active tokens and finished 2.9× faster than Local-Only.**

This repository is a **portable, zero-dependency benchmark & playable showcase** comparing:
- **Track A (`runs/local-only/`):** A local model acting as **both Orchestrator and Worker Swarm** (`0` Frontier tokens) using the exact same 3-phase pipeline.
- **Track B (`runs/hybrid/`):** Any frontier coding agent (**Antigravity**, **Claude Code**, **Codex**, etc.) orchestrating the **exact same local model** for high-volume parallel level generation, BFS verification, and iterative repair.

Every single LLM call is metered to JSONL with **separate Local vs. Frontier token accounting** (`uncached_input`, `output`, `reasoning`, `cache_read`, `tok/s`, and estimated cloud cost) and graded objectively by the shared deterministic BFS solver & 50-bot anti-cheese verifier (`tools/verifier.mjs`).

---

## Complete 9-Run 3-Way Matrix (`Local-Only` vs. `Hybrid` vs. `Frontier-Only`)

We tested **Local-Only** and **Hybrid** across all four vLLM `reasoning_effort` levels (`none → low → high → max/default`) on `DeepSeek V4.1 Flash` (DGX), plus a clean zero-baggage **Frontier-Only (`Gemini 4 Neon`)** baseline with exact per-turn USD pricing (`$2.50/1M uncached in · $0.625/1M cache read · $15.00/1M out`):

| Track / `reasoning_effort` | Score | Passed | Playable UI | Wall-Clock | Active Local | Active Frontier | Combined Active | Cloud Cost | Takeaway |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Frontier-Only** *(Neon solo · 23 turns)* | **100 / 100** | **15 / 15** *(par 19.3)* | **YES** | ~10m | `0` | **254.0K** *(91.8K out)* | 254.0K | **`$2.9238`** | Highest solo quality, 4.4× more Frontier output |
| **Local-Only** · `none` *(0 thinking)* | 42 / 100 | 1 / 15 | YES *(39.6 KB)* | 5m 10s | 83.6K | `0` | 83.6K | `$0.00` | 0 thinking fails spatial puzzles |
| **Hybrid** · `none` *(no esc)* | 38 / 100 | 2 / 15 | YES | ~1m | 21.2K | 37.7K | 59.0K | `$0.4315` | Measures 0-thinking worker floor |
| **Local-Only** · `low` | 92 / 100 | 15 / 15 | **NO** *(0 bytes)* | 52m 44s | 572.6K | `0` | 572.6K | `$0.00` | Solved puzzles, 64K loop on UI |
| **Hybrid** · `low` ⭐ **Sweet Spot** | **100 / 100** | **15 / 15** | **YES** | **~22m** | **251.7K** | **50.8K** *(20.8K out)* | **302.5K** | `$1.5013`* | **1.9× fewer tok · 2.4× faster** |
| **Local-Only** · `high` *(Both UI)* | 93 / 100 | 14 / 15 | **YES** *(57.9 KB)* | 1h 13m | 848.0K | `0` | 848.0K | `$0.00` | Best Local-Only; missing L15 |
| **Hybrid** · `high` *(Both UI)* | **100 / 100** | **15 / 15** | **YES** | **~29m** | **361.4K** | **59.7K** *(21.3K out)* | **421.1K** | `$2.0844`* | **2.0× fewer tok · 2.5× faster** |
| **Local-Only** · `max` / default | 87 / 100 | 13 / 15 | **NO** *(0 bytes)* | 1h 53m | 1,144.6K | `0` | 1,144.6K | `$0.00` | Overthinking cliff |
| **Hybrid** · `max` / default | **100 / 100** | **15 / 15** | **YES** | **~29m** | **375.4K** | **50.8K** *(20.6K out)* | **426.2K** | **`$0.8547`** | **2.7× fewer tok · 3.4× cheaper than Frontier-Only** |

*\*Hybrid `low`/`high` cloud costs reflect higher cache-read volume from running inside a longer multi-experiment session; every individual Frontier turn's exact `input $ / cache $ / output $ / cumulative $` breakdown is live in the interactive dashboard.*

### Key Takeaways
1. **Complete 3-Way Tradeoff:** **Frontier-Only** (`$2.9238`, 23 turns, `91.8K` Frontier output tokens) nails `100/100` fast but burns `4.4×` more expensive Frontier output tokens. **Local-Only** (`$0.00`) peaks at `93/100` (`high`, 74m, `848K` tokens, missing L15). **Hybrid** hits the same **`100/100`** (`15/15` + full UI) with **`4.4×` less Frontier output** (`$0.85` at `max`, or `~22m` / `302.5K` total tokens at `low`).
2. **Per-Turn Price Transparency:** Open [the live GitHub Pages dashboard](https://ivanfioravanti.github.io/hybrid-ai-showdown/) to play **all 3 tracks side-by-side** (Local-Only `high`, Hybrid, and Frontier-Only) and inspect every single Gemini 4 Neon turn's exact token count and USD price!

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
