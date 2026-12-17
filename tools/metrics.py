#!/usr/bin/env python3
"""
PRISM VAULT — Unified Token Ledger, Frontier Adapters & Showdown Report

Tracks tokens separately for:
  - Local-Only run (100% local)
  - Hybrid run: Frontier tokens vs. Local tokens (with role & reasoning splits)

Subcommands:
  record-frontier  — Log Frontier coding-agent tokens (Antigravity / manual / custom).
  import-frontier  — Auto-import exact tokens from Claude Code or Codex session logs.
  report           — Verify runs, build the experiment dashboard and generate X cards.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .experiments import discover, group_runs, load_comparisons, run_id
    from .scorecards import generate_cards
else:
    from experiments import discover, group_runs, load_comparisons, run_id
    from scorecards import generate_cards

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
    costs = estimate_frontier_cost_breakdown(args.model, args.input_tokens, args.output_tokens, args.cached_tokens, cfg)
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
        **costs,
        "note": args.note or "",
    }
    path = append_event(args.run, event)
    print(f"Recorded Frontier usage -> {path}: {total:,} tokens (in={args.input_tokens:,}, out={args.output_tokens:,}, cached={args.cached_tokens:,}, est=${costs['cost_usd']:.4f})")
    return cmd_report()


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
            return cmd_report()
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
    costs = [e.get("cost_usd", 0.0) for e in events]
    cost_usd = None if None in costs else round(sum(map(float, costs)), 4)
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


def replay_summary(run_dir: Path, verify: dict | None) -> dict | None:
    """Only count browser wins at verifier par for the exact build tested."""
    path = run_dir / "metrics" / "replays.json"
    if not verify or not path.is_file():
        return None
    try:
        evidence = json.loads(path.read_text(encoding="utf-8"))
        for name in ("index.html", "levels.json"):
            if hashlib.sha256((run_dir / name).read_bytes()).hexdigest() != evidence["sha256"][name]:
                return None
        pars = {r["id"]: r["minMoves"] for r in verify["levels"] if r["solvable"]}
        tested = {r["id"]: r for r in evidence["results"] if r["id"] in pars}
        if not tested:
            return None
        passed = sum(r["completed"] is True and r["moves"] == pars[k] for k, r in tested.items())
        return {"passed": passed, "tested": len(tested)}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Skipping browser check in {path}: {exc}", file=sys.stderr)
        return None


def load_run_summary(run_name: str) -> dict[str, Any]:
    run_dir = ROOT_DIR / "runs" / run_name
    tokens_file = run_dir / "metrics" / "tokens.jsonl"
    events: list[dict[str, Any]] = []
    if tokens_file.exists():
        for line in tokens_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    event = json.loads(line)
                    if isinstance(event, dict):
                        events.append(event)
                except json.JSONDecodeError:
                    print(f"Skipping malformed row in {tokens_file}", file=sys.stderr)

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
        try:
            proc = subprocess.run(
                ["node", str(VERIFIER_PATH), str(levels_path), "--json"],
                capture_output=True, text=True, timeout=45, check=True,
            )
            verify = json.loads(proc.stdout)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            print(f"Could not verify {run_name}: {exc}", file=sys.stderr)
        else:
            (run_dir / "metrics").mkdir(parents=True, exist_ok=True)
            (run_dir / "metrics" / "verify.json").write_text(json.dumps(verify, indent=2) + "\n", encoding="utf-8")

    meta_path = run_dir / "metrics" / "run_meta.json"
    run_meta = {}
    if meta_path.is_file():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                run_meta = data
        except json.JSONDecodeError as exc:
            print(f"Skipping malformed metadata in {run_name}: {exc}", file=sys.stderr)
    effort = run_meta.get("reasoning_effort") or run_meta.get("thinking_level")
    if not effort:
        efforts = {e.get("reasoning_effort") or e.get("thinking_level") for e in local_events}
        effort = ", ".join(sorted(str(e) for e in efforts if e)) or None

    # Worker and orchestrator can be the same model and both can be frontier calls.
    # Break them out by actual role instead of inferring it from the billing tier.
    phases = []
    if run_meta.get("worker_model"):
        worker = [e for e in events if e.get("role") == "level-forge"]
        director = [e for e in events if e.get("role") != "level-forge"]
        for phase, rows in (("worker", worker), ("orchestrator", director)):
            usage = summarize_tier(rows)
            phases.append({
                "phase": phase,
                "model": run_meta[phase + "_model"],
                "effort": run_meta[phase + "_effort"],
                "calls": usage["calls"],
                "active_tokens": usage["active_tokens"],
                "output_tokens": usage["completion_tokens"],
                "reasoning_tokens": usage["reasoning_tokens"],
            })
        effort = " + ".join(dict.fromkeys(p["effort"] or "default" for p in phases))
        forge_file = run_dir / "metrics" / "forge.json"
        if forge_file.is_file():
            forge = json.loads(forge_file.read_text(encoding="utf-8"))
            run_meta["forge_passed"] = forge["passed"]
    costs = [local_sum["cost_usd"], frontier_sum["cost_usd"]]
    frontier_turns = []
    for idx, e in enumerate(frontier_events, start=1):
        u_in = max(0, int(e.get("prompt_tokens", 0)) - int(e.get("cached_tokens", 0)))
        c_rd = int(e.get("cached_tokens", 0))
        out = int(e.get("completion_tokens", 0))
        frontier_turns.append({
            "turn": int(e.get("turn") or idx),
            "action": str(e.get("action") or e.get("role") or "frontier-turn"),
            **({"effort": e["reasoning_effort"]} if e.get("reasoning_effort") else {}),
            "model": str(e.get("model") or "unknown"),
            "uncached_in": u_in,
            "cached_tokens": c_rd,
            "output_tokens": out,
            "active_tokens": u_in + out,
            "cost_input_usd": None if e.get("cost_usd") is None else round(float(e.get("cost_input_usd", 0.0)), 6),
            "cost_cached_usd": None if e.get("cost_usd") is None else round(float(e.get("cost_cached_usd", 0.0)), 6),
            "cost_output_usd": None if e.get("cost_usd") is None else round(float(e.get("cost_output_usd", 0.0)), 6),
            "cost_usd": None if e.get("cost_usd") is None else round(float(e.get("cost_usd", 0.0)), 6),
        })

    replays = replay_summary(run_dir, verify)
    return {
        "run": run_name,
        **({"replays": replays} if replays else {}),
        "has_game_html": (run_dir / "index.html").is_file() and (run_dir / "index.html").stat().st_size > 0,
        "has_usage": bool(local_events or frontier_events),
        **({"phases": phases} if phases else {}),
        "has_brief": (run_dir / "design_brief.json").is_file(),
        "reasoning_effort": effort,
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
            "total_cost_usd": None if None in costs else round(sum(costs), 4),
        },
        "frontier_turns": frontier_turns,
        "verify": verify,
    }


def compare_tracks(lo: dict, hy: dict) -> dict:
    lo_score = (lo["verify"] or {}).get("campaignScore")
    hy_score = (hy["verify"] or {}).get("campaignScore")
    return {
        "quality_delta": hy_score - lo_score if None not in (lo_score, hy_score) else None,
        "local_only_tokens": lo["tokens"]["total"],
        "local_only_active_tokens": lo["tokens"]["active_total"],
        "hybrid_total_tokens": hy["tokens"]["total"],
        "hybrid_active_tokens": hy["tokens"]["active_total"],
        "hybrid_frontier_tokens": hy["tokens"]["frontier"]["active_tokens"],
        "hybrid_local_tokens": hy["tokens"]["local"]["active_tokens"],
        "hybrid_frontier_share_pct": hy["tokens"]["active_frontier_share_pct"],
        "hybrid_leverage_ratio": hy["tokens"]["frontier_leverage_ratio"],
    }


def cmd_report(_args: argparse.Namespace | None = None) -> int:
    cfg = load_config()
    summaries = {name: load_run_summary(name) for name in discover(ROOT_DIR)}
    presets, default_key = group_runs(ROOT_DIR, summaries)
    brand = cfg.get("brand") or cfg.get("game", "PRISM HYBRID")
    game = cfg.get("game", "PRISM VAULT")
    REPORT_OUT.parent.mkdir(parents=True, exist_ok=True)

    for preset in presets.values():
        runs = preset["runs"]
        lo, hy = runs.get("local-only"), runs.get("hybrid")
        cap = (lo or {}).get("meta", {}).get("max_tokens")
        preset["local_cap_label"] = f"{cap / 1024:g}K" if cap else None
        preset["comparison"] = compare_tracks(lo, hy) if lo and hy else {}
        solo = lo or runs.get("frontier-only")
        if solo and hy and solo.get("phases") and hy.get("phases"):
            preset["runs"] = {solo["track"]: solo, **runs}
            if solo["verify"] and hy["verify"]:
                preset["comparison"]["quality_delta"] = hy["verify"]["campaignScore"] - solo["verify"]["campaignScore"]
            preset["comparison"]["baseline"] = solo["track"]

    comparisons = load_comparisons(ROOT_DIR, summaries)
    generate_cards(REPORT_OUT.parent, cfg.get("site_url", ""), brand, summaries, presets, comparisons)
    primary = presets.get(default_key, {"runs": {}, "comparison": {}})
    # Preserve the legacy top-level fields and store a shared baseline only once.
    baseline = primary["runs"].get("frontier-only")
    index = {}
    for key, preset in presets.items():
        entry = {
            "label": preset["label"],
            "local_cap_label": preset["local_cap_label"],
            "comparison": preset["comparison"],
            "card": preset["card"],
            "runs": preset["runs"].copy(),
        }
        if len(entry["runs"]) > 1 and baseline and entry["runs"].get("frontier-only") is baseline:
            del entry["runs"]["frontier-only"]
            entry["uses_default_frontier"] = True
        index[key] = entry

    report = {
        "generated_at": now_iso(),
        "brand": brand,
        "game": game,
        "default_preset": default_key,
        "pricing_usd_per_1m": cfg.get("frontier_pricing_usd_per_1m", {}),
        "local_config": {
            "base_url": cfg["local"]["base_url"],
            "model": cfg["local"]["model"],
            "reasoning_effort": cfg["local"].get("reasoning_effort") or cfg["local"].get("thinking_level"),
            "thinking_level": cfg["local"].get("reasoning_effort") or cfg["local"].get("thinking_level"),
        },
        "comparison": primary["comparison"],
        "runs": index[default_key]["runs"] if default_key else {},
        "frontier_only": baseline,
        "experiment_order": list(index),
        "presets": dict(sorted(index.items())),
        "comparisons": {
            key: {
                "label": comp["label"],
                "runs": [r["run"] for r in comp["runs"]],
                "highlight": comp.get("highlight"),
                "card": comp["card"],
            }
            for key, comp in comparisons.items()
        },
    }
    REPORT_OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"\n{brand} ({game}) — {len(presets)} experiments, {len(summaries)} runs (default: {default_key})")
    for key, preset in presets.items():
        print(f"\n[{key}] {preset['label']} · {preset['card']}")
        for run in preset["runs"].values():
            v, t = run["verify"], run["tokens"]
            quality = (f"{v['campaignScore']:>3}/100 | {v['passedCount']:>2}/15 passed | "
                       f"{v['solvableCount']:>2}/15 solvable | Avg par {v['avgPar']}") if v else "Unverified"
            print(f"  {run['run']} | {quality} | UI: {'YES' if run['has_game_html'] else 'NO'} | {run['card']}")
            if run["has_usage"]:
                cost = f"${t['total_cost_usd']:.4f}" if t["total_cost_usd"] is not None else "unpriced"
                print(f"    Active: {t['active_total']:,} | Local: {t['local']['active_tokens']:,} | "
                      f"Frontier: {t['frontier']['active_tokens']:,} | Est. cost: {cost}")
        delta = preset["comparison"].get("quality_delta")
        if delta is not None:
            print(f"  Hybrid delta: {delta:+d} pts")
    print(f"\nSaved report and X cards -> {REPORT_OUT.parent}\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PRISM VAULT Token Ledger & Showdown Reporter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record-frontier", help="Manually record Frontier coding-agent tokens")
    p_rec.add_argument("--run", type=run_id, default="hybrid")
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
    p_imp.add_argument("--run", type=run_id, default="hybrid")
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

    p_rep = sub.add_parser("report", help="Rebuild the report and static X cards for all runs and experiments")
    p_rep.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
