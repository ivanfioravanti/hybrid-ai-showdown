# PRISM VAULT — Local-Only vs. Hybrid AI Showdown

![PRISM VAULT Local-Only vs. Hybrid AI Scorecard](compare/prism-vault-x-card.png)

> **Thesis:** Frontier judgment (architecture, scoping, surgical escalation) × Local compute abundance (parallel search & deterministic verification) beats either alone — and in this benchmark, **Hybrid AI actually used *fewer* total active tokens and finished 2.9× faster than Local-Only.**

This repository is a **portable, zero-dependency benchmark & playable showcase** comparing:
- **Track A (`runs/local-only/`):** A local model acting as **both Orchestrator and Worker Swarm** (`0` Frontier tokens) using the exact same 3-phase pipeline.
- **Track B (`runs/hybrid/`):** Any frontier coding agent (**Antigravity**, **Claude Code**, **Codex**, etc.) orchestrating the **exact same local model** for high-volume parallel level generation, BFS verification, and iterative repair.

Every single LLM call is metered to JSONL with **separate Local vs. Frontier token accounting** (`uncached_input`, `output`, `reasoning`, `cache_read`, `tok/s`, and estimated cloud cost) and graded objectively by the shared deterministic BFS solver & 50-bot anti-cheese verifier (`tools/verifier.mjs`).

---

## Reference Run Results (`DeepSeek V4.1 Flash`, `thinking_level=max` on DGX)

We tested Local-Only at both **32K** and **64K (`65,536`, zero timeouts)** `max_tokens` against the same 3-phase orchestrator + parallel forge harness:

| Metric | Track A: **Local-Only (32K)** | Track A: **Local-Only (64K, 0 timeouts)** | Track B: **Hybrid** *(Neon + Local 24K)* |
| :--- | :---: | :---: | :---: |
| **Campaign Score** | 67 / 100 | **87 / 100** | **100 / 100 (`+13 pts`)** |
| **Verified Levels Passed** | 11 / 15 *(4 timeouts)* | **13 / 15** *(15/15 solvable; L14/15 failed)* | **15 / 15** *(14/15 local + 1-line fix L07)* |
| **Playable Game UI (`index.html`)** | Failed *(2×32K reasoning)* | **Failed** *(2×64K = 131K reasoning, 0 bytes)* | **Complete** *(Canvas + Web Audio + AI Replay)* |
| **Wall-Clock Time** | 83m 43s | **1h 53m 34s** (`6,814s`) | **~29m** — **3.9× faster** |
| **Active Local Tokens** | 478.5K *(+11 timeouts)* | **`1,144,571`** (`1,177,083` total) | **`375,391`** (`387,935` total) |
| **Active Frontier Tokens** | `0` | `0` | **`50,807`** *(+753.1K cache)* |
| **Combined Active Tokens** | `478.5K+` | **`1,144,571`** | **`426,198`** (**2.7× fewer total!**) |
| **Estimated Cloud Cost** | `$0.00` | `$0.00` | **`$0.85`** |

### Why Frontier Orchestration Won (Even Against a 64K Local Cap)
1. **Brute-Force 64K Helped Puzzles, Not Orchestration:** Giving `DeepSeek V4.1 Flash` a full 64K budget with zero timeouts lifted its puzzle score from `67 → 87/100` (`13/15` passed), proving the local model is genuinely strong on scoped puzzles. **However**, doubling `max_tokens` to 64K simply doubled its overthinking loop on open-ended frontend engineering (`2 × 65,536` pure reasoning tokens → `0` bytes of `index.html`) and burned **173.9K tokens** failing all 4 Phase-3 escalations on `L14` & `L15`.
2. **2.7× Fewer Active Tokens & 3.9× Faster:** Spending just **`50.8K` active Frontier tokens (`11.9%`)** on clean architecture, crisp level scoping, and a **1-line escalation fix** on `L07` (`#...G...#` → `####G####`) saved **`769.2K` local tokens**, ran **3.9× faster**, shipped a complete playable UI, and hit **100/100**.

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

# Example: vLLM / SGLang / DGX (with custom max_tokens & timeout)
export LOCAL_BASE_URL="http://localhost:8000/v1"
export LOCAL_MODEL="deepseek-v4.1-flash"
export LOCAL_THINKING_LEVEL="max"
export LOCAL_MAX_TOKENS="65536"
export LOCAL_TIMEOUT_SECONDS="2100"
```

Verify connectivity and exact token usage reporting:
```bash
python3 tools/local_worker.py ping
```

### 2. Run Track A — Local-Only Orchestrator (Zero Frontier Tokens)
Runs the exact same 3-phase pipeline (Phase 1: brief + `index.html`, Phase 2: parallel 15-level forge, Phase 3: local escalation) using **only your local model**. Pass `--max-tokens` (e.g. `32768` or `65536`) directly on the CLI:

```bash
python3 tools/local_orchestrator.py --reset --concurrency 5 --max-attempts 3 --max-tokens 65536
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
