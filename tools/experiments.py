"""Map independent run directories to named comparisons for the static site."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TRACKS = {"local-only": "Local-Only", "hybrid": "Hybrid", "frontier-only": "Frontier-Only"}
ARTIFACTS = ("levels.json", "index.html", "metrics/tokens.jsonl", "metrics/run_meta.json")


def run_id(value: str) -> str:
    """Identifiers are single directory names, URL components and card filenames."""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", value):
        raise ValueError(f"Invalid ID {value!r}, expected a name like hybrid-trial-2")
    return value


def discover(root: Path) -> list[str]:
    found = []
    for path in sorted((root / "runs").glob("*")):
        if path.name == "ping-test" or path.name.startswith(".") or path.is_symlink():
            continue
        if any((path / file).is_file() for file in ARTIFACTS):
            try:
                found.append(run_id(path.name))
            except ValueError as exc:
                print(f"Skipping {path}: {exc}", file=sys.stderr)
    return found


def infer_track(run: dict) -> str:
    name = run["run"]
    for track in TRACKS:
        if name == track or name.startswith(track + "-"):
            return track
    tokens = run["tokens"]
    if tokens["frontier"]["calls"]:
        return "hybrid" if tokens["local"]["calls"] else "frontier-only"
    return "local-only" if tokens["local"]["calls"] else "run"


def group_runs(root: Path, summaries: dict) -> tuple[dict, str | None]:
    """Explicit comparisons may share a baseline. Unlisted results are automatic."""
    path = root / "experiments.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    groups = {}
    assigned = {}
    for key, spec in manifest.get("experiments", {}).items():
        run_id(key)
        unknown = set(spec) - set(TRACKS) - {"label"}
        if unknown:
            raise ValueError(f"Unknown fields in experiment {key}: {sorted(unknown)}")
        runs = {}
        for track in TRACKS:
            if track not in spec:
                continue
            name = run_id(spec[track])
            if name not in summaries:
                print(f"Skipping missing run {name} in {key}", file=sys.stderr)
                continue
            if assigned.setdefault(name, track) != track:
                raise ValueError(f"Conflicting tracks for run {name}")
            runs[track] = summaries[name]
        if runs:
            groups[key] = {"label": str(spec.get("label") or key), "runs": runs}

    # Group named tracks by suffix. Custom names without a track stand alone.
    automatic = {}
    for name, summary in summaries.items():
        track = assigned.get(name) or infer_track(summary)
        summary["track"] = track
        if name in assigned:
            continue
        key = name
        if name == track:
            key = "default"
        elif track in TRACKS and name.startswith(track + "-"):
            suffix = name[len(track) + 1:]
            if suffix and suffix[0].isalnum():
                key = suffix
        if key in groups or (key in summaries and key != name):
            key = name
        if key in groups or track in automatic.get(key, {}):
            raise ValueError(f"Ambiguous experiment ID {key}, assign {name} in experiments.json")
        automatic.setdefault(key, {})[track] = summary
    for key, runs in sorted(automatic.items()):
        ordered = {t: runs[t] for t in (*TRACKS, "run") if t in runs}
        groups[key] = {"label": key, "runs": ordered}

    default = manifest.get("default")
    return groups, default if default in groups else next(iter(groups), None)


def load_comparisons(root: Path, summaries: dict) -> dict:
    """Optional curated multi-run cards that compare runs across experiments."""
    path = root / "experiments.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    comparisons = {}
    for key, spec in manifest.get("comparisons", {}).items():
        run_id(key)
        raw_runs = spec.get("runs") or []
        runs = []
        for item in raw_runs:
            name = run_id(item)
            if name in summaries:
                runs.append(summaries[name])
            else:
                print(f"Skipping missing run {name} in comparison {key}", file=sys.stderr)
        if len(runs) >= 2:
            highlight = spec.get("highlight")
            comparisons[key] = {
                "label": str(spec.get("label") or key),
                "runs": runs,
                "highlight": run_id(highlight) if highlight else None,
            }
    return comparisons
