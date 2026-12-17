#!/usr/bin/env python3
"""
PRISM HYBRID — Local Studio Server (Static Dashboard + Run Launcher API)

Serves the static compare/ dashboard and exposes localhost-only JSON APIs so
you can probe local inference servers (DGX / vLLM / Ollama / LM Studio / MLX),
launch new Local-Only / Hybrid / Frontier-Only runs or reasoning sweeps directly
from the UI, stream live logs, and stop running jobs.

Usage:
  LOCAL_BASE_URL=http://<host>:8000/v1 python3 tools/studio_server.py --port 8788
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tools"))

from agy_worker import list_models as list_agy_models  # noqa: E402
from experiments import run_id  # noqa: E402
from local_worker import load_config, now_iso  # noqa: E402

ORCHESTRATOR_PATH = ROOT_DIR / "tools" / "local_orchestrator.py"
LOG_ROOT = Path(tempfile.gettempdir()) / "prism-studio-jobs"
VALID_MODES = {"local-only", "hybrid", "frontier-only"}
VALID_CLIS = {"agy", "codex"}
VALID_EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"}

_AGY_MODELS_CACHE: list[dict[str, str]] | None = None


def get_agy_models(refresh: bool = False) -> list[dict[str, str]]:
    global _AGY_MODELS_CACHE
    if _AGY_MODELS_CACHE is None or refresh:
        try:
            _AGY_MODELS_CACHE = list_agy_models(timeout=12) if shutil.which("agy") else []
        except Exception:
            _AGY_MODELS_CACHE = []
    return list(_AGY_MODELS_CACHE)


def parse_checkpoint_label(root_path: str | None, model_id: str) -> str:
    if root_path:
        m = re.search(r"models--[^/]+--([^/]+)", root_path)
        if m:
            return m.group(1)
        leaf = Path(root_path).name
        if leaf and leaf != model_id:
            return leaf
    return model_id


def probe_endpoint(base_url: str, api_key: str = "not-needed", timeout: int = 8) -> dict[str, Any]:
    cleaned = base_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Base URL must start with http:// or https://")
    models_url = cleaned if cleaned.endswith("/models") else f"{cleaned}/models"
    req = urllib.request.Request(
        models_url,
        headers={"Authorization": f"Bearer {api_key or 'not-needed'}"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    raw_list = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    models = []
    for item in raw_list:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        mid = str(item["id"])
        root = item.get("root")
        models.append({
            "id": mid,
            "root": root,
            "checkpoint": parse_checkpoint_label(root, mid),
            "owned_by": item.get("owned_by"),
            "max_model_len": item.get("max_model_len"),
        })
    return {"base_url": cleaned, "models": models}


def build_run_name(mode: str, tag: str, effort: str, include_effort: bool) -> str:
    clean_tag = re.sub(r"[^a-zA-Z0-9._-]+", "-", tag.strip()).strip("-")
    parts = [mode]
    if clean_tag:
        parts.append(clean_tag)
    if include_effort or not clean_tag:
        parts.append(effort)
    return run_id("-".join(parts))


class JobManager:
    def __init__(self, root_dir: Path = ROOT_DIR) -> None:
        self.root_dir = root_dir
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._procs: dict[str, subprocess.Popen[str]] = {}
        LOG_ROOT.mkdir(parents=True, exist_ok=True)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [self._serialize(j, tail=0) for j in self._jobs.values()]
        items.sort(key=lambda x: x["created_at"], reverse=True)
        return items

    def get_job(self, job_id: str, tail: int = 250) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._serialize(job, tail=tail) if job else None

    def _serialize(self, job: dict[str, Any], tail: int) -> dict[str, Any]:
        elapsed = (
            round((job["finished_mono"] or time.monotonic()) - job["started_mono"], 1)
            if job.get("started_mono")
            else 0.0
        )
        out = {
            "id": job["id"],
            "status": job["status"],
            "mode": job["mode"],
            "model": job["model"],
            "efforts": job["efforts"],
            "run_names": job["run_names"],
            "completed_runs": list(job["completed_runs"]),
            "current_run": job["current_run"],
            "created_at": job["created_at"],
            "finished_at": job["finished_at"],
            "elapsed_seconds": elapsed,
            "error": job["error"],
            "log_lines": len(job["logs"]),
        }
        if tail > 0:
            out["logs"] = list(job["logs"])[-tail:]
        return out

    def start_job(self, spec: dict[str, Any]) -> dict[str, Any]:
        mode = str(spec.get("mode") or "local-only").strip()
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode: {mode}")

        raw_efforts = spec.get("efforts") or [spec.get("effort") or "high"]
        efforts = [str(e).strip() for e in raw_efforts if str(e).strip()]
        if not efforts or any(e not in VALID_EFFORTS for e in efforts):
            raise ValueError(f"Invalid reasoning_effort list: {efforts}")

        tag = str(spec.get("tag") or "").strip()
        base_url = str(spec.get("base_url") or "").strip()
        model = str(spec.get("model") or "").strip()
        api_key = str(spec.get("api_key") or "not-needed").strip()
        provider_label = str(spec.get("provider_label") or "local-openai-v1").strip()
        frontier_cli = str(spec.get("frontier_cli") or ("agy" if shutil.which("agy") else "codex")).strip()
        if frontier_cli not in VALID_CLIS:
            raise ValueError(f"Unsupported frontier_cli: {frontier_cli}")
        default_orch = "gemini-4-neon-high" if frontier_cli == "agy" else "gpt-6.3-astra"
        orch_model = str(spec.get("orchestrator_model") or default_orch).strip()
        orch_effort = str(spec.get("orchestrator_effort") or "high").strip()
        if orch_effort not in VALID_EFFORTS:
            raise ValueError(f"Invalid orchestrator_effort: {orch_effort}")

        raw_max_tok = spec.get("max_tokens")
        max_tokens = 0 if raw_max_tok in (0, "0", "", None) else max(2048, min(131072, int(raw_max_tok)))
        concurrency = max(1, min(8, int(spec.get("concurrency") or 5)))
        max_attempts = max(1, min(6, int(spec.get("max_attempts") or 3)))
        timeout = max(120, min(3600, int(spec.get("timeout") or (1800 if max_tokens == 0 else max(900, max_tokens // 25)))))
        reset = bool(spec.get("reset", True))

        if mode in ("local-only", "hybrid"):
            if not base_url or not model:
                raise ValueError("base_url and model are required for local-only and hybrid runs")
            parsed = urlparse(base_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError("base_url must be a valid http(s) URL")
        if mode in ("hybrid", "frontier-only") and not shutil.which(frontier_cli):
            raise ValueError(f"{frontier_cli} CLI was not found in PATH")

        include_effort = len(efforts) > 1 or bool(spec.get("append_effort", True))
        run_names = [build_run_name(mode, tag, eff, include_effort) for eff in efforts]

        with self._lock:
            active = [j["id"] for j in self._jobs.values() if j["status"] == "running"]
            if active:
                raise RuntimeError(f"Another run is already in progress ({active[0]}). Stop it or wait for completion.")

            job_id = uuid.uuid4().hex[:10]
            job = {
                "id": job_id,
                "status": "running",
                "mode": mode,
                "model": orch_model if mode == "frontier-only" else model,
                "efforts": efforts,
                "run_names": run_names,
                "completed_runs": [],
                "current_run": run_names[0],
                "created_at": now_iso(),
                "finished_at": None,
                "started_mono": time.monotonic(),
                "finished_mono": None,
                "error": None,
                "stop_requested": False,
                "logs": deque(maxlen=1200),
                "spec": {
                    "mode": mode,
                    "base_url": base_url,
                    "model": model,
                    "api_key": api_key,
                    "provider_label": provider_label,
                    "frontier_cli": frontier_cli,
                    "orch_model": orch_model,
                    "orch_effort": orch_effort,
                    "max_tokens": max_tokens,
                    "concurrency": concurrency,
                    "max_attempts": max_attempts,
                    "timeout": timeout,
                    "reset": reset,
                },
            }
            self._jobs[job_id] = job

        thread = threading.Thread(target=self._run_worker, args=(job_id,), daemon=True)
        thread.start()
        return self.get_job(job_id, tail=50)  # type: ignore[return-value]

    def stop_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            job["stop_requested"] = True
            proc = self._procs.get(job_id)
        if proc and proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
            except Exception:
                proc.terminate()
        with self._lock:
            if job["status"] == "running":
                job["logs"].append("[studio] Stop requested by user.")
            return self._serialize(job, tail=100)

    def _run_worker(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs[job_id]
            s = job["spec"]
            pairs = list(zip(job["efforts"], job["run_names"]))

        log_path = LOG_ROOT / f"{job_id}.log"
        try:
            with open(log_path, "a", encoding="utf-8") as log_file:
                for idx, (effort, rname) in enumerate(pairs, start=1):
                    with self._lock:
                        if job["stop_requested"]:
                            job["status"] = "stopped"
                            return
                        job["current_run"] = rname
                        banner = f"=== [{idx}/{len(pairs)}] Launching {rname} ({s['mode']} · effort={effort}) ==="
                        job["logs"].append(banner)
                    log_file.write(banner + "\n")
                    log_file.flush()

                    cmd = [
                        sys.executable,
                        "-u",
                        str(ORCHESTRATOR_PATH),
                        "--run",
                        rname,
                        "--reasoning-effort",
                        effort,
                        "--max-tokens",
                        str(s["max_tokens"]),
                        "--timeout",
                        str(s["timeout"]),
                        "--concurrency",
                        str(s["concurrency"]),
                        "--max-attempts",
                        str(s["max_attempts"]),
                    ]
                    if s["reset"]:
                        cmd.append("--reset")
                    cli = s["frontier_cli"]
                    orch_flag = "--agy-orchestrator" if cli == "agy" else "--codex-orchestrator"
                    work_flag = "--agy-worker" if cli == "agy" else "--codex-worker"
                    if s["mode"] == "hybrid":
                        cmd.extend([orch_flag, s["orch_model"], "--orchestrator-effort", s["orch_effort"]])
                    elif s["mode"] == "frontier-only":
                        cmd.extend([
                            orch_flag, s["orch_model"],
                            work_flag, s["orch_model"],
                            "--orchestrator-effort", effort,
                        ])

                    env = os.environ.copy()
                    env["PYTHONUNBUFFERED"] = "1"
                    if s["mode"] in ("local-only", "hybrid"):
                        env["LOCAL_BASE_URL"] = s["base_url"]
                        env["LOCAL_MODEL"] = s["model"]
                        env["LOCAL_API_KEY"] = s["api_key"]
                        env["LOCAL_PROVIDER_LABEL"] = s["provider_label"]

                    proc = subprocess.Popen(
                        cmd,
                        cwd=str(self.root_dir),
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                        start_new_session=True,
                    )
                    with self._lock:
                        self._procs[job_id] = proc

                    assert proc.stdout is not None
                    for raw_line in proc.stdout:
                        line = raw_line.rstrip("\r\n")
                        log_file.write(line + "\n")
                        log_file.flush()
                        with self._lock:
                            job["logs"].append(line)

                    rc = proc.wait()
                    with self._lock:
                        self._procs.pop(job_id, None)
                        if job["stop_requested"]:
                            job["status"] = "stopped"
                            return
                        if rc != 0:
                            job["status"] = "failed"
                            job["error"] = f"{rname} exited with code {rc}"
                            return
                        job["completed_runs"].append(rname)

            with self._lock:
                job["status"] = "done"
                job["current_run"] = None
        except Exception as exc:
            with self._lock:
                job["status"] = "failed"
                job["error"] = str(exc)
                job["logs"].append(f"[studio] Error: {exc}")
        finally:
            with self._lock:
                job["finished_at"] = now_iso()
                job["finished_mono"] = time.monotonic()


def make_handler(manager: JobManager, directory: Path):
    class StudioHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            # Keep terminal output quiet for frequent status polls
            if args and isinstance(args[0], str) and "/api/jobs" in args[0]:
                return
            super().log_message(format, *args)

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/status":
                cfg = load_config()
                jobs = manager.list_jobs()
                self._send_json(HTTPStatus.OK, {
                    "ok": True,
                    "default_base_url": cfg["local"]["base_url"],
                    "default_model": cfg["local"]["model"],
                    "default_provider_label": cfg["local"].get("provider_label") or "local-dgx-openai-v1",
                    "default_max_tokens": cfg["local"].get("max_tokens", 32768),
                    "default_concurrency": cfg["local"].get("max_concurrency", 5),
                    "agy_available": bool(shutil.which("agy")),
                    "codex_available": bool(shutil.which("codex")),
                    "active_jobs": sum(1 for j in jobs if j["status"] == "running"),
                    "jobs": jobs[:12],
                })
                return
            if parsed.path == "/api/agy-models":
                self._send_json(HTTPStatus.OK, {"ok": True, "models": get_agy_models(refresh=False)})
                return
            if parsed.path == "/api/jobs":
                self._send_json(HTTPStatus.OK, {"ok": True, "jobs": manager.list_jobs()})
                return
            m = re.fullmatch(r"/api/jobs/([a-f0-9]+)", parsed.path)
            if m:
                job = manager.get_job(m.group(1), tail=400)
                if not job:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Job not found"})
                else:
                    self._send_json(HTTPStatus.OK, {"ok": True, "job": job})
                return
            super().do_GET()

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            try:
                if parsed.path == "/api/probe":
                    body = self._read_json()
                    res = probe_endpoint(str(body.get("base_url") or ""), str(body.get("api_key") or "not-needed"))
                    self._send_json(HTTPStatus.OK, {"ok": True, **res})
                    return
                if parsed.path == "/api/jobs":
                    body = self._read_json()
                    job = manager.start_job(body)
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "job": job})
                    return
                m = re.fullmatch(r"/api/jobs/([a-f0-9]+)/stop", parsed.path)
                if m:
                    job = manager.stop_job(m.group(1))
                    if not job:
                        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Job not found"})
                    else:
                        self._send_json(HTTPStatus.OK, {"ok": True, "job": job})
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown API route"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            except RuntimeError as exc:
                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": str(exc)})
            except urllib.error.URLError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": f"Endpoint unreachable: {exc}"})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

    return StudioHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the PRISM HYBRID local Studio server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8788, help="Port to listen on (default: 8788)")
    args = parser.parse_args()

    manager = JobManager(ROOT_DIR)
    handler = make_handler(manager, ROOT_DIR)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"PRISM HYBRID Studio running at http://{args.host}:{args.port}/compare/", flush=True)
    print(f"Run launcher UI:             http://{args.host}:{args.port}/compare/runner.html", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Studio server.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
