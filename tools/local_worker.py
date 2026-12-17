#!/usr/bin/env python3
"""
PRISM VAULT — Portable Local Model Worker & Level Forge

Calls an OpenAI-compatible local inference server (e.g. dgx1 / vLLM / SGLang /
Ollama / LM Studio / mlx_lm.server) and logs exact token usage for every call
to runs/<run>/metrics/tokens.jsonl.

Subcommands:
  ping   — Verify server connectivity, thinking_level support, and usage fields.
  ask    — Send a single prompt to the local model and log tokens.
  forge  — Parallel Generate -> Verify -> Diagnose -> Mutate level factory.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

if __package__:
    from . import agy_worker, codex_worker
    from .experiments import run_id
else:
    import agy_worker
    import codex_worker
    from experiments import run_id

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.json"
VERIFIER_PATH = ROOT_DIR / "tools" / "verifier.mjs"
LOG_LOCK = threading.Lock()


def load_config() -> dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    lcfg = cfg.setdefault("local", {})
    if os.environ.get("PRISM_WORKER_BACKEND"):
        lcfg["backend"] = os.environ["PRISM_WORKER_BACKEND"]
    if os.environ.get("LOCAL_BASE_URL"):
        lcfg["base_url"] = os.environ["LOCAL_BASE_URL"]
    if os.environ.get("LOCAL_API_KEY"):
        lcfg["api_key"] = os.environ["LOCAL_API_KEY"]
    if os.environ.get("LOCAL_MODEL"):
        lcfg["model"] = os.environ["LOCAL_MODEL"]
    if os.environ.get("LOCAL_MAX_TOKENS"):
        lcfg["max_tokens"] = int(os.environ["LOCAL_MAX_TOKENS"])
    if os.environ.get("LOCAL_TIMEOUT_SECONDS"):
        lcfg["timeout_seconds"] = int(os.environ["LOCAL_TIMEOUT_SECONDS"])
    if os.environ.get("LOCAL_PROVIDER_LABEL"):
        lcfg["provider_label"] = os.environ["LOCAL_PROVIDER_LABEL"]
    if "LOCAL_THINKING_LEVEL" in os.environ:
        val = os.environ["LOCAL_THINKING_LEVEL"].strip()
        lcfg["reasoning_effort"] = val if val else None
        lcfg["thinking_level"] = val if val else None
    if "LOCAL_REASONING_EFFORT" in os.environ:
        val = os.environ["LOCAL_REASONING_EFFORT"].strip()
        lcfg["reasoning_effort"] = val if val else None
    if os.environ.get("LOCAL_THINKING_BUDGET"):
        lcfg["thinking_token_budget"] = int(os.environ["LOCAL_THINKING_BUDGET"])
    return cfg


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def log_token_event(run_name: str, event: dict[str, Any]) -> Path:
    metrics_dir = ROOT_DIR / "runs" / run_name / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    log_path = metrics_dir / "tokens.jsonl"
    line = json.dumps(event, ensure_ascii=False)
    with LOG_LOCK:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return log_path


def extract_usage(resp: dict[str, Any]) -> dict[str, int]:
    usage = resp.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))

    comp_details = usage.get("completion_tokens_details") or {}
    prompt_details = usage.get("prompt_tokens_details") or {}
    reasoning_tokens = int(
        comp_details.get("reasoning_tokens")
        or usage.get("reasoning_tokens")
        or 0
    )
    cached_tokens = int(
        prompt_details.get("cached_tokens")
        or usage.get("cached_tokens")
        or 0
    )
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "reasoning_tokens": reasoning_tokens,
        "cached_tokens": cached_tokens,
        "total_tokens": total_tokens,
    }


def call_local_chat(
    messages: list[dict[str, Any]],
    *,
    run_name: str,
    role: str,
    cfg: dict[str, Any] | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout_seconds: int | None = None,
    tools: list[dict[str, Any]] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_config()
    lcfg = cfg["local"]
    base_url = lcfg["base_url"].rstrip("/")
    backend = lcfg.get("backend")
    codex = backend == "codex"
    agy = backend == "agy"
    frontier_cli = codex or agy
    provider_label = "agy-cli" if agy else ("codex-cli" if codex else lcfg.get("provider_label") or base_url)
    url = f"{base_url}/chat/completions"

    payload: dict[str, Any] = {
        "model": lcfg["model"],
        "messages": messages,
        "temperature": temperature if temperature is not None else lcfg.get("temperature", 0.6),
    }
    resolved_max_tokens = max_tokens if max_tokens is not None else lcfg.get("max_tokens", 32768)
    if resolved_max_tokens and int(resolved_max_tokens) > 0:
        payload["max_tokens"] = int(resolved_max_tokens)
    reasoning_effort = lcfg.get("reasoning_effort") or lcfg.get("thinking_level")
    thinking_budget = lcfg.get("thinking_token_budget")
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    if thinking_budget:
        payload["thinking_token_budget"] = int(thinking_budget)
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {lcfg.get('api_key', 'not-needed')}",
    }

    timeout = timeout_seconds if timeout_seconds is not None else lcfg.get("timeout_seconds", 600)
    t0 = time.perf_counter()

    def _post(body: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    used_thinking_param = "reasoning_effort" if reasoning_effort else None
    if frontier_cli and tools:
        raise ValueError("CLI benchmark adapters only support single responses")
    try:
        if agy:
            raw_resp = agy_worker.complete(messages, lcfg["model"], reasoning_effort, timeout)
        elif codex:
            raw_resp = codex_worker.complete(messages, lcfg["model"], reasoning_effort, timeout)
        else:
            raw_resp = _post(payload)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        # Fallback if a server rejects reasoning_effort or thinking_token_budget
        if exc.code in (400, 422) and ("reasoning_effort" in payload or "thinking_token_budget" in payload):
            payload.pop("thinking_token_budget", None)
            if "reasoning_effort" in payload:
                payload.pop("reasoning_effort", None)
                payload["thinking_level"] = reasoning_effort
                used_thinking_param = "thinking_level"
            raw_resp = _post(payload)
        else:
            raise RuntimeError(f"Local LLM HTTP {exc.code}: {err_body}") from exc

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    usage = extract_usage(raw_resp)
    tok_per_sec = round(usage["completion_tokens"] / max(elapsed_ms / 1000.0, 0.001), 2)

    cost_fields: dict[str, Any] = {"cost_usd": 0.0}
    if codex:
        cost_fields = {"cost_usd": None}
    elif agy:
        pricing = cfg.get("frontier_pricing_usd_per_1m", {})
        rates = pricing.get("default", {"input": 3.0, "output": 15.0, "cached": 0.30})
        m_low = str(raw_resp.get("model") or lcfg["model"]).lower()
        for k, v in pricing.items():
            if k != "default" and k.lower() in m_low:
                rates = v
                break
        uncached_in = max(0, usage["prompt_tokens"] - usage["cached_tokens"])
        c_in = round((uncached_in / 1_000_000.0) * rates["input"], 6)
        c_cache = round((usage["cached_tokens"] / 1_000_000.0) * rates.get("cached", rates["input"] * 0.25), 6)
        c_out = round((usage["completion_tokens"] / 1_000_000.0) * rates["output"], 6)
        cost_fields = {
            "cost_input_usd": c_in,
            "cost_cached_usd": c_cache,
            "cost_output_usd": c_out,
            "cost_usd": round(c_in + c_cache + c_out, 6),
        }

    event: dict[str, Any] = {
        "ts": now_iso(),
        "run": run_name,
        "tier": "frontier" if frontier_cli else "local",
        "provider": provider_label,
        "model": raw_resp.get("model") or lcfg["model"],
        "thinking_level": reasoning_effort,
        "reasoning_effort": reasoning_effort,
        "thinking_token_budget": thinking_budget,
        "thinking_param": used_thinking_param,
        "role": role.removeprefix("local-") if frontier_cli else role,
        "prompt_tokens": usage["prompt_tokens"],
        "completion_tokens": usage["completion_tokens"],
        "reasoning_tokens": usage["reasoning_tokens"],
        "cached_tokens": usage["cached_tokens"],
        "total_tokens": usage["total_tokens"],
        "latency_ms": elapsed_ms,
        "tok_per_sec": tok_per_sec,
        **cost_fields,
    }
    if meta:
        event["meta"] = meta
    log_token_event(run_name, event)

    choice = (raw_resp.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    return {
        "content": message.get("content") or "",
        "reasoning_content": message.get("reasoning_content") or "",
        "tool_calls": message.get("tool_calls") or [],
        "finish_reason": choice.get("finish_reason"),
        "usage": usage,
        "latency_ms": elapsed_ms,
        "tok_per_sec": tok_per_sec,
        "raw": raw_resp,
    }


def strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = strip_thinking(text)
    # Try fenced code blocks first
    fences = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    for block in reversed(fences):
        try:
            return json.loads(block)
        except json.JSONDecodeError:
            continue
    # Fallback: find outermost braces
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise ValueError("No valid JSON object found in model output")


def verify_single_level(level_obj: dict[str, Any]) -> dict[str, Any]:
    payload = {"game": "PRISM VAULT", "version": 1, "levels": [level_obj]}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(payload, tf)
        tmp_path = tf.name
    try:
        proc = subprocess.run(
            ["node", str(VERIFIER_PATH), tmp_path, "--level", str(level_obj.get("id", 1)), "--json"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            return {
                "passed": False,
                "solvable": False,
                "score": 0,
                "failures": [f"Verifier error: {proc.stderr.strip() or proc.stdout.strip()}"],
            }
        report = json.loads(proc.stdout)
        return (report.get("levels") or [{}])[0]
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


LEVEL_RULES_SUMMARY = """
PRISM VAULT Level Schema & Exact Rules:
Return ONLY one JSON object (inside ```json ... ```) for the requested level:
{
  "id": <int>,
  "chapter": <1|2|3>,
  "title": "<short atmospheric title>",
  "hint": "<concise 1-sentence tactical hint>",
  "grid": ["#########", "#...#", ...],
  "emitters": [{"x": col, "y": row, "dir": "N"|"S"|"E"|"W"}],
  "drones": [{"path": [[x0,y0],[x1,y1],...], "mode": "pingpong"|"loop"}]
}

