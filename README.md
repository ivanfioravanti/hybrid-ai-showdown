# PRISM VAULT — Local-Only vs. Hybrid AI Showdown

![PRISM VAULT Local-Only vs. Hybrid AI Scorecard](compare/prism-vault-x-card.png)

> **Thesis:** Frontier judgment (architecture, scoping, surgical escalation) × Local compute abundance (parallel search & deterministic verification) beats either alone — and in this benchmark, **Hybrid AI actually used *fewer* total active tokens and finished 2.9× faster than Local-Only.**

This repository is a **portable, zero-dependency benchmark & playable showcase** comparing:
- **Track A (`runs/local-only/`):** A local model acting as **both Orchestrator and Worker Swarm** (`0` Frontier tokens) using the exact same 3-phase pipeline.
- **Track B (`runs/hybrid/`):** Any frontier coding agent (**Antigravity**, **Claude Code**, **Codex**, etc.) orchestrating the **exact same local model** for high-volume parallel level generation, BFS verification, and iterative repair.

Every single LLM call is metered to JSONL with **separate Local vs. Frontier token accounting** (`uncached_input`, `output`, `reasoning`, `cache_read`, `tok/s`, and estimated cloud cost) and graded objectively by the shared deterministic BFS solver & 50-bot anti-cheese verifier (`tools/verifier.mjs`).

---

## Reference Run Results (`DeepSeek V4.1 Flash` on DGX)

We tested Local-Only vs. Hybrid across **both** default/`max` reasoning and **`reasoning_effort: "high"`** (passing vLLM's native `reasoning_effort` parameter) using the exact same 3-phase orchestrator + parallel forge harness:

| Metric | Local-Only (`max`/default, 64K) | **Local-Only (`high`, 64K)** | Hybrid (`max`/default, 24K) | **Hybrid (`high`, 24K)** |
| :--- | :---: | :---: | :---: | :---: |
| **Campaign Score** | 87 / 100 | **93 / 100** | 100 / 100 | **100 / 100** |
| **Verified Levels Passed** | 13 / 15 | **14 / 15** *(L15 missing)* | 15 / 15 | **15 / 15** *(L15 par=30 on Try 1!)* |
| **Chapter Par Ramp** | 12.8 → 15.2 → 14.2 | 14.2 → 16.0 → 18.3 | 12.6 → 14.2 → 17.8 | **12.8 → 15.4 → 19.0** *(avg `15.7`)* |
| **Playable UI (`index.html`)** | 0 bytes *(2×64K loop)* | **YES (57.9 KB, Try 1!)** | YES (Try 1) | **YES (Try 1)** |
| **Wall-Clock Time** | 1h 53m 34s | **1h 13m 43s** | ~29m | **~29m (`2.5×` faster than Local `high`)** |
| **Active Local Tokens** | `1,144,571` | **`848,009`** | `375,391` | **`361,362`** *(saved **486.6K** local tok!)* |
| **Active Frontier Tokens** | `0` | `0` | `50,807` *(11.9%)* | **`59,705`** *(14.2%)* |
| **Combined Active Tokens** | `1,144,571` | **`848,009`** | `426,198` (`2.7×` less) | **`421,067`** (**`2.0×` fewer total!**) |

### Key Takeaways
1. **The vLLM `reasoning_effort` Discovery:** vLLM's OpenAI schema uses `"reasoning_effort"` (not `"thinking_level"`). Switching to native `"reasoning_effort": "high"` cured DeepSeek's 64K overthinking loop on `index.html` — unlocking a crisp, playable **57.9 KB Canvas game** (`runs/local-only-high/index.html`) and lifting Local-Only to **93/100 (14/15 PASS)**!
2. **Hybrid Still Wins Every Axis — Now with Both Games Playable Side-by-Side:** Even against Local-Only's strongest `93/100` run, **Hybrid (`high`)** still reached **100/100** (including a **30-move `L15` finale** forged locally on Try 1), finished **2.5× faster** (`29m` vs `1h 13m`), and used **2.0× fewer total active tokens** (`421.1K` vs `848.0K`).
3. **Toggle Both Experiments Live:** Open [the live GitHub Pages dashboard](https://ivanfioravanti.github.io/hybrid-ai-showdown/) and switch between **`reasoning_effort: high (Both Playable)`** and **`default / max (64K)`** right in the top bar!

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
