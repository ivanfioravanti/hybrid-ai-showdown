"""Run an isolated, metered Antigravity (`agy`) CLI completion for the PRISM HYBRID harness."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile

EFFORT_SUFFIXES = ("-none", "-low", "-medium", "-high", "-xhigh", "-max")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]|\r")


def list_models(timeout: int = 15) -> list[dict[str, str]]:
    """Return available models reported by `agy models`."""
    proc = subprocess.run(["agy", "models"], capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        return []
    cleaned = ANSI_RE.sub("\n", proc.stdout)
    models: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in cleaned.splitlines():
        line = line.strip()
        if not line or line.startswith("Fetching") or line.startswith("Error"):
            continue
        m = re.match(r"^([a-z0-9][a-z0-9._-]+)(?:\t+|\s{2,})(.+)$", line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            models.append({"id": m.group(1), "label": m.group(2).strip()})
    return models


def complete(messages: list[dict], model: str, effort: str | None, timeout: int) -> dict:
    """Use a fresh temp directory for each call. Never expose other runs."""
    prompt = (
        "Single-response benchmark. Do not use any tools, read files or edit the workspace. "
        "The full input is below. Return only the requested artifact, with no commentary.\n\n"
        + "\n\n".join(f"{m['role'].upper()}\n{m['content']}" for m in messages)
    )
    cmd = [
        "agy",
        "--output-format", "json",
        "--disable-slash-commands",
        "--sandbox",
        "--model", model,
    ]
    if effort and not any(model.endswith(suf) for suf in EFFORT_SUFFIXES):
        cmd.extend(["--effort", effort])
    if timeout:
        cmd.extend(["--print-timeout", f"{int(timeout)}s"])
    cmd.extend(["--print", prompt])

    with tempfile.TemporaryDirectory(prefix="prism-agy-") as work:
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=timeout + 30)

    payload = None
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                payload = json.loads(line)
                break
            except json.JSONDecodeError:
                continue

    if proc.returncode != 0 or not isinstance(payload, dict) or payload.get("status") not in ("SUCCESS", "ok", None):
        err = (payload.get("error") if isinstance(payload, dict) else None) or proc.stderr[-500:] or proc.stdout[-500:]
        raise RuntimeError(f"agy completion failed: {err}")

    usage = payload.get("usage")
    if not isinstance(usage, dict):
        raise RuntimeError("agy completion failed: missing usage telemetry")

    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    cached = int(usage.get("cache_read_tokens") or usage.get("cached_tokens") or 0)
    thinking = int(usage.get("thinking_tokens") or usage.get("reasoning_tokens") or 0)
    total = int(usage.get("total_tokens") or 0)

    # Normalize prompt_tokens to include cache_read_tokens so downstream
    # uncached_prompt_tokens = prompt_tokens - cached_tokens is always exact.
    if cached > 0 and total == in_tok + out_tok:
        prompt_tokens = in_tok + cached
    elif cached > 0 and total == in_tok + cached + out_tok:
        prompt_tokens = in_tok + cached
    else:
        prompt_tokens = max(in_tok, cached)

    return {
        "model": model,
        "choices": [{"message": {"content": str(payload.get("response") or "")}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": out_tok,
            "cached_tokens": cached,
            "reasoning_tokens": thinking,
            "total_tokens": prompt_tokens + out_tok,
        },
    }