Grid constraints:
- Width 7..13, Height 5..11; every row same length; border usually '#'.
- Allowed chars ONLY:
  '.' floor, '#' wall, 'S' player start (exactly 1), 'E' exit (exactly 1),
  'K' data key (0..3, all must be collected before stepping on E),
  'B' pushable crate (0..4; blocks lasers & drones; depresses P; pushed through portals),
  'P' pressure plate (active when Player or Crate stands on it),
  'G' energy gate (passable ONLY when ALL 'P' plates depressed AND ALL 'R' receivers hit by laser),
  '/' or '\\' rotatable mirror (0..5; bumping into it flips '/' <-> '\\' in-place, taking 1 turn without moving; reflects laser 90 deg),
  'R' laser receiver (solid tile; activated when struck by a laser),
  '1' or '2' paired portals (each symbol appears 0 or 2 times; stepping or pushing crate onto one teleports to its twin).

Emitters:
- Placed on a '#' wall tile (x=col, y=row). Fires continuously in dir starting at adjacent tile.
- Beam stops at '#', 'B', closed 'G', and 'R' (lighting R). Standing on a beam kills the player!
- Player must NOT start inside a beam or drone vision.

Drones:
- path has >= 2 orthogonally adjacent tiles (none on '#', '/', '\\', 'R', or emitter).
- For mode "loop", last tile must be orthogonally adjacent to first tile.
- Advances 1 step after each player turn (stays put if next tile has Crate B or Closed Gate G).
- Kills player on same tile, swap, OR if player stands on the 1 tile directly ahead along drone's next path step (unless blocked by '#', 'B', or closed 'G').
- Player can press Wait ('W') for 1 turn.
""".strip()

CHAPTER_REQUIREMENTS = {
    1: "Chapter 1 (Spatial Vaults): Use Crates 'B', Pressure Plates 'P', Energy Gates 'G', and optional Keys 'K'. No emitters or drones needed. Optimal solution MUST push a crate onto a plate to open a gate.",
    2: "Chapter 2 (Optics & Portals): Use Laser Emitters, Rotatable Mirrors ('/' or '\\'), Receivers ('R'), and/or Portals ('1'/'2'), plus optional crates/gates/keys. Optimal solution MUST use laser optics (lighting a receiver or shielding with a crate) AND rotate a mirror or traverse a portal.",
    3: "Chapter 3 (Patrol Synthesis): Combine 1-2 Patrol Drones with Chapter 1/2 mechanics (crates/plates/gates/lasers/mirrors/portals). Optimal solution MUST actively navigate near (within 2 tiles) or block a drone with a crate AND use at least one Ch1/Ch2 mechanic.",
}

PAR_WINDOWS = {
    1: (5, 10), 2: (7, 13), 3: (9, 16), 4: (11, 20), 5: (13, 24),
    6: (7, 14), 7: (9, 17), 8: (11, 21), 9: (13, 25), 10: (15, 28),
    11: (9, 17), 12: (11, 21), 13: (13, 25), 14: (16, 30), 15: (18, 36),
}


def forge_single_level(
    level_id: int,
    brief_entry: dict[str, Any],
    *,
    run_name: str,
    max_attempts: int,
    max_tokens: int,
    cfg: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    chapter = 1 if level_id <= 5 else (2 if level_id <= 10 else 3)
    min_par, max_par = PAR_WINDOWS[level_id]
    theme = brief_entry.get("concept") or brief_entry.get("title") or f"Chapter {chapter} tactical puzzle #{level_id}"

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are an expert tactical puzzle designer for PRISM VAULT. "
                "Design clever, compact, mathematically solvable puzzles that cannot be cheesed by walking straight to the exit. "
                "Always trace the exact coordinates and step-by-step solution carefully before outputting JSON.\n\n"
                + LEVEL_RULES_SUMMARY
            ),
        },
        {
            "role": "user",
            "content": (
                f"Design Level {level_id} (Chapter {chapter}).\n"
                f"Creative brief: {theme}\n"
                f"Title suggestion: {brief_entry.get('title', f'Vault {level_id}')}\n"
                f"Chapter requirement: {CHAPTER_REQUIREMENTS[chapter]}\n"
                f"Target optimal par: between {min_par} and {max_par} moves.\n"
                f"Anti-cheese rules: optimal par must be >= Manhattan(S, E) + 2, and greedy/random bots must fail.\n"
                "Output ONLY the single valid JSON object inside a ```json block."
            ),
        },
    ]

    best_level: dict[str, Any] | None = None
    best_grade: dict[str, Any] = {"id": level_id, "passed": False, "solvable": False, "score": -1, "failures": ["No candidate produced"]}

    for attempt in range(1, max_attempts + 1):
        try:
            res = call_local_chat(
                messages,
                run_name=run_name,
                role="level-forge",
                cfg=cfg,
                max_tokens=max_tokens,
                meta={"level_id": level_id, "chapter": chapter, "attempt": attempt},
            )
            content = res["content"]
            candidate = extract_json_object(content)
            candidate["id"] = level_id
            candidate["chapter"] = chapter
            candidate.setdefault("emitters", [])
            candidate.setdefault("drones", [])
        except Exception as exc:
            err_msg = f"JSON extraction/call failed on attempt {attempt}: {exc}"
            print(f"  [L{level_id:02d} try {attempt}/{max_attempts}] parse error: {exc}", flush=True)
            messages.append({"role": "assistant", "content": content if "content" in locals() else ""})
            messages.append({"role": "user", "content": f"Error: {err_msg}. Return ONLY valid JSON for Level {level_id}."})
            continue

        grade = verify_single_level(candidate)
        score = grade.get("score", 0)
        passed = bool(grade.get("passed"))

        if score > best_grade.get("score", -1) or (passed and not best_grade.get("passed")):
            best_level = candidate
            best_grade = grade
            if grade.get("solvable") and grade.get("solution"):
                best_level["par"] = grade["minMoves"]
                best_level["solution"] = grade["solution"]

        status = "PASS" if passed else ("SOLV" if grade.get("solvable") else "FAIL")
        par_info = f"par={grade.get('minMoves')}" if grade.get("solvable") else "unsolvable"
        print(
            f"  [L{level_id:02d} try {attempt}/{max_attempts}] {status} score={score} ({par_info}) "
            f"| {res['usage']['total_tokens']} tok ({res['tok_per_sec']} tok/s)",
            flush=True,
        )

        if passed:
            break

        # Feed exact verifier diagnostics back to the local model for targeted mutation
        diag_lines = []
        for f_err in grade.get("failures") or []:
            diag_lines.append(f"- FAILURE: {f_err}")
        for w_msg in grade.get("warnings") or []:
            diag_lines.append(f"- WARNING: {w_msg}")
        if grade.get("solvable"):
            diag_lines.append(
                f"- Current optimal par={grade.get('minMoves')} (target {min_par}..{max_par}), "
                f"directDist={grade.get('directDist')}, botWinRate={grade.get('botWinRate', 0)*100:.0f}%, "
                f"stats={json.dumps(grade.get('stats', {}))}"
            )

        # Keep context compact across retries: retain system + initial brief + latest candidate + feedback
        messages = messages[:2] + [
            {"role": "assistant", "content": f"```json\n{json.dumps(candidate, indent=2)}\n```"},
            {
                "role": "user",
                "content": (
                    f"The deterministic verifier rejected Level {level_id} (score {score}/100):\n"
                    + "\n".join(diag_lines)
                    + "\n\nFix EVERY failure above by redesigning or mutating the grid/emitters/drones. "
                    f"Target optimal par {min_par}..{max_par}. Output ONLY the corrected JSON inside ```json."
                ),
            },
        ]

    return best_level, best_grade


def cmd_ping(args: argparse.Namespace) -> int:
    cfg = load_config()
    lcfg = cfg["local"]
    base_url = lcfg["base_url"].rstrip("/")
    print(f"Checking models endpoint: {base_url}/models")
    try:
        req = urllib.request.Request(
            f"{base_url}/models",
            headers={"Authorization": f"Bearer {lcfg.get('api_key', 'not-needed')}"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            models = json.loads(resp.read().decode("utf-8"))
        ids = [m.get("id") for m in models.get("data", [])]
        print(f"Available models: {ids}")
    except Exception as exc:
        print(f"Failed to query /models: {exc}", file=sys.stderr)
        return 1

    print(f"Sending test chat completion to {lcfg['model']} (thinking_level={lcfg.get('thinking_level')})...")
    res = call_local_chat(
        [{"role": "user", "content": "Reply with exactly: PRISM_OK"}],
        run_name=args.run,
        role="ping",
        cfg=cfg,
        max_tokens=256,
    )
    print(f"Response: {res['content']!r}")
    print(f"Usage: {res['usage']} | Latency: {res['latency_ms']} ms | Speed: {res['tok_per_sec']} tok/s")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    cfg = load_config()
    prompt = args.prompt
    if args.file:
        file_content = Path(args.file).read_text(encoding="utf-8")
        prompt = f"{prompt}\n\n--- FILE: {args.file} ---\n{file_content}"
    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    messages.append({"role": "user", "content": prompt})

    res = call_local_chat(
        messages,
        run_name=args.run,
        role=args.role,
        cfg=cfg,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        timeout_seconds=args.timeout,
    )
    out = strip_thinking(res["content"])
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out, encoding="utf-8")
    else:
        print(out)
    print(
        f"[local_worker] role={args.role} tokens={res['usage']['total_tokens']} "
        f"(in={res['usage']['prompt_tokens']} out={res['usage']['completion_tokens']} "
        f"reason={res['usage']['reasoning_tokens']}) {res['tok_per_sec']} tok/s",
        file=sys.stderr,
    )
    return 0


def cmd_forge(args: argparse.Namespace) -> int:
    cfg = load_config()
    brief_map: dict[int, dict[str, Any]] = {}
    if args.brief and Path(args.brief).exists():
        raw_brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
        for item in raw_brief.get("levels", []):
            brief_map[int(item["id"])] = item

    if args.levels:
        target_ids = [int(x.strip()) for x in args.levels.split(",") if x.strip()]
    else:
        target_ids = list(range(1, 16))

    out_path = Path(args.out) if args.out else ROOT_DIR / "runs" / args.run / "levels.json"
    existing_levels: dict[int, dict[str, Any]] = {}
    if out_path.exists():
        try:
            old_data = json.loads(out_path.read_text(encoding="utf-8"))
            for lvl in old_data.get("levels", []):
                existing_levels[int(lvl["id"])] = lvl
        except Exception:
            pass

    concurrency = args.concurrency or cfg["local"].get("max_concurrency", 4)
    max_tokens = cfg["local"].get("max_tokens", 32768) if args.max_tokens is None else args.max_tokens
    if args.timeout:
        cfg["local"]["timeout_seconds"] = args.timeout
    cap_label = "CLI default" if cfg["local"].get("backend") in ("codex", "agy") else ("unlimited" if max_tokens <= 0 else max_tokens)
    print(
        f"Starting Level Forge ({cfg['local']['model']}, reasoning_effort={cfg['local'].get('reasoning_effort') or cfg['local'].get('thinking_level')}, "
        f"max_tokens={cap_label}) "
        f"for levels {target_ids} | max_attempts={args.max_attempts} | concurrency={concurrency}",
        flush=True,
    )

    t0 = time.perf_counter()
    results: dict[int, tuple[dict[str, Any] | None, dict[str, Any]]] = {}

    def flush_levels() -> None:
        merged = [existing_levels[k] for k in sorted(existing_levels.keys())]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps({"game": "PRISM VAULT", "version": 1, "levels": merged}, indent=2) + "\n",
            encoding="utf-8",
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        future_map = {
            pool.submit(
                forge_single_level,
                lid,
                brief_map.get(lid, {}),
                run_name=args.run,
                max_attempts=args.max_attempts,
                max_tokens=max_tokens,
                cfg=cfg,
            ): lid
            for lid in target_ids
        }
        for fut in concurrent.futures.as_completed(future_map):
            lid = future_map[fut]
            lvl, grade = fut.result()
            results[lid] = (lvl, grade)
            if lvl is not None:
                existing_levels[lid] = lvl
                flush_levels()

    flush_levels()

    elapsed = time.perf_counter() - t0
    passed = sum(1 for _, g in results.values() if g.get("passed"))
    solvable = sum(1 for _, g in results.values() if g.get("solvable"))
    # Retain worker results separately from the orchestrator's later repairs.
    if not args.levels and out_path.resolve() == (ROOT_DIR / "runs" / args.run / "levels.json").resolve():
        summary = {
            "passed": passed,
            "solvable": solvable,
            "elapsed_seconds": round(elapsed, 1),
            "levels": [
                {"id": lid, "score": grade.get("score"), "passed": bool(grade.get("passed")),
                 "failures": grade.get("failures", [])}
                for lid, (_, grade) in sorted(results.items())
            ],
        }
        path = out_path.parent / "metrics" / "forge.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"\nForge complete in {elapsed:.1f}s -> {out_path} "
        f"| Passed: {passed}/{len(target_ids)} | Solvable: {solvable}/{len(target_ids)}",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PRISM VAULT Local Model Worker")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ping = sub.add_parser("ping", help="Test local endpoint and token reporting")
    p_ping.add_argument("--run", type=run_id, default="ping-test")
    p_ping.set_defaults(func=cmd_ping)

    p_ask = sub.add_parser("ask", help="Run a single prompt against the local model")
    p_ask.add_argument("--run", type=run_id, required=True, help="Run name (e.g. hybrid)")
    p_ask.add_argument("--role", default="worker", help="Role label for token ledger")
    p_ask.add_argument("--system", default=None)
    p_ask.add_argument("--prompt", required=True)
    p_ask.add_argument("--file", default=None)
    p_ask.add_argument("--out", default=None)
    p_ask.add_argument("--temperature", type=float, default=None)
    p_ask.add_argument("--max-tokens", type=int, default=None, help="Override max_tokens for this call")
    p_ask.add_argument("--timeout", type=int, default=None, help="HTTP timeout in seconds")
    p_ask.set_defaults(func=cmd_ask)

    p_forge = sub.add_parser("forge", help="Generate, verify, and mutate levels in parallel locally")
    p_forge.add_argument("--run", type=run_id, default="hybrid")
    p_forge.add_argument("--brief", default=None, help="Path to design_brief.json")
    p_forge.add_argument("--out", help="Defaults to runs/<run>/levels.json")
    p_forge.add_argument("--levels", default=None, help="Comma-separated level IDs (default 1..15)")
    p_forge.add_argument("--max-attempts", type=int, default=6)
    p_forge.add_argument("--max-tokens", type=int, default=None, help="Max output+reasoning tokens per call (default: config.json)")
    p_forge.add_argument("--timeout", type=int, default=None, help="HTTP timeout in seconds per call")
    p_forge.add_argument("--concurrency", type=int, default=None)
    p_forge.set_defaults(func=cmd_forge)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
