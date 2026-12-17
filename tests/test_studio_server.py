"""Unit tests for the local Studio runner server."""

import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tools import agy_worker, local_worker, studio_server


class StudioServerTests(unittest.TestCase):
    def test_checkpoint_label_and_run_names(self):
        root = "/hub/models--deepseek-ai--DeepSeek-V4.1-Flash-1214/snapshots/8108c1"
        self.assertEqual(
            studio_server.parse_checkpoint_label(root, "deepseek-v4.1-flash"),
            "DeepSeek-V4.1-Flash-1214",
        )
        self.assertEqual(
            studio_server.build_run_name("local-only", "ds41 1214", "max", True),
            "local-only-ds41-1214-max",
        )
        self.assertEqual(
            studio_server.build_run_name("hybrid", "1214", "low", False),
            "hybrid-1214",
        )

    def test_probe_endpoint_parses_vllm_root(self):
        payload = {
            "object": "list",
            "data": [{
                "id": "deepseek-v4.1-flash",
                "owned_by": "vllm",
                "max_model_len": 1048576,
                "root": "/hub/models--deepseek-ai--DeepSeek-V4.1-Flash-1214/snapshots/8108c1",
            }],
        }
        fake_resp = MagicMock()
        fake_resp.__enter__.return_value = io.BytesIO(json.dumps(payload).encode())
        with patch.object(studio_server.urllib.request, "urlopen", return_value=fake_resp):
            res = studio_server.probe_endpoint("http://localhost:8000/v1")
        self.assertEqual(len(res["models"]), 1)
        self.assertEqual(res["models"][0]["id"], "deepseek-v4.1-flash")
        self.assertEqual(res["models"][0]["checkpoint"], "DeepSeek-V4.1-Flash-1214")
        self.assertEqual(res["models"][0]["max_model_len"], 1048576)

    def test_job_manager_validation(self):
        manager = studio_server.JobManager(Path("/tmp"))
        self.assertEqual(manager.list_jobs(), [])
        self.assertIsNone(manager.get_job("deadbeef"))
        with self.assertRaises(ValueError):
            manager.start_job({"mode": "invalid-mode"})
        with self.assertRaises(ValueError):
            manager.start_job({"mode": "local-only", "efforts": ["bogus"]})
        with self.assertRaises(ValueError):
            manager.start_job({"mode": "local-only", "efforts": ["max"], "base_url": "", "model": ""})
        with self.assertRaises(ValueError):
            manager.start_job({"mode": "hybrid", "efforts": ["max"], "frontier_cli": "unknown", "base_url": "http://localhost:8000/v1", "model": "m"})

    def test_agy_worker_parse_and_pricing(self):
        fake_models_out = "gemini-4-neon-high\tGemini 4 Neon (High)\ngemini-4-neon-low              Gemini 4 Neon (Low)\n"
        with patch.object(agy_worker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, fake_models_out, "")):
            models = agy_worker.list_models()
        self.assertEqual([m["id"] for m in models], ["gemini-4-neon-high", "gemini-4-neon-low"])

        fake_json = json.dumps({
            "status": "SUCCESS",
            "response": "OK",
            "usage": {"input_tokens": 1000, "output_tokens": 200, "thinking_tokens": 50, "cache_read_tokens": 4000, "total_tokens": 5200},
        })
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = local_worker.load_config()
        cfg["local"].update(backend="agy", model="gemini-4-neon-high")
        with patch.object(local_worker, "ROOT_DIR", Path(tmp.name)), \
                patch.object(agy_worker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, fake_json, "")) as cli:
            res = local_worker.call_local_chat([{"role": "user", "content": "hi"}], run_name="hybrid-agy-test", role="local-orchestrator-brief", cfg=cfg)
        self.assertEqual(res["content"], "OK")
        cmd = cli.call_args.args[0]
        self.assertIn("--model", cmd)
        self.assertIn("gemini-4-neon-high", cmd)
        self.assertNotIn("--effort", cmd)
        log = json.loads((Path(tmp.name) / "runs/hybrid-agy-test/metrics/tokens.jsonl").read_text().strip())
        self.assertEqual(log["provider"], "agy-cli")
        self.assertEqual(log["tier"], "frontier")
        self.assertEqual(log["prompt_tokens"], 5000)
        self.assertEqual(log["cached_tokens"], 4000)
        self.assertEqual(log["completion_tokens"], 200)
        self.assertEqual(log["reasoning_tokens"], 50)
        self.assertAlmostEqual(log["cost_usd"], 0.0025 + 0.0025 + 0.003, places=6)


if __name__ == "__main__":
    unittest.main()
