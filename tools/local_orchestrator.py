#!/usr/bin/env python3
"""
PRISM VAULT — Fair Track A: Local-Only Orchestrator + Local Swarm

Executes the EXACT same 3-phase playbook as Track B (HYBRID_PLAYBOOK.md),
using the local model (deepseek-v4.1-flash, thinking_level=max, max_tokens=32768)
for EVERY role (0 Frontier tokens):
  Phase 1: Local Orchestrator designs runs/local-only/design_brief.json and
           builds runs/local-only/index.html from SPEC.md + tools/verifier.mjs.
  Phase 2: Parallel Local Level Forge (local_worker.py forge, concurrency=5,
           max_tokens=32768, max_attempts=3).
  Phase 3: Local Orchestrator Escalation — inspects verifier failures and
           attempts surgical fixes on any failing levels, then writes solutions.

Usage:
  python3 tools/local_orchestrator.py [--reset] [--concurrency 5] [--max-tokens 32768]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))

from local_worker import (  # noqa: E402
    call_local_chat,
    extract_json_object,
    load_config,
    now_iso,
    strip_thinking,
    verify_single_level,
)

RUN_NAME = "local-only"
RUN_DIR = ROOT_DIR / "runs" / RUN_NAME
VERIFIER_PATH = ROOT_DIR / "tools" / "verifier.mjs"
LOCAL_WORKER_PATH = ROOT_DIR / "tools" / "local_worker.py"


def extract_html(text: str) -> str:
    cleaned = strip_thinking(text)
    fences = re.findall(r"```(?:html)?\s*(<!doctype html.*?</html>)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fences:
        return fences[-1].strip()
    m = re.search(r"(<!doctype html.*?</html>)", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()
    fences_any = re.findall(r"```(?:html)?\s*(<html.*?</html>)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fences_any:
        return "<!doctype html>\n" + fences_any[-1].strip()
    raise ValueError("No valid HTML document found in model output")


def phase1_brief(spec_text: str, cfg: dict[str, Any], max_tokens: int) -> Path:
    print("\n=== PHASE 1A: Local Orchestrator designing 15-level design_brief.json ===", flush=True)
    messages = [
        {
            "role": "system",
            "content": (
                "You are the Game Director & Lead Architect for PRISM VAULT. "
                "Design a cohesive, creative 15-level Campaign Design Brief across 3 chapters "
                "matching SPEC.md. Output ONLY valid JSON inside ```json ... ```."
            ),
        },
        {
            "role": "user",
            "content": (
                "Read SPEC.md below and create design_brief.json with this exact structure:\n"
                '{\n  "game": "PRISM VAULT",\n  "chapters": [{"id":1,"name":"..."}, ...],\n'
                '  "levels": [{"id":1,"chapter":1,"title":"...","concept":"<2-sentence concrete puzzle design concept>"}, ... (all 15 levels)]\n}\n\n'
                "--- SPEC.md ---\n" + spec_text
            ),
        },
    ]

    brief_path = RUN_DIR / "design_brief.json"
    for attempt in range(1, 3):
        res = call_local_chat(
            messages,
            run_name=RUN_NAME,
            role="local-orchestrator-brief",
            cfg=cfg,
            max_tokens=max_tokens,
            meta={"phase": "1a-brief", "attempt": attempt},
        )
        print(
            f"  [Brief try {attempt}/2] tokens={res['usage']['total_tokens']} "
            f"(out={res['usage']['completion_tokens']}, reason={res['usage']['reasoning_tokens']}) "
            f"| {res['tok_per_sec']} tok/s | finish={res['finish_reason']}",
            flush=True,
        )
        try:
            brief_obj = extract_json_object(res["content"])
            if len(brief_obj.get("levels", [])) >= 15:
                brief_path.write_text(json.dumps(brief_obj, indent=2) + "\n", encoding="utf-8")
                print(f"  -> Saved {brief_path} ({len(brief_obj['levels'])} levels)", flush=True)
                return brief_path
        except Exception as exc:
            print(f"  -> Brief parse error: {exc}", flush=True)
        messages.append({"role": "assistant", "content": res["content"][:1000]})
        messages.append({"role": "user", "content": "Output ONLY the valid JSON object with all 15 levels inside ```json ... ```."})

    # Fallback minimal brief if model failed twice so Phase 2 can still run
    fallback = {
        "game": "PRISM VAULT",
        "levels": [{"id": i, "chapter": 1 if i <= 5 else (2 if i <= 10 else 3), "title": f"Vault {i}", "concept": f"Level {i} puzzle"} for i in range(1, 16)],
    }
    brief_path.write_text(json.dumps(fallback, indent=2) + "\n", encoding="utf-8")
    print("  -> Used fallback minimal brief after 2 parse failures", flush=True)
    return brief_path


def phase1_engine(spec_text: str, verifier_text: str, cfg: dict[str, Any], max_tokens: int) -> Path:
    print("\n=== PHASE 1B: Local Orchestrator building runs/local-only/index.html ===", flush=True)
    messages = [
        {
            "role": "system",
            "content": (
                "You are the Lead Frontend Game Engineer for PRISM VAULT. "
                "Build a complete, self-contained, polished single-file HTML5 Canvas game (`index.html`) "
                "that fetches `./levels.json` and matches EVERY deterministic rule in SPEC.md and verifier.mjs 1:1. "
                "Include: neon tactical Canvas visuals, smooth animations, laser beams, patrol drone vision indicators, "
                "keyboard controls (Arrows/WASD, Space wait, Z undo, R restart, H hint), Undo/Reset/Wait/Hint/Vault-Selector buttons, "
                "procedural Web Audio SFX with mute toggle, and a working 'Watch AI Solution' live replay button. "
                "Must fit cleanly inside a 580px-tall iframe as well as full screen. "
                "Output ONLY the complete HTML file inside ```html ... ```."
            ),
        },
        {
            "role": "user",
            "content": (
                "Build the complete `runs/local-only/index.html` matching SPEC.md and tools/verifier.mjs below.\n\n"
                "--- SPEC.md ---\n" + spec_text + "\n\n"
                "--- tools/verifier.mjs (reference rules) ---\n" + verifier_text[:18000]
            ),
        },
    ]

    html_path = RUN_DIR / "index.html"
    for attempt in range(1, 3):
        res = call_local_chat(
            messages,
            run_name=RUN_NAME,
            role="local-orchestrator-engine",
            cfg=cfg,
            max_tokens=max_tokens,
            meta={"phase": "1b-engine", "attempt": attempt},
        )
        print(
            f"  [Engine try {attempt}/2] tokens={res['usage']['total_tokens']} "
            f"(out={res['usage']['completion_tokens']}, reason={res['usage']['reasoning_tokens']}) "
            f"| {res['tok_per_sec']} tok/s | finish={res['finish_reason']}",
            flush=True,
        )
        try:
            html_code = extract_html(res["content"])
            html_path.write_text(html_code + "\n", encoding="utf-8")
            print(f"  -> Saved {html_path} ({len(html_code):,} bytes)", flush=True)
            return html_path
        except Exception as exc:
            print(f"  -> HTML extraction error: {exc}", flush=True)
        messages.append({"role": "assistant", "content": res["content"][:500]})
        messages.append({
            "role": "user",
            "content": "Keep your reasoning concise and output the COMPLETE `<!doctype html>...</html>` file inside ```html ... ```.",
        })

    return html_path


def phase2_forge(brief_path: Path, concurrency: int, max_attempts: int, max_tokens: int, timeout_seconds: int) -> Path:
    print("\n=== PHASE 2: Parallel Local Level Forge (15 levels) ===", flush=True)
    levels_path = RUN_DIR / "levels.json"
    cmd = [
        sys.executable,
        str(LOCAL_WORKER_PATH),
        "forge",
        "--run",
        RUN_NAME,
        "--brief",
        str(brief_path),
        "--out",
        str(levels_path),
        "--max-attempts",
        str(max_attempts),
        "--max-tokens",
        str(max_tokens),
        "--timeout",
        str(timeout_seconds),
        "--concurrency",
        str(concurrency),
    ]
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        print(f"  -> Forge exited with code {proc.returncode}", flush=True)
    return levels_path


def phase3_escalation(levels_path: Path, cfg: dict[str, Any], max_tokens: int) -> dict[str, Any] | None:
    print("\n=== PHASE 3: Local Orchestrator Curation & Escalation ===", flush=True)
    if not levels_path.exists():
        print("  -> levels.json missing, skipping escalation", flush=True)
        return None

    proc = subprocess.run(
        ["node", str(VERIFIER_PATH), str(levels_path), "--json"],
        capture_output=True,
        text=True,
        timeout=45,
    )
    if proc.returncode != 0:
        print(f"  -> Verifier error: {proc.stderr}", flush=True)
        return None

    report = json.loads(proc.stdout)
    failing = [r for r in report.get("levels", []) if not r.get("passed")]
    print(f"  -> Post-forge status: {report['passedCount']}/15 passed, {len(failing)} escalated to Local Orchestrator", flush=True)

    data = json.loads(levels_path.read_text(encoding="utf-8"))
    by_id = {int(l["id"]): l for l in data.get("levels", [])}

    for r in failing:
        lid = int(r["id"])
        cur_lvl = by_id.get(lid)
        if not cur_lvl:
            continue
        print(f"  -> Escalating L{lid:02d} (current score={r.get('score')}, failures={r.get('failures')})", flush=True)
        messages = [
            {
                "role": "system",
                "content": (
                    "You are the Lead Puzzle Architect reviewing an escalated level that failed deterministic verification. "
                    "Inspect the exact grid and failure diagnostics, diagnose the root cause (e.g. missing wall seal, "
                    "unreachable mirror, cheese shortcut, or broken drone path), and return ONLY the fixed level JSON inside ```json ... ```."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Fix Level {lid} (Chapter {r.get('chapter')}) so it scores 100/100.\n"
                    f"Target par window: {r.get('targetPar')}\n"
                    f"Failures:\n" + "\n".join(f"- {f}" for f in (r.get("failures") or [])) + "\n\n"
                    f"Current Level JSON:\n```json\n{json.dumps(cur_lvl, indent=2)}\n```\n"
                    "Return ONLY the fixed level JSON object inside ```json ... ```."
                ),
            },
        ]

        best_lvl = cur_lvl
        best_grade = r
        for attempt in range(1, 3):
            res = call_local_chat(
                messages,
                run_name=RUN_NAME,
                role="local-orchestrator-escalation",
                cfg=cfg,
                max_tokens=max_tokens,
                meta={"phase": "3-escalation", "level_id": lid, "attempt": attempt},
            )
            try:
                cand = extract_json_object(res["content"])
                cand["id"] = lid
                cand["chapter"] = cur_lvl.get("chapter", 1 if lid <= 5 else (2 if lid <= 10 else 3))
                cand.setdefault("emitters", [])
                cand.setdefault("drones", [])
                grade = verify_single_level(cand)
                print(
                    f"     [Esc L{lid:02d} try {attempt}/2] {'PASS' if grade.get('passed') else 'FAIL'} "
                    f"score={grade.get('score')} (par={grade.get('minMoves')}) | {res['usage']['total_tokens']} tok ({res['tok_per_sec']} tok/s)",
                    flush=True,
                )
                if grade.get("score", -1) > best_grade.get("score", -1) or (grade.get("passed") and not best_grade.get("passed")):
                    best_lvl = cand
                    best_grade = grade
                if grade.get("passed"):
                    break
                messages.append({"role": "assistant", "content": f"```json\n{json.dumps(cand, indent=2)}\n```"})
                messages.append({
                    "role": "user",
                    "content": "Still failing:\n" + "\n".join(f"- {f}" for f in (grade.get("failures") or [])) + "\nFix cleanly and return ONLY JSON.",
                })
            except Exception as exc:
                print(f"     [Esc L{lid:02d} try {attempt}/2] parse error: {exc}", flush=True)

        by_id[lid] = best_lvl

    data["levels"] = [by_id[k] for k in sorted(by_id.keys())]
    levels_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # Final verification + write solutions
    final_proc = subprocess.run(
        ["node", str(VERIFIER_PATH), str(levels_path), "--write-solutions", "--json"],
        capture_output=True,
        text=True,
        timeout=45,
    )
    if final_proc.returncode == 0:
        final_report = json.loads(final_proc.stdout)
        (RUN_DIR / "metrics" / "verify.json").write_text(json.dumps(final_report, indent=2) + "\n", encoding="utf-8")
        return final_report
    return None


def main() -> int:
    global RUN_NAME, RUN_DIR
    parser = argparse.ArgumentParser(description="Run Fair Local-Only Orchestrator + Local Swarm for PRISM VAULT")
    parser.add_argument("--run", default="local-only", help="Run directory name under runs/ (default: local-only)")
    parser.add_argument("--reset", action="store_true", help="Clean runs/<run>/ before starting")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--max-tokens", type=int, default=None, help="Max output+reasoning tokens per call (default: config.json)")
    parser.add_argument("--timeout", type=int, default=None, help="HTTP timeout in seconds per call (auto-scaled with max-tokens)")
    parser.add_argument("--thinking-level", "--reasoning-effort", dest="reasoning_effort", default=None, help="Override reasoning_effort (none, minimal, low, medium, high, xhigh, max, ultra)")
    parser.add_argument("--thinking-budget", type=int, default=None, help="Optional thinking_token_budget cap for vLLM")
    args = parser.parse_args()

    RUN_NAME = args.run
    RUN_DIR = ROOT_DIR / "runs" / RUN_NAME

    if args.reset and RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "metrics").mkdir(parents=True, exist_ok=True)

    cfg = load_config()
    if args.reasoning_effort is not None:
        cfg["local"]["reasoning_effort"] = args.reasoning_effort or None
        cfg["local"]["thinking_level"] = args.reasoning_effort or None
        os.environ["LOCAL_REASONING_EFFORT"] = args.reasoning_effort
        os.environ["LOCAL_THINKING_LEVEL"] = args.reasoning_effort
    if args.thinking_budget is not None:
        cfg["local"]["thinking_token_budget"] = args.thinking_budget
        os.environ["LOCAL_THINKING_BUDGET"] = str(args.thinking_budget)
    max_tokens = args.max_tokens or cfg["local"].get("max_tokens", 32768)
    timeout_seconds = args.timeout or max(cfg["local"].get("timeout_seconds", 600), max_tokens // 30)
    cfg["local"]["max_tokens"] = max_tokens
    cfg["local"]["timeout_seconds"] = timeout_seconds

    spec_text = (ROOT_DIR / "SPEC.md").read_text(encoding="utf-8")
    verifier_text = VERIFIER_PATH.read_text(encoding="utf-8")

    started_at = now_iso()
    t0 = time.perf_counter()
    print(
        f"Local-Only Orchestrator | model={cfg['local']['model']} | thinking={cfg['local'].get('thinking_level')} "
        f"| max_tokens={max_tokens} | timeout={timeout_seconds}s | concurrency={args.concurrency}",
        flush=True,
    )

    brief_path = phase1_brief(spec_text, cfg, max_tokens)
    t_brief = round(time.perf_counter() - t0, 1)

    t1 = time.perf_counter()
    html_path = phase1_engine(spec_text, verifier_text, cfg, max_tokens)
    t_engine = round(time.perf_counter() - t1, 1)

    t2 = time.perf_counter()
    levels_path = phase2_forge(brief_path, args.concurrency, args.max_attempts, max_tokens, timeout_seconds)
    t_forge = round(time.perf_counter() - t2, 1)

    t3 = time.perf_counter()
    final_report = phase3_escalation(levels_path, cfg, max_tokens)
    t_esc = round(time.perf_counter() - t3, 1)

    total_s = round(time.perf_counter() - t0, 1)
    meta = {
        "run": RUN_NAME,
        "mode": "local-orchestrator-3phase",
        "started_at": started_at,
        "finished_at": now_iso(),
        "elapsed_seconds": total_s,
        "phase_seconds": {
            "brief": t_brief,
            "engine": t_engine,
            "forge": t_forge,
            "escalation": t_esc,
        },
        "model": cfg["local"]["model"],
        "thinking_level": cfg["local"].get("thinking_level"),
        "max_tokens": max_tokens,
        "timeout_seconds": timeout_seconds,
        "has_html": html_path.exists(),
    }
    (RUN_DIR / "metrics" / "run_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    score = final_report["campaignScore"] if final_report else 0
    passed = final_report["passedCount"] if final_report else 0
    solvable = final_report["solvableCount"] if final_report else 0
    print(
        f"\n=== LOCAL-ONLY ORCHESTRATOR COMPLETE in {total_s}s ===\n"
        f"HTML: {'YES' if html_path.exists() else 'NO'} | Passed: {passed}/15 | Solvable: {solvable}/15 | Campaign Score: {score}/100",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
