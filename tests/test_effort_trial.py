"""Protocol and reporting tests for the paired orchestration experiment."""

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import codex_worker, local_worker, metrics, scorecards


class EffortTrialTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for module in (metrics, local_worker):
            redirect = patch.object(module, "ROOT_DIR", self.root)
            redirect.start()
            self.addCleanup(redirect.stop)

    def test_effort_accounting(self):
        output = [
            {"type": "item.completed", "item": {"type": "agent_message", "text": "OK"}},
            {"type": "turn.completed", "usage": {
                "input_tokens": 200, "cached_input_tokens": 150,
                "output_tokens": 40, "reasoning_output_tokens": 7,
            }},
        ]
        response = subprocess.CompletedProcess([], 0, "\n".join(map(json.dumps, output)), "")
        cfg = local_worker.load_config()
        cfg["local"].update(backend="codex", model="gpt-6.3-astra")
        with patch.object(codex_worker.subprocess, "run", return_value=response) as cli:
            for effort, role in (("low", "level-forge"), ("high", "local-orchestrator-brief")):
                cfg["local"]["reasoning_effort"] = effort
                result = local_worker.call_local_chat(
                    [{"role": "user", "content": "test prompt"}], role=role, cfg=cfg, run_name="hybrid-test")
                self.assertEqual(result["content"], "OK")
                cmd = cli.call_args.args[0]
                self.assertIn(f'model_reasoning_effort="{effort}"', cmd)
                self.assertIn("read-only", cmd)
                self.assertIn("--ephemeral", cmd)
                self.assertIn("test prompt", cli.call_args.kwargs["input"])

        folder = self.root / "runs/hybrid-test/metrics"
        meta = dict(worker_model="gpt-6.3-astra", orchestrator_model="gpt-6.3-astra",
                    worker_effort="low", orchestrator_effort="high", elapsed_seconds=77)
        (folder / "run_meta.json").write_text(json.dumps(meta))
        (folder / "forge.json").write_text(json.dumps({"passed": 11}))
        summary = metrics.load_run_summary("hybrid-test")
        summary["track"] = "hybrid"
        self.assertEqual(summary["meta"]["forge_passed"], 11)
        self.assertEqual(summary["tokens"]["active_total"], 180)
        self.assertEqual(summary["tokens"]["frontier"]["reasoning_tokens"], 14)
        self.assertEqual(summary["tokens"]["local"]["calls"], 0)
        self.assertIsNone(summary["tokens"]["total_cost_usd"])
        self.assertEqual([p["active_tokens"] for p in summary["phases"]], [90, 90])
        self.assertEqual([p["effort"] for p in summary["phases"]], ["low", "high"])
        svg = scorecards.render_svg("PRISM VAULT", "Trial", [summary])
        self.assertIn("High orchestrator", svg)
        self.assertIn("1m 17s", svg)
        self.assertNotIn("$0.0000", svg)

    def test_browser_check_requires_matching_build_and_par(self):
        folder = self.root / "runs" / "test"
        (folder / "metrics").mkdir(parents=True)
        files = {"levels.json": b"{}", "index.html": b"<html>"}
        for name, data in files.items():
            (folder / name).write_bytes(data)
        report = {"levels": [dict(id=i, solvable=True, minMoves=6) for i in (1, 2, 3)]}
        evidence = {
            "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
            "results": [dict(id=1, completed=True, moves=6), dict(id=2, completed=True, moves=7),
                        dict(id=3, completed=False, moves=6)],
        }
        path = folder / "metrics" / "replays.json"
        path.write_text(json.dumps(evidence))
        self.assertEqual(metrics.replay_summary(folder, report), {"passed": 1, "tested": 3})
        (folder / "levels.json").write_text("updated")
        self.assertIsNone(metrics.replay_summary(folder, report))
        path.write_text("[]")
        self.assertIsNone(metrics.replay_summary(folder, report))

    def test_missing_meter_is_not_zero_tokens(self):
        response = subprocess.CompletedProcess([], 0, '{"type":"turn.started"}', "")
        with patch.object(codex_worker.subprocess, "run", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "Codex completion failed"):
                codex_worker.complete([], "gpt-6.3-astra", "low", 30)


if __name__ == "__main__":
    unittest.main()
