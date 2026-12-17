#!/usr/bin/env python3
"""
PRISM VAULT — Fair Agentic Local-Only Runner

Gives the local model (deepseek-v4.1-flash on dgx1) a full multi-turn coding
agent loop (read_file, write_file, save_level, list_files, run_verifier, finish)
to build the entire game + all 15 verified levels inside runs/local-only/ with
ZERO frontier tokens, logging every turn's exact token usage.

Usage:
  python3 tools/local_agent_runner.py [--max-turns 35] [--max-minutes 12] [--reset]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))

from experiments import run_id  # noqa: E402
from metrics import cmd_report  # noqa: E402
from local_worker import call_local_chat, load_config, now_iso  # noqa: E402

RUN_NAME = "local-only"
RUN_DIR = ROOT_DIR / "runs" / RUN_NAME
VERIFIER_PATH = ROOT_DIR / "tools" / "verifier.mjs"

AGENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file. Allowed paths: 'SPEC.md', 'tools/verifier.mjs', or any relative path inside the current run directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative file path"},
                    "start_line": {"type": "integer", "description": "Optional 1-based start line"},
                    "end_line": {"type": "integer", "description": "Optional 1-based end line"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_level",
            "description": (
                "Save or update ONE level (id 1..15) inside levels.json and immediately "
                "run the deterministic verifier on that level. Prefer this over rewriting all 15 levels at once."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {
                        "type": "object",
                        "description": "Level object with id, chapter, title, hint, grid, emitters, drones",
                    }
                },
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write or overwrite a file inside the current run directory (e.g. 'index.html', 'game.js').",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside the current run directory"},
                    "content": {"type": "string", "description": "Full file content"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files currently inside the current run directory.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_verifier",
            "description": "Run the official deterministic verifier on levels.json (all levels or one level).",
            "parameters": {
                "type": "object",
                "properties": {
                    "level_id": {"type": "integer", "description": "Optional level ID 1..15 to check just one level"},
                    "write_solutions": {
                        "type": "boolean",
                        "description": "If true, writes verified optimal par and solution arrays back into levels.json",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Call when index.html and all 15 verified levels in levels.json are complete.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "Short summary of what was built"},
                },
                "required": ["summary"],
            },
        },
    },
]


def safe_resolve_read(rel_path: str) -> Path:
    if rel_path in ("SPEC.md", "tools/verifier.mjs"):
        return ROOT_DIR / rel_path
    clean = rel_path.removeprefix(f"runs/{RUN_NAME}/").lstrip("/")
    target = (RUN_DIR / clean).resolve()
    if not target.is_relative_to(RUN_DIR.resolve()):
        raise ValueError(f"Read path outside allowed scope: {rel_path}")
    return target


def safe_resolve_write(rel_path: str) -> Path:
    clean = rel_path.removeprefix(f"runs/{RUN_NAME}/").lstrip("/")
    if clean.startswith("metrics/"):
        raise ValueError("Cannot overwrite metrics/ directory")
    target = (RUN_DIR / clean).resolve()
    if not target.is_relative_to(RUN_DIR.resolve()):
        raise ValueError(f"Write path outside runs/{RUN_NAME}/: {rel_path}")
    return target


def upsert_level_and_verify(level_obj: dict[str, Any]) -> str:
    if not isinstance(level_obj, dict) or "id" not in level_obj:
        return "ERROR: level must be an object containing an integer 'id' (1..15)."
    lid = int(level_obj["id"])
    level_obj["id"] = lid
    level_obj.setdefault("chapter", 1 if lid <= 5 else (2 if lid <= 10 else 3))
    level_obj.setdefault("emitters", [])
    level_obj.setdefault("drones", [])

    levels_path = RUN_DIR / "levels.json"
    if levels_path.exists():
        try:
            data = json.loads(levels_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {"game": "PRISM VAULT", "version": 1, "levels": []}
    else:
        data = {"game": "PRISM VAULT", "version": 1, "levels": []}

    by_id = {int(level["id"]): level for level in data.get("levels", []) if isinstance(level, dict) and "id" in level}
    by_id[lid] = level_obj
    data["levels"] = [by_id[k] for k in sorted(by_id.keys())]
    levels_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    proc = subprocess.run(
        ["node", str(VERIFIER_PATH), str(levels_path), "--level", str(lid), "--write-solutions"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    out = (proc.stdout + "\n" + proc.stderr).strip()
    return f"Saved Level {lid} (total saved: {len(by_id)}/15).\n{out}"[:8000]


def execute_tool(name: str, args: dict[str, Any]) -> tuple[str, bool]:
    try:
        if name == "read_file":
            p = safe_resolve_read(args["path"])
            if not p.exists():
                return f"ERROR: File not found: {args['path']}", False
            lines = p.read_text(encoding="utf-8").splitlines()
            s = max(1, int(args.get("start_line") or 1))
            e = min(len(lines), int(args.get("end_line") or len(lines)))
            chunk = "\n".join(lines[s - 1 : e])
            if len(chunk) > 24000:
                chunk = chunk[:24000] + "\n... [truncated]"
            return chunk, False

        if name == "save_level":
            return upsert_level_and_verify(args.get("level")), False

        if name == "write_file":
            p = safe_resolve_write(args["path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(args["content"], encoding="utf-8")
            return f"OK: Wrote {len(args['content'])} bytes to runs/{RUN_NAME}/{p.relative_to(RUN_DIR)}", False

        if name == "list_files":
            if not RUN_DIR.exists():
                return "(empty)", False
            files = sorted(
                str(p.relative_to(RUN_DIR))
                for p in RUN_DIR.rglob("*")
                if p.is_file() and not str(p.relative_to(RUN_DIR)).startswith("metrics/")
            )
            return "\n".join(files) if files else "(no game files yet)", False

        if name == "run_verifier":
            levels_path = RUN_DIR / "levels.json"
            if not levels_path.exists():
                return f"ERROR: runs/{RUN_NAME}/levels.json does not exist yet.", False
            cmd = ["node", str(VERIFIER_PATH), str(levels_path)]
            if args.get("level_id") is not None:
                cmd += ["--level", str(int(args["level_id"]))]
            if args.get("write_solutions"):
                cmd.append("--write-solutions")
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            out = (proc.stdout + "\n" + proc.stderr).strip()
            return out[:16000], False

        if name == "finish":
            return f"FINISHED: {args.get('summary', '')}", True

        return f"ERROR: Unknown tool '{name}'", False
    except Exception as exc:
        return f"ERROR executing {name}: {exc}", False


def main() -> int:
    global RUN_NAME, RUN_DIR
    parser = argparse.ArgumentParser(description="Run Local-Only agentic coding loop for PRISM VAULT")
    parser.add_argument("--max-turns", type=int, default=35)
    parser.add_argument("--max-minutes", type=float, default=12.0, help="Wall-clock budget in minutes")
    parser.add_argument("--max-tokens", type=int, default=None, help="Max output+reasoning tokens per turn (default: config.json)")
    parser.add_argument("--timeout", type=int, default=None, help="HTTP timeout in seconds per call")
    parser.add_argument("--run", type=run_id, default="local-only")
    parser.add_argument("--reset", action="store_true", help="Clean runs/<run>/ before starting")
    args = parser.parse_args()

    RUN_NAME = args.run
    RUN_DIR = ROOT_DIR / "runs" / RUN_NAME
    if args.reset and RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "metrics").mkdir(parents=True, exist_ok=True)

    cfg = load_config()
    max_tokens = args.max_tokens or cfg["local"].get("max_tokens", 32768)
    if args.timeout:
        cfg["local"]["timeout_seconds"] = args.timeout
    spec_text = (ROOT_DIR / "SPEC.md").read_text(encoding="utf-8")

    system_prompt = (
        "You are an autonomous game engineer and puzzle designer working strictly locally. "
        f"Your mission is to build the complete PRISM VAULT browser game inside runs/{RUN_NAME}/ "
        "(index.html + levels.json with all 15 verified levels across 3 chapters) matching SPEC.md.\n\n"
        "IMPORTANT — Work incrementally so you never exhaust output tokens:\n"
        "1. Do NOT try to design all 15 levels in one turn. Use `save_level` to save and verify "
        "1-3 levels per turn (you can emit multiple `save_level` tool calls in one turn). Each call "
        "immediately runs the deterministic verifier and shows exact pass/fail diagnostics.\n"
        "2. Fix any failing levels using `save_level` until all 15 pass.\n"
        "3. Write a polished, self-contained, playable `index.html` using `write_file` (neon canvas, "
        "keyboard controls, Undo/Restart, Web Audio SFX, HUD, and 'Watch AI Solution' replay).\n"
        "4. Run `run_verifier(write_solutions=true)` and call `finish`.\n\n"
        "--- SPEC.md ---\n"
        + spec_text
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                f"Begin building PRISM VAULT inside runs/{RUN_NAME}/. "
                "Start right away by calling `save_level` for Levels 1-3 (you already have the full SPEC.md above)."
            ),
        },
    ]

    started_at = now_iso()
    t0 = time.perf_counter()
    deadline = t0 + args.max_minutes * 60.0
    done = False
    turns_used = 0
    stop_reason = "max_turns"

    print(
        f"Starting Local-Only Agent Runner ({cfg['local']['model']}, thinking_level={cfg['local'].get('thinking_level')}) "
        f"| max_turns={args.max_turns} | max_minutes={args.max_minutes}",
        flush=True,
    )

    for turn in range(1, args.max_turns + 1):
        if time.perf_counter() >= deadline:
            stop_reason = "wall_clock_cap"
            print(f"[Time cap reached after {args.max_minutes}m — stopping cleanly]", flush=True)
            break

        turns_used = turn
        try:
            res = call_local_chat(
                messages,
                run_name=RUN_NAME,
                role="local-agent",
                cfg=cfg,
                tools=AGENT_TOOLS,
                max_tokens=max_tokens,
                meta={"turn": turn},
            )
        except Exception as exc:
            print(f"[Turn {turn:02d}/{args.max_turns}] CALL ERROR: {exc}", flush=True)
            messages.append({
                "role": "user",
                "content": f"Previous API call failed ({exc}). Work in a smaller step: save 1 level via `save_level` or write `index.html`.",
            })
            continue

        usage = res["usage"]
        tool_calls = res["tool_calls"]
        finish_reason = res.get("finish_reason")
        print(
            f"[Turn {turn:02d}/{args.max_turns}] tools={len(tool_calls)} finish={finish_reason} "
            f"| tokens={usage['total_tokens']} (in={usage['prompt_tokens']} out={usage['completion_tokens']} "
            f"reason={usage['reasoning_tokens']}) | {res['tok_per_sec']} tok/s",
            flush=True,
        )

        assistant_msg: dict[str, Any] = {"role": "assistant", "content": res["content"] or ""}
        if tool_calls:
            assistant_msg["tool_calls"] = tool_calls
        messages.append(assistant_msg)

        if not tool_calls:
            if finish_reason == "length":
                messages.append({
                    "role": "user",
                    "content": (
                        "Your previous turn hit max_tokens during reasoning before emitting a tool call. "
                        "Think MUCH more concisely and take ONE small action now: call `save_level` for just ONE level, "
                        "or call `write_file` for `index.html`."
                    ),
                })
            else:
                messages.append({
                    "role": "user",
                    "content": (
                        "Continue using your tools (`save_level`, `write_file`, `run_verifier`, `finish`) to complete "
                        f"runs/{RUN_NAME}/levels.json (all 15 verified levels) and runs/{RUN_NAME}/index.html."
                    ),
                })
            continue

        for tc in tool_calls:
            fn = tc.get("function") or {}
            fn_name = fn.get("name", "")
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError as exc:
                parsed_args = {}
                result_str, is_done = f"ERROR: Invalid JSON arguments for {fn_name}: {exc}", False
            else:
                lbl = f"L{parsed_args['level'].get('id')}" if fn_name == "save_level" and isinstance(parsed_args.get("level"), dict) else list(parsed_args.keys())
                print(f"   -> {fn_name}({lbl})", flush=True)
                result_str, is_done = execute_tool(fn_name, parsed_args)

            messages.append({
                "role": "tool",
                "tool_call_id": tc.get("id", f"call_{turn}_{fn_name}"),
                "name": fn_name,
                "content": result_str,
            })
            if is_done:
                done = True
                stop_reason = "finished"

        if done:
            break

        # Keep conversation context compact while preserving system + recent history
        if len(messages) > 46:
            messages = messages[:2] + messages[-38:]

    elapsed_s = round(time.perf_counter() - t0, 1)
    levels_path = RUN_DIR / "levels.json"
    verify_out = None
    if levels_path.exists():
        proc = subprocess.run(
            ["node", str(VERIFIER_PATH), str(levels_path), "--write-solutions", "--json"],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if proc.returncode == 0:
            verify_out = json.loads(proc.stdout)
            (RUN_DIR / "metrics" / "verify.json").write_text(
                json.dumps(verify_out, indent=2) + "\n", encoding="utf-8"
            )

    meta = {
        "run": RUN_NAME,
        "started_at": started_at,
        "finished_at": now_iso(),
        "elapsed_seconds": elapsed_s,
        "turns_used": turns_used,
        "finished_cleanly": done,
        "stop_reason": stop_reason,
        "model": cfg["local"]["model"],
        "thinking_level": cfg["local"].get("thinking_level"),
    }
    (RUN_DIR / "metrics" / "run_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    score = verify_out["campaignScore"] if verify_out else 0
    passed = verify_out["passedCount"] if verify_out else 0
    solvable = verify_out["solvableCount"] if verify_out else 0
    print(
        f"\nLocal-Only run finished in {elapsed_s}s ({turns_used} turns, reason={stop_reason}) "
        f"| Passed: {passed}/15 | Solvable: {solvable}/15 | Campaign Score: {score}/100",
        flush=True,
    )
    return cmd_report()


if __name__ == "__main__":
    raise SystemExit(main())
