"""Exercise the static report in an isolated project, without running any model."""

import contextlib
import io
import json
import shutil
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from tools import experiments, local_worker, metrics


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "compare"
        self.report = self.out / "report.json"
        with_patch = patch.multiple(metrics, ROOT_DIR=self.root, REPORT_OUT=self.report)
        with_patch.start()
        self.addCleanup(with_patch.stop)

    def fixture(self, name, tier="local", count=100):
        path = self.root / "runs" / name
        (path / "metrics").mkdir(parents=True, exist_ok=True)
        if tier:
            event = dict(tier=tier, model='Model <A> & "B"', prompt_tokens=count,
                         cached_tokens=30, completion_tokens=6)
            (path / "metrics/tokens.jsonl").write_text(json.dumps(event) + "\n")
        return path

    def build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(metrics.cmd_report(), 0)
        return json.loads(self.report.read_text())

    def test_discovery_partial_runs_and_stable_cards(self):
        self.fixture("ping-test")
        self.fixture("empty", tier=None)
        self.fixture("local-only-trial")
        self.fixture("hybrid-trial", "frontier")
        path = self.fixture("new-model", tier=None)
        (path / "index.html").write_text("")
        (path / "levels.json").write_text('{"levels":[]}')
        report = self.build()
        self.assertEqual(set(report["presets"]), {"trial", "new-model"})
        trial = report["presets"]["trial"]
        self.assertEqual(list(trial["runs"]), ["local-only", "hybrid"])
        self.assertIsNone(trial["comparison"]["quality_delta"])
        self.assertTrue((self.out / trial["card"]).exists())
        solo = report["presets"]["new-model"]["runs"]["run"]
        self.assertEqual(solo["verify"]["campaignScore"], 0)
        self.assertFalse(solo["has_game_html"])
        self.assertFalse(solo["has_usage"])
        self.assertTrue((path / "metrics/verify.json").exists())
        pages = list((self.out / "cards/runs").glob("*.html"))
        self.assertEqual(len(pages), 3)
        for page in pages:
            self.assertIn('name="twitter:card" content="summary_large_image"', page.read_text())
            self.assertIn('property="og:image"', page.read_text())
            ET.parse(page.with_suffix(".svg"))
            if shutil.which("rsvg-convert"):
                png = page.with_suffix(".png").read_bytes()
                self.assertEqual(struct.unpack(">II", png[16:24]), (1600, 900))
                self.assertIn(page.with_suffix(".png").name, page.read_text())
        svg = (self.out / trial["runs"]["hybrid"]["card"]).with_suffix(".svg")
        self.assertIn("&lt;A&gt; &amp;", svg.read_text())
        self.assertIn(">76<", svg.read_text())
        self.fixture("hybrid-trial", "frontier", count=200)
        self.build()
        self.assertIn(">176<", svg.read_text())

    def test_shared_baseline_and_explicit_labels(self):
        self.fixture("local")
        self.fixture("mixed")
        self.fixture("solo", "frontier")
        self.fixture("hybrid-extra")
        spec = {"default": "two", "experiments": {
            "one": {"label": "Test <1>", "local-only": "local", "frontier-only": "solo"},
            "two": {"hybrid": "mixed", "frontier-only": "solo"},
        }}
        (self.root / "experiments.json").write_text(json.dumps(spec))
        report = self.build()
        self.assertEqual(report["default_preset"], "two")
        self.assertEqual(report["frontier_only"]["run"], "solo")
        self.assertEqual(report["experiment_order"], ["one", "two", "extra"])
        self.assertEqual(report["runs"]["hybrid"]["run"], "mixed")
        self.assertTrue(report["presets"]["one"]["uses_default_frontier"])
        self.assertNotIn("uses_default_frontier", report["presets"]["extra"])
        self.assertIn("Test &lt;1&gt;", (self.out / report["presets"]["one"]["card"]).read_text())
        self.assertEqual(len(list((self.out / "cards/runs").glob("*.html"))), 4)

    def test_multi_run_comparison_card(self):
        for name, effort in (("hybrid-none", "none"), ("hybrid-low", "low"), ("hybrid-high", "high"), ("hybrid", "max")):
            path = self.fixture(name, "local", count=200)
            (path / "metrics/run_meta.json").write_text(json.dumps({"reasoning_effort": effort}))
        self.fixture("frontier-only", "frontier", count=500)
        spec = {
            "default": "max",
            "experiments": {
                "none": {"hybrid": "hybrid-none", "frontier-only": "frontier-only"},
                "low": {"hybrid": "hybrid-low", "frontier-only": "frontier-only"},
                "high": {"hybrid": "hybrid-high", "frontier-only": "frontier-only"},
                "max": {"hybrid": "hybrid", "frontier-only": "frontier-only"},
            },
            "comparisons": {
                "hybrid-sweep": {
                    "label": "Hybrid sweep: none · low · high · max",
                    "runs": ["hybrid-none", "hybrid-low", "hybrid-high", "hybrid", "frontier-only"],
                    "highlight": "hybrid",
                }
            },
        }
        (self.root / "experiments.json").write_text(json.dumps(spec))
        report = self.build()
        comp = report["comparisons"]["hybrid-sweep"]
        self.assertEqual(comp["highlight"], "hybrid")
        card = self.out / comp["card"]
        self.assertTrue(card.is_file())
        svg = card.with_suffix(".svg").read_text()
        ET.parse(card.with_suffix(".svg"))
        self.assertIn("BEST CHOICE", svg)
        self.assertIn("Hybrid · max", svg)
        self.assertIn("5 runs", svg)

    def test_empty_and_without_rasterizer(self):
        self.assertIsNone(self.build()["default_preset"])
        self.fixture("hybrid-solo")
        with patch("shutil.which", return_value=None), contextlib.redirect_stderr(io.StringIO()):
            report = self.build()
        page = self.out / report["presets"]["solo"]["card"]
        self.assertIn('src="hybrid-solo.svg"', page.read_text())
        self.assertTrue(page.with_suffix(".svg").exists())

    def test_record_frontier_builds_a_card_automatically(self):
        args = ["metrics.py", "record-frontier", "--run", "frontier-only-auto",
                "--model", "custom-judge", "--input-tokens", "1000", "--output-tokens", "700"]
        with patch("sys.argv", args), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(metrics.main(), 0)
        result = json.loads(self.report.read_text())
        self.assertEqual(result["default_preset"], "auto")
        run = result["frontier_only"]
        self.assertEqual(run["tokens"]["active_total"], 1700)
        self.assertTrue((self.out / run["card"]).is_file())
        self.assertIn("custom-judge", (self.out / run["card"]).with_suffix(".svg").read_text())

    def test_run_folder_paths(self):
        for name in ["..", "../other", "/tmp", "", "a/b", ".hidden"]:
            with self.assertRaises(ValueError):
                experiments.run_id(name)
        args = ["local_worker.py", "forge", "--run", "hybrid-trial", "--levels", "1"]
        with patch.object(local_worker, "ROOT_DIR", self.root), patch("sys.argv", args), \
                patch.object(local_worker, "forge_single_level", return_value=({"id": 1}, {})), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(local_worker.main(), 0)
        self.assertTrue((self.root / "runs/hybrid-trial/levels.json").exists())
        self.assertFalse((self.root / "runs/hybrid").exists())


if __name__ == "__main__":
    unittest.main()
