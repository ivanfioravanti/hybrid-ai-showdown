"""Run an isolated, metered Codex CLI completion for the PRISM VAULT harness."""

from __future__ import annotations

import json
import subprocess
import tempfile


def complete(messages: list[dict], model: str, effort: str, timeout: int) -> dict:
    """Use a fresh read-only directory for each call. Never expose other runs."""
    prompt = (
        "Single-response benchmark. Do not use any tools, read files or edit the workspace. "
        "The full input is below. Return only the requested artifact, with no commentary.\n\n"
        + "\n\n".join(f"{m['role'].upper()}\n{m['content']}" for m in messages)
    )
    with tempfile.TemporaryDirectory(prefix="prism-codex-") as work:
        proc = subprocess.run(
            ["codex", "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
             "--sandbox", "read-only", "--cd", work, "--json", "--model", model,
             "-c", f"model_reasoning_effort={json.dumps(effort)}", "-"],
            input=prompt, capture_output=True, text=True, timeout=timeout,
        )
    answer, usage, error = "", None, ""
    for line in proc.stdout.splitlines():
        event = json.loads(line)
        item = event.get("item", {})
        if event["type"] == "item.completed" and item.get("type") == "agent_message":
            answer = item["text"]
        elif event["type"] == "turn.completed":
            usage = event["usage"]
        elif event["type"] == "error":
            error = event.get("message")
    if proc.returncode or usage is None:
        raise RuntimeError(f"Codex completion failed: {error or proc.stderr[-500:]}")
    return {
        "model": model,
        "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": usage["input_tokens"],
            "completion_tokens": usage["output_tokens"],
            "cached_tokens": usage.get("cached_input_tokens", 0),
            "reasoning_tokens": usage.get("reasoning_output_tokens", 0),
        },
    }
