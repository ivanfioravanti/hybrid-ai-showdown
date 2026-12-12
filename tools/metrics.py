#!/usr/bin/env python3
"""
PRISM VAULT — Unified Token Ledger, Frontier Adapters & Showdown Report

Tracks tokens separately for:
  - Local-Only run (100% local)
  - Hybrid run: Frontier tokens vs. Local tokens (with role & reasoning splits)

Subcommands:
  record-frontier  — Log Frontier coding-agent tokens (Antigravity / manual / custom).
  import-frontier  — Auto-import exact tokens from Claude Code or Codex session logs.
  report           — Aggregate both runs, run verifier.mjs, print table, write compare/report.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"
VERIFIER_PATH = ROOT_DIR / "tools" / "verifier.mjs"
REPORT_OUT = ROOT_DIR / "compare" / "report.json"


def load_config() -> dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def estimate_frontier_cost_breakdown(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int,
    cfg: dict[str, Any],
) -> dict[str, float]:
    pricing = cfg.get("frontier_pricing_usd_per_1m", {})
    rates = pricing.get("default", {"input": 3.0, "output": 15.0, "cached": 0.30})
    m_low = (model or "").lower()
    for k, v in pricing.items():
        if k != "default" and k.lower() in m_low:
            rates = v
            break
    uncached_in = max(0, prompt_tokens - cached_tokens)
    cost_in = (uncached_in / 1_000_000.0) * rates["input"]
    cost_cached = (cached_tokens / 1_000_000.0) * rates.get("cached", rates["input"] * 0.25)
    cost_out = (completion_tokens / 1_000_000.0) * rates["output"]
    return {
        "cost_input_usd": round(cost_in, 6),
        "cost_cached_usd": round(cost_cached, 6),
        "cost_output_usd": round(cost_out, 6),
        "cost_usd": round(cost_in + cost_cached + cost_out, 6),
    }


def estimate_frontier_cost(model: str, prompt_tokens: int, completion_tokens: int, cached_tokens: int, cfg: dict[str, Any]) -> float:
    return estimate_frontier_cost_breakdown(model, prompt_tokens, completion_tokens, cached_tokens, cfg)["cost_usd"]


def append_event(run_name: str, event: dict[str, Any]) -> Path:
    metrics_dir = ROOT_DIR / "runs" / run_name / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    p = metrics_dir / "tokens.jsonl"
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return p


def cmd_record_frontier(args: argparse.Namespace) -> int:
    cfg = load_config()
    total = args.input_tokens + args.output_tokens
    cost = estimate_frontier_cost(args.model, args.input_tokens, args.output_tokens, args.cached_tokens, cfg)
    event = {
        "ts": now_iso(),
        "run": args.run,
        "tier": "frontier",
        "provider": args.agent,
        "model": args.model,
        "role": args.role,
        "calls": args.calls,
        "prompt_tokens": args.input_tokens,
        "completion_tokens": args.output_tokens,
        "reasoning_tokens": args.reasoning_tokens,
        "cached_tokens": args.cached_tokens,
        "total_tokens": total,
        "latency_ms": args.latency_ms,
        "tok_per_sec": 0,
        "cost_usd": cost,
        "note": args.note or "",
    }
    path = append_event(args.run, event)
    print(f"Recorded Frontier usage -> {path}: {total:,} tokens (in={args.input_tokens:,}, out={args.output_tokens:,}, cached={args.cached_tokens:,}, est=${cost:.4f})")
    return 0


def find_latest_file(patterns: list[str]) -> Path | None:
    candidates: list[Path] = []
    for pat in patterns:
        for hit in glob.glob(os.path.expanduser(pat), recursive=True):
            p = Path(hit)
            if p.is_file():
                candidates.append(p)
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def parse_claude_code_session(session_path: Path) -> dict[str, Any]:
    in_tok = out_tok = cache_read = cache_create = calls = 0
    model = "claude-sonnet-4"
    seen_ids: set[str] = set()
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(usage, dict):
            continue
        msg_id = msg.get("id") or obj.get("uuid")
        if msg_id and msg_id in seen_ids:
            continue
        if msg_id:
            seen_ids.add(msg_id)
        if msg.get("model"):
            model = msg["model"]
        in_tok += int(usage.get("input_tokens") or 0)
        out_tok += int(usage.get("output_tokens") or 0)
        cache_read += int(usage.get("cache_read_input_tokens") or 0)
        cache_create += int(usage.get("cache_creation_input_tokens") or 0)
        calls += 1
    return {
        "model": model,
        "calls": calls,
        "input_tokens": in_tok + cache_read + cache_create,
        "output_tokens": out_tok,
        "cached_tokens": cache_read,
        "reasoning_tokens": 0,
    }


def parse_codex_session(session_path: Path) -> dict[str, Any]:
    in_tok = out_tok = cached = reasoning = calls = 0
    model = "gpt-5"
    last_totals = None
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
        if isinstance(payload, dict) and payload.get("model"):
            model = payload["model"]
        # Codex emits token_count events with info.total_token_usage
        info = payload.get("info") if isinstance(payload, dict) else None
        if isinstance(info, dict) and isinstance(info.get("total_token_usage"), dict):
            last_totals = info["total_token_usage"]
            calls += 1
        elif isinstance(payload, dict) and isinstance(payload.get("usage"), dict):
            u = payload["usage"]
            in_tok += int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
            out_tok += int(u.get("output_tokens") or u.get("completion_tokens") or 0)
            cached += int(u.get("cached_input_tokens") or 0)
            reasoning += int(u.get("reasoning_output_tokens") or 0)
            calls += 1
    if last_totals:
        in_tok = int(last_totals.get("input_tokens") or 0)
        out_tok = int(last_totals.get("output_tokens") or 0)
        cached = int(last_totals.get("cached_input_tokens") or 0)
        reasoning = int(last_totals.get("reasoning_output_tokens") or 0)
    return {
        "model": model,
        "calls": max(1, calls),
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cached_tokens": cached,
        "reasoning_tokens": reasoning,
    }


def parse_antigravity_turns(
    session_path: Path,
    *,
    steps: set[int] | None = None,
    since_step: int | None = None,
    until_step: int | None = None,
) -> list[dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    idx = 0
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "output_tokens" not in obj:
            continue
        step_idx = obj.get("step_index")
        if steps is not None and step_idx not in steps:
            continue
        if since_step is not None and (step_idx is None or step_idx < since_step):
            continue
        if until_step is not None and (step_idx is None or step_idx > until_step):
            continue
        idx += 1
        u_in = int(obj.get("input_tokens") or 0)
        cached = int(obj.get("cache_read_tokens") or 0)
        out = int(obj.get("output_tokens") or 0)
        raw_tools = [str(tc.get("name", "")) for tc in (obj.get("tool_calls") or []) if isinstance(tc, dict)]
        action = ", ".join(raw_tools) if raw_tools else "final_response"
        turns.append({
            "turn": idx,
            "step_index": step_idx,
            "ts": obj.get("created_at") or now_iso(),
            "model": str(obj.get("model") or "gemini-4-neon"),
            "action": action,
            "uncached_input_tokens": u_in,
            "cached_tokens": cached,
            "input_tokens": u_in + cached,
            "output_tokens": out,
            "reasoning_tokens": 0,
        })
    return turns


def parse_antigravity_session(
    session_path: Path,
    *,
    steps: set[int] | None = None,
    since_step: int | None = None,
    until_step: int | None = None,
) -> dict[str, Any]:
    turns = parse_antigravity_turns(session_path, steps=steps, since_step=since_step, until_step=until_step)
    return {
        "model": turns[-1]["model"] if turns else "gemini-4-neon",
        "calls": len(turns),
        "input_tokens": sum(t["input_tokens"] for t in turns),
        "uncached_input_tokens": sum(t["uncached_input_tokens"] for t in turns),
        "output_tokens": sum(t["output_tokens"] for t in turns),
        "cached_tokens": sum(t["cached_tokens"] for t in turns),
        "reasoning_tokens": 0,
    }


def cmd_import_frontier(args: argparse.Namespace) -> int:
    session_path: Path | None = Path(args.session).expanduser() if args.session else None
    if args.latest and not session_path:
        if args.agent == "claude-code":
            session_path = find_latest_file(["~/.claude/projects/**/*.jsonl"])
        elif args.agent == "codex":
            session_path = find_latest_file(["~/.codex/sessions/**/*.jsonl"])
        elif args.agent == "antigravity":
            session_path = find_latest_file(["~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl"])
    if not session_path or not session_path.exists():
        print(f"Could not locate {args.agent} session file. Pass --session <path> explicitly.", file=sys.stderr)
        return 1

    if args.agent == "claude-code":
        parsed = parse_claude_code_session(session_path)
    elif args.agent == "codex":
        parsed = parse_codex_session(session_path)
    elif args.agent == "antigravity":
        step_set = {int(x.strip()) for x in args.steps.split(",") if x.strip()} if args.steps else None
        if args.per_turn:
            cfg = load_config()
            turns = parse_antigravity_turns(
                session_path,
                steps=step_set,
                since_step=args.since_step,
                until_step=args.until_step,
            )
            metrics_dir = ROOT_DIR / "runs" / args.run / "metrics"
            metrics_dir.mkdir(parents=True, exist_ok=True)
            log_path = metrics_dir / "tokens.jsonl"
            if args.replace_frontier and log_path.exists():
                kept = [
                    line for line in log_path.read_text(encoding="utf-8").splitlines()
                    if line.strip() and json.loads(line).get("tier") != "frontier"
                ]
                log_path.write_text(("\n".join(kept) + "\n") if kept else "", encoding="utf-8")
            tot_cost = 0.0
            tot_active = 0
            for t in turns:
                mdl = args.model or t["model"]
                cb = estimate_frontier_cost_breakdown(mdl, t["input_tokens"], t["output_tokens"], t["cached_tokens"], cfg)
                tot_cost += cb["cost_usd"]
                tot_active += t["uncached_input_tokens"] + t["output_tokens"]
                ev = {
                    "ts": t["ts"],
                    "run": args.run,
                    "tier": "frontier",
                    "provider": "antigravity",
                    "model": mdl,
                    "role": args.role or "frontier-orchestrator",
                    "turn": t["turn"],
                    "step_index": t["step_index"],
                    "action": t["action"],
                    "calls": 1,
                    "prompt_tokens": t["input_tokens"],
                    "completion_tokens": t["output_tokens"],
                    "reasoning_tokens": 0,
                    "cached_tokens": t["cached_tokens"],
                    "total_tokens": t["input_tokens"] + t["output_tokens"],
                    "latency_ms": 0,
                    "tok_per_sec": 0,
                    "cost_input_usd": cb["cost_input_usd"],
                    "cost_cached_usd": cb["cost_cached_usd"],
                    "cost_output_usd": cb["cost_output_usd"],
                    "cost_usd": cb["cost_usd"],
                    "note": args.note or "Imported per-turn from Antigravity transcript.jsonl",
                }
                append_event(args.run, ev)
            print(f"Recorded {len(turns)} per-turn Frontier rows -> {log_path} | active={tot_active:,} tok | est=${tot_cost:.4f}")
            return 0
        parsed = parse_antigravity_session(
            session_path,
            steps=step_set,
            since_step=args.since_step,
            until_step=args.until_step,
        )
    else:
        print(f"Unsupported import agent: {args.agent}", file=sys.stderr)
        return 1

    ns = argparse.Namespace(
        run=args.run,
        agent=args.agent,
        model=args.model or parsed["model"],
        role="frontier-orchestrator",
        calls=parsed["calls"],
        input_tokens=parsed["input_tokens"],
        output_tokens=parsed["output_tokens"],
        cached_tokens=parsed["cached_tokens"],
        reasoning_tokens=parsed["reasoning_tokens"],
        latency_ms=0,
        note=args.note or f"Imported from {session_path}",
    )
    return cmd_record_frontier(ns)


def summarize_tier(events: list[dict[str, Any]]) -> dict[str, Any]:
    calls = sum(int(e.get("calls", 1)) for e in events)
    prompt = sum(int(e.get("prompt_tokens", 0)) for e in events)
    completion = sum(int(e.get("completion_tokens", 0)) for e in events)
    reasoning = sum(int(e.get("reasoning_tokens", 0)) for e in events)
    cached = sum(int(e.get("cached_tokens", 0)) for e in events)
    total = sum(int(e.get("total_tokens", 0)) for e in events)
    latency_ms = sum(int(e.get("latency_ms", 0)) for e in events)
    cost_usd = round(sum(float(e.get("cost_usd", 0.0)) for e in events), 4)
    speeds = [float(e["tok_per_sec"]) for e in events if float(e.get("tok_per_sec", 0)) > 0]
    avg_tps = round(sum(speeds) / len(speeds), 1) if speeds else 0.0
    models = sorted({str(e.get("model", "unknown")) for e in events if e.get("model")})
    providers = sorted({str(e.get("provider", "")) for e in events if e.get("provider")})

    by_role: dict[str, dict[str, int]] = {}
    for e in events:
        r = str(e.get("role", "worker"))
        slot = by_role.setdefault(r, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0, "total_tokens": 0})
        slot["calls"] += int(e.get("calls", 1))
        slot["prompt_tokens"] += int(e.get("prompt_tokens", 0))
        slot["completion_tokens"] += int(e.get("completion_tokens", 0))
        slot["reasoning_tokens"] += int(e.get("reasoning_tokens", 0))
        slot["total_tokens"] += int(e.get("total_tokens", 0))

    return {
        "calls": calls,
        "prompt_tokens": prompt,
        "uncached_prompt_tokens": max(0, prompt - cached),
        "completion_tokens": completion,
        "reasoning_tokens": reasoning,
        "cached_tokens": cached,
        "active_tokens": max(0, prompt - cached) + completion,
        "total_tokens": total,
        "latency_ms": latency_ms,
        "avg_tok_per_sec": avg_tps,
        "cost_usd": cost_usd,
        "models": models,
        "providers": providers,
        "by_role": by_role,
    }


def load_run_summary(run_name: str) -> dict[str, Any]:
    run_dir = ROOT_DIR / "runs" / run_name
    tokens_file = run_dir / "metrics" / "tokens.jsonl"
    events: list[dict[str, Any]] = []
    if tokens_file.exists():
        for line in tokens_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    pass

    local_events = [e for e in events if e.get("tier") == "local"]
    frontier_events = [e for e in events if e.get("tier") == "frontier"]

    local_sum = summarize_tier(local_events)
    frontier_sum = summarize_tier(frontier_events)
    combined_tokens = local_sum["total_tokens"] + frontier_sum["total_tokens"]
    combined_active = local_sum["active_tokens"] + frontier_sum["active_tokens"]

    frontier_share_pct = round((frontier_sum["total_tokens"] / combined_tokens) * 100, 2) if combined_tokens else 0.0
    local_share_pct = round((local_sum["total_tokens"] / combined_tokens) * 100, 2) if combined_tokens else 0.0
    active_frontier_share_pct = round((frontier_sum["active_tokens"] / combined_active) * 100, 2) if combined_active else 0.0
    active_local_share_pct = round((local_sum["active_tokens"] / combined_active) * 100, 2) if combined_active else 0.0
    leverage = round(local_sum["active_tokens"] / frontier_sum["active_tokens"], 2) if frontier_sum["active_tokens"] else None
    output_leverage = round(local_sum["completion_tokens"] / frontier_sum["completion_tokens"], 2) if frontier_sum["completion_tokens"] else None

    # Verify levels.json if present
    levels_path = run_dir / "levels.json"
    verify = None
    if levels_path.exists():
        proc = subprocess.run(
            ["node", str(VERIFIER_PATH), str(levels_path), "--json"],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if proc.returncode == 0:
            verify = json.loads(proc.stdout)
            (run_dir / "metrics").mkdir(parents=True, exist_ok=True)
            (run_dir / "metrics" / "verify.json").write_text(json.dumps(verify, indent=2) + "\n", encoding="utf-8")

    meta_path = run_dir / "metrics" / "run_meta.json"
    run_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    frontier_turns = []
    for idx, e in enumerate(frontier_events, start=1):
        u_in = max(0, int(e.get("prompt_tokens", 0)) - int(e.get("cached_tokens", 0)))
        c_rd = int(e.get("cached_tokens", 0))
        out = int(e.get("completion_tokens", 0))
        frontier_turns.append({
            "turn": int(e.get("turn") or idx),
            "action": str(e.get("action") or e.get("role") or "frontier-turn"),
            "model": str(e.get("model") or "gemini-4-neon"),
            "uncached_in": u_in,
            "cached_tokens": c_rd,
            "output_tokens": out,
            "active_tokens": u_in + out,
            "cost_input_usd": round(float(e.get("cost_input_usd", 0.0)), 6),
            "cost_cached_usd": round(float(e.get("cost_cached_usd", 0.0)), 6),
            "cost_output_usd": round(float(e.get("cost_output_usd", 0.0)), 6),
            "cost_usd": round(float(e.get("cost_usd", 0.0)), 6),
        })

    return {
        "run": run_name,
        "has_game_html": (run_dir / "index.html").exists(),
        "has_levels_json": levels_path.exists(),
        "meta": run_meta,
        "tokens": {
            "total": combined_tokens,
            "active_total": combined_active,
            "local": local_sum,
            "frontier": frontier_sum,
            "local_share_pct": local_share_pct,
            "frontier_share_pct": frontier_share_pct,
            "active_local_share_pct": active_local_share_pct,
            "active_frontier_share_pct": active_frontier_share_pct,
            "frontier_leverage_ratio": leverage,
            "output_leverage_ratio": output_leverage,
            "total_cost_usd": round(local_sum["cost_usd"] + frontier_sum["cost_usd"], 4),
        },
        "frontier_turns": frontier_turns,
        "verify": verify,
    }


def build_preset(local_run: str, hybrid_run: str, label: str, local_cap_label: str) -> dict[str, Any]:
    lo = load_run_summary(local_run)
    hy = load_run_summary(hybrid_run)
    lo_score = (lo["verify"] or {}).get("campaignScore", 0)
    hy_score = (hy["verify"] or {}).get("campaignScore", 0)
    return {
        "label": label,
        "local_cap_label": local_cap_label,
        "comparison": {
            "quality_delta": hy_score - lo_score,
            "local_only_tokens": lo["tokens"]["total"],
            "local_only_active_tokens": lo["tokens"]["active_total"],
            "hybrid_total_tokens": hy["tokens"]["total"],
            "hybrid_active_tokens": hy["tokens"]["active_total"],
            "hybrid_frontier_tokens": hy["tokens"]["frontier"]["active_tokens"],
            "hybrid_local_tokens": hy["tokens"]["local"]["active_tokens"],
            "hybrid_frontier_share_pct": hy["tokens"]["active_frontier_share_pct"],
            "hybrid_leverage_ratio": hy["tokens"]["frontier_leverage_ratio"],
        },
        "runs": {
            "local-only": lo,
            "hybrid": hy,
        },
    }


def cmd_report(_args: argparse.Namespace) -> int:
    cfg = load_config()
    presets: dict[str, Any] = {}
    preset_defs = [
        ("high", "local-only-high", "hybrid-high", "reasoning_effort: high (Both Playable · 93 vs 100)", "64K"),
        ("low", "local-only-low", "hybrid-low", "reasoning_effort: low (Hybrid Sweet Spot · 92 vs 100)", "64K"),
        ("max", "local-only", "hybrid", "default / max (64K · 87 vs 100)", "64K"),
        ("none", "local-only-none", "hybrid-none", "reasoning_effort: none (No Thinking · 42 vs 41)", "32K"),
    ]
    for pkey, lo_run, hy_run, plabel, cap_lbl in preset_defs:
        lo_exists = (ROOT_DIR / "runs" / lo_run / "metrics" / "tokens.jsonl").exists()
        hy_exists = (ROOT_DIR / "runs" / hy_run / "metrics" / "tokens.jsonl").exists()
        if lo_exists or hy_exists or pkey == "max":
            presets[pkey] = build_preset(lo_run, hy_run, plabel, cap_lbl)

    default_key = "high" if "high" in presets else ("low" if "low" in presets else "max")
    primary = presets[default_key]

    frontier_only = None
    if (ROOT_DIR / "runs" / "frontier-only" / "metrics" / "tokens.jsonl").exists():
        frontier_only = load_run_summary("frontier-only")

    report = {
        "generated_at": now_iso(),
        "game": cfg.get("game", "PRISM VAULT"),
        "default_preset": default_key,
        "pricing_usd_per_1m": cfg.get("frontier_pricing_usd_per_1m", {}),
        "local_config": {
            "base_url": cfg["local"]["base_url"],
            "model": cfg["local"]["model"],
            "reasoning_effort": cfg["local"].get("reasoning_effort") or cfg["local"].get("thinking_level"),
            "thinking_level": cfg["local"].get("reasoning_effort") or cfg["local"].get("thinking_level"),
        },
        "comparison": primary["comparison"],
        "runs": primary["runs"],
        "frontier_only": frontier_only,
        "presets": presets,
    }

    REPORT_OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    # Pretty CLI summary
    print(f"\nPRISM VAULT — LOCAL-ONLY vs. HYBRID SHOWDOWN REPORT (default preset: {default_key})")
    for pkey, pdata in presets.items():
        print("=" * 76)
        print(f"PRESET [{pkey.upper()}] — {pdata['label']}")
        print("-" * 76)
        for label, r in [("LOCAL-ONLY", pdata["runs"]["local-only"]), ("HYBRID    ", pdata["runs"]["hybrid"])]:
            v = r["verify"] or {}
            t = r["tokens"]
            ui = "UI:YES" if r["has_game_html"] else "UI:NO "
            print(
                f"{label} | Score: {v.get('campaignScore', 0):>3}/100 | Passed: {v.get('passedCount', 0):>2}/15 "
                f"| Solvable: {v.get('solvableCount', 0):>2}/15 | AvgPar: {v.get('avgPar', 0):>4} | {ui}"
            )
            print(
                f"           | Active Tokens: {t['active_total']:>10,} "
                f"| Local: {t['local']['active_tokens']:>10,} active ({t['local']['total_tokens']:,} tot, reason={t['local']['reasoning_tokens']:,})"
            )
            if t["frontier"]["total_tokens"] > 0 or label.strip() == "HYBRID":
                print(
                    f"           | Frontier:      {t['frontier']['active_tokens']:>10,} active ({t['active_frontier_share_pct']:>5.1f}%) "
                    f"[uncached_in={t['frontier']['uncached_prompt_tokens']:,}, out={t['frontier']['completion_tokens']:,}, cache_read={t['frontier']['cached_tokens']:,}] "
                    f"| Est Cost: ${t['total_cost_usd']:.4f}"
                )
        lev = pdata["comparison"]["hybrid_leverage_ratio"]
        lev_str = f"{lev}x local active tokens per frontier token" if lev is not None else "n/a"
        print(f"Delta: {pdata['comparison']['quality_delta']:+d} pts | Leverage: {lev_str}")
    print("=" * 76)
    print(f"Saved report -> {REPORT_OUT}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PRISM VAULT Token Ledger & Showdown Reporter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record-frontier", help="Manually record Frontier coding-agent tokens")
    p_rec.add_argument("--run", default="hybrid")
    p_rec.add_argument("--agent", default="antigravity")
    p_rec.add_argument("--model", default="gemini-4-neon")
    p_rec.add_argument("--role", default="frontier-orchestrator")
    p_rec.add_argument("--calls", type=int, default=1)
    p_rec.add_argument("--input-tokens", type=int, required=True)
    p_rec.add_argument("--output-tokens", type=int, required=True)
    p_rec.add_argument("--cached-tokens", type=int, default=0)
    p_rec.add_argument("--reasoning-tokens", type=int, default=0)
    p_rec.add_argument("--latency-ms", type=int, default=0)
    p_rec.add_argument("--note", default="")
    p_rec.set_defaults(func=cmd_record_frontier)

    p_imp = sub.add_parser("import-frontier", help="Auto-import Frontier tokens from Antigravity, Claude Code, or Codex logs")
    p_imp.add_argument("--run", default="hybrid")
    p_imp.add_argument("--agent", choices=["antigravity", "claude-code", "codex"], required=True)
    p_imp.add_argument("--session", default=None)
    p_imp.add_argument("--latest", action="store_true")
    p_imp.add_argument("--model", default=None)
    p_imp.add_argument("--steps", default=None, help="Comma-separated step_index values (antigravity)")
    p_imp.add_argument("--since-step", type=int, default=None, help="Min step_index inclusive (antigravity)")
    p_imp.add_argument("--until-step", type=int, default=None, help="Max step_index inclusive (antigravity)")
    p_imp.add_argument("--per-turn", action="store_true", help="Record each Frontier turn separately with per-turn USD cost")
    p_imp.add_argument("--replace-frontier", action="store_true", help="Replace existing frontier rows before importing")
    p_imp.add_argument("--role", default="frontier-orchestrator")
    p_imp.add_argument("--note", default="")
    p_imp.set_defaults(func=cmd_import_frontier)

    p_rep = sub.add_parser("report", help="Generate compare/report.json and print showdown summary")
    p_rep.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
