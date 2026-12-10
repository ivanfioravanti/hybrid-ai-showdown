# PRISM VAULT — Local-Only vs. Hybrid AI Showdown

![PRISM VAULT Local-Only vs. Hybrid AI Scorecard](compare/prism-vault-x-card.png)

> **Thesis:** Frontier judgment (architecture, scoping, surgical escalation) × Local compute abundance (parallel search & deterministic verification) beats either alone — and in this benchmark, **Hybrid AI actually used *fewer* total active tokens and finished 2.9× faster than Local-Only.**

This repository is a **portable, zero-dependency benchmark & playable showcase** comparing:
- **Track A (`runs/local-only/`):** A local model acting as **both Orchestrator and Worker Swarm** (`0` Frontier tokens) using the exact same 3-phase pipeline.
- **Track B (`runs/hybrid/`):** Any frontier coding agent (**Antigravity**, **Claude Code**, **Codex**, etc.) orchestrating the **exact same local model** for high-volume parallel level generation, BFS verification, and iterative repair.

Every single LLM call is metered to JSONL with **separate Local vs. Frontier token accounting** (`uncached_input`, `output`, `reasoning`, `cache_read`, `tok/s`, and estimated cloud cost) and graded objectively by the shared deterministic BFS solver & 50-bot anti-cheese verifier (`tools/verifier.mjs`).

---

## Reference Run Results (`DeepSeek V4.1 Flash`, `thinking_level=max` on DGX)

| Metric | Track A: **Local-Only Orchestrator** (`32K` cap) | Track B: **Hybrid** *(Gemini 4 Neon + Local)* |
| :--- | :---: | :---: |
| **Campaign Score** | **67 / 100** | **100 / 100 (`+33 pts`)** |
| **Verified Levels Passed** | **11 / 15** *(Ch1–2 + L11; L12–15 timed out)* | **15 / 15** *(14/15 local + 1-line Frontier fix on L07)* |
| **Playable Game UI (`index.html`)** | Failed *(2 × 32K thinking loops, 0 bytes HTML)* | **Complete** *(neon Canvas, Web Audio SFX, AI Replay)* |
| **Wall-Clock Time** | **83m 43s** (`5,023s`) | **~29m** (`1,686s` forge + ~1m Frontier) — **2.9× faster** |
| **Local Tokens (Logged)** | **`478,542`** *(+11 timed-out 600s calls ≈ 275K+)* | **`387,935`** (`in 20.4K` / `out 367.5K` / `reason 364.8K`) |
| **Frontier Tokens (Active)** | `0` | **`50,807`** (`uncached_in 30.2K` / `out 20.6K` + `753.1K` cache) |
| **Combined Active Tokens** | **`478,542+`** | **`438,742`** *(**88.1% Local / 11.9% Frontier**)* |
| **Estimated Cloud Cost** | `$0.00` | **`$0.85`** |

### Why Frontier Orchestration Won
1. **Scoping Intelligence:** Local-Only wasn't weak — it cleared **11/15 levels at 100/100** (including repairing L10 & L11 on Try 1 in Phase 3!). Where it broke down was over-scoping Chapters 2 & 3 in `runs/local-only/design_brief.json` (*e.g., asking for 3 drones + 2 emitters + mirrors + portals + crates + plates + keys all in Level 15*), trapping its own workers in 600s timeout spirals. Under Neon's crisp 3-mechanic brief, the **exact same local model nailed Level 15 at 100/100 on Try 1 (`par=23`)**.
2. **Surgical Escalation:** The local swarm forged **14 / 15** levels to `100/100` at `$0.00`. Only `L07` escalated (`75/100`, gate had open floor on both sides allowing 44% greedy-bot cheese). Frontier fixed it with a single line (`#...G...#` → `####G####`), bringing the campaign to **15/15 (100/100)**.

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
