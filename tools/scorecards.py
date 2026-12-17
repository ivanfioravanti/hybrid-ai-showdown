"""Static 1600×900 scorecards, with optional PNG rendering for social previews."""

from __future__ import annotations

import shutil
import subprocess
import sys
from html import escape
from pathlib import Path

if __package__:
    from .experiments import TRACKS
else:
    from experiments import TRACKS

INK, MUTED, LINE = "#eff4ff", "#97a9c4", "#28354b"
CYAN, LILAC, GOLD, MINT, RED = "#49dff4", "#bd9bff", "#ffcc68", "#53e5b0", "#ff7d8e"
COLORS = {"local-only": CYAN, "hybrid": LILAC, "frontier-only": GOLD, "run": INK}
DASH = "—"


def text(x, y, value, size=24, color=INK, *, bold=False, mono=False, end=False, limit=0):
    value = str(value)
    if limit and len(value) > limit:
        value = value[:limit - 1] + "…"
    font = "Menlo, DejaVu Sans Mono, monospace" if mono else "Avenir Next, Avenir, Trebuchet MS, sans-serif"
    return (f'<text x="{x}" y="{y}" fill="{color}" font-family="{font}" font-size="{size}" '
            f'font-weight="{700 if bold else 400}" text-anchor="{"end" if end else "start"}">'
            f'{escape(value)}</text>')


def rect(x, y, w, h, color=LINE, radius=0):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{color}"/>'


def checkpoint_of(run):
    hay = f'{run.get("run", "")} {run.get("meta", {}).get("checkpoint", "")} {run.get("meta", {}).get("worker_checkpoint", "")}'
    if "1214" in hay:
        return "1214"
    if "1017" in hay:
        return "1017"
    all_models = " ".join(
        [p.get("model", "") for p in run.get("phases", [])]
        + list(run["tokens"]["local"].get("models", []))
        + [str(run.get("meta", {}).get("model") or "")]
    )
    if "deepseek-v4.1-flash" in all_models:
        return "1017"
    return None


def format_model(name, run):
    short = str(name or "").split("/")[-1]
    if short == "deepseek-v4.1-flash":
        ckpt = checkpoint_of(run)
        if ckpt:
            return f"{short}-{ckpt}"
    return short


def models(run):
    if run.get("phases"):
        return " + ".join(dict.fromkeys(
            f'{format_model(p["model"], run)} ({p["effort"] or "default"})' for p in run["phases"]
        ))
    tokens = run["tokens"]
    names = [format_model(m, run) for m in (tokens["local"]["models"] + tokens["frontier"]["models"])]
    return " + ".join(names) or format_model(run["meta"].get("model"), run) or "Model unreported"


def track_title(run):
    if run.get("phases"):
        worker, director = run["phases"]
        same_model = worker["model"] == director["model"]
        same_effort = worker["effort"] == director["effort"]
        if same_model and not same_effort and director["effort"]:
            return director["effort"].capitalize() + " orchestrator"
        if run["track"] == "run" and director["effort"]:
            return director["effort"].capitalize() + (" only" if same_model and same_effort else " orchestrator")
    return TRACKS.get(run["track"], "Run")


def duration(run):
    raw = run["meta"].get("elapsed_seconds")
    if raw is None:
        return DASH
    seconds = int(raw + 0.5)
    if seconds >= 3600:
        return f"{seconds // 3600}h {(seconds % 3600) // 60:02d}m"
    return f"{seconds // 60}m {seconds % 60:02d}s"


def replay_count(run):
    return f'{run["replays"]["passed"]}/{run["replays"]["tested"]}'


def level_color(level):
    if not level:
        return LINE
    return MINT if level["passed"] else GOLD if level["solvable"] else RED


def levels(run):
    by_id = {level["id"]: level for level in (run["verify"] or {}).get("levels", [])}
    return [by_id.get(i) for i in range(1, 16)]


def token_bar(run, x, y, width, maximum):
    yield rect(x, y, width, 12)
    if maximum:
        local = round(width * run["tokens"]["local"]["active_tokens"] / maximum)
        total = round(width * run["tokens"]["active_total"] / maximum)
        yield rect(x, y, local, 12, CYAN)
        yield rect(x + local, y, total - local, 12, LILAC)


def single(run):
    v, t = run["verify"], run["tokens"]
    accent = COLORS[run["track"]]
    yield text(64, 244, models(run), 30, MUTED, limit=74)
    yield text(64, 337, "Campaign score", 28, MUTED)
    yield text(54, 506, v["campaignScore"] if v else DASH, 174, accent, bold=True)
    yield text(411, 503, "/100", 40, MUTED, bold=True)
    passed = f'{v["passedCount"]} of 15 levels passed' if v else "Awaiting verification"
    yield text(64, 572, passed, 34, bold=True)
    yield rect(570, 310, 2, 278)
    yield text(632, 337, "Optimal moves by level", 28, MUTED)
    if v:
        yield text(1536, 337, f'Average par  {v["avgPar"]}', 26, MUTED, end=True)
    cells = levels(run)
    maximum = max([level["minMoves"] for level in cells if level and level["solvable"]] or [1])
    for i, level in enumerate(cells):
        x = 632 + i * 59 + (i // 5) * 18
        par = level["minMoves"] if level and level["solvable"] else None
        height = max(6, round(145 * (par or 0) / maximum))
        yield rect(x, 548 - height, 43, height, level_color(level), 4)
        yield text(x + 7, 536 - height, par if par else DASH, 22, mono=True)
        yield text(x + 7, 583, f"{i+1:02}", 22, MUTED, mono=True)
    yield rect(64, 639, 1472, 2)
    cost_str = f'${t["total_cost_usd"]:.4f}' if run["has_usage"] and t["total_cost_usd"] is not None else DASH
    for x, label, value in (
        (64, "Active tokens", f'{t["active_total"]:,}' if run["has_usage"] else DASH),
        (620, "Wall time", duration(run)),
        (885, "Cloud cost", cost_str),
        (1145, "Effort", run["reasoning_effort"] or DASH),
        (1355, "AI replays", replay_count(run)) if run.get("replays") else
        (1355, "Game UI", "Built" if run["has_game_html"] else "Missing"),
    ):
        yield text(x, 701, label, 24, MUTED)
        yield text(x, 765, value, min(42, 370 // max(len(str(value)), 1)), bold=True, limit=18)
    yield from token_bar(run, 64, 790, 520, t["active_total"])
    if run["has_usage"]:
        for x, tier, color in [(64, "local", CYAN), (325, "frontier", LILAC)]:
            yield text(x, 841, f'{t[tier]["active_tokens"]:,} {tier}', 22, color, mono=True)
    yield from legend(874, 842)


def legend(x, y):
    for label, color in [("Passed", MINT), ("Solvable only", GOLD), ("Unsolvable", RED), ("Missing", LINE)]:
        yield rect(x, y - 16, 16, 16, color, 3)
        yield text(x + 25, y, label, 21, MUTED)
        x += len(label) * 11 + 55


def compact_models(run):
    if run.get("phases"):
        names = list(dict.fromkeys(format_model(p["model"], run) for p in run["phases"]))
    else:
        tokens = run["tokens"]
        names = [format_model(m, run) for m in (tokens["local"]["models"] + tokens["frontier"]["models"])]
    joined = " + ".join(names) or format_model(run["meta"].get("model"), run) or "Model unreported"
    if len(joined) > 39:
        joined = joined.replace("gemini-4-neon", "neon")
    return joined


def row_title(run, duplicate_tracks, mixed_ckpts=False):
    base = "Hybrid" if (mixed_ckpts and run["track"] == "hybrid") else track_title(run)
    if not duplicate_tracks and not mixed_ckpts:
        return base
    ckpt = checkpoint_of(run) if mixed_ckpts else None
    effort = run["phases"][0]["effort"] if run.get("phases") and len(run["phases"]) == 2 else run.get("reasoning_effort")
    if run["track"] in ("local-only", "hybrid"):
        parts = [p for p in (ckpt, effort) if p]
        if parts:
            return f"{base} · {'-'.join(parts)}"
    if run["track"] == "frontier-only" and duplicate_tracks:
        mode = str(run.get("meta", {}).get("mode") or "")
        return "Frontier · matched" if mode in ("agy-3phase", "codex-3phase") else "Frontier · interactive"
    return base


def comparison(runs, *, highlight=None):
    maximum = max([r["tokens"]["active_total"] for r in runs] or [1])
    timed = all(r.get("phases") and r["meta"].get("elapsed_seconds") is not None for r in runs)
    compact = len(runs) > 3
    tracks = [r["track"] for r in runs]
    dup_tracks = {t for t in tracks if tracks.count(t) > 1}
    mixed_ckpts = len({c for c in (checkpoint_of(r) for r in runs) if c}) > 1
    fo_costs = [
        r["tokens"]["total_cost_usd"]
        for r in runs
        if r["track"] == "frontier-only" and r["has_usage"] and r["tokens"]["total_cost_usd"]
    ]
    fo_cost = fo_costs[0] if fo_costs else None

    header_y = 264 if compact else 273
    for x, label, is_end in (
        (64, "Run and model" if compact else "Track and model", False),
        (500, "Score", False),
        (686, "Levels passed", False),
        (982, "Active tokens", False),
        (1198, "Wall time", False),
        (1536, "Cloud cost", True),
    ):
        yield text(x, header_y, label, 23 if compact else 25, MUTED, end=is_end)

    start_y = 290 if compact else 301
    span = 480 if compact else 464
    height = span // len(runs)
    for i, run in enumerate(runs):
        row_top = start_y + i * height
        v, t = run["verify"], run["tokens"]
        track = run["track"]
        is_hi = bool(highlight and run["run"] == highlight)
        yield rect(64, row_top, 1472, 2)
        if is_hi:
            yield rect(64, row_top + 4, 1472, height - 8, "#142744", 10)
            yield rect(64, row_top + 4, 6, height - 8, MINT, 3)

        title = row_title(run, track in dup_tracks, mixed_ckpts)
        wall = duration(run)
        cost_val = t["total_cost_usd"]
        cost = f'${cost_val:.4f}' if run["has_usage"] and cost_val is not None else DASH
        if compact:
            lx = 84 if is_hi else 64
            cy = row_top + (height - 76) // 2
            yield text(lx, cy + 32, title, 29, COLORS[track], bold=True)
            if is_hi:
                bx = min(lx + len(title) * 15 + 20, 368)
                yield rect(bx, cy + 7, 138, 28, "#123b33", 14)
                yield (
                    f'<text x="{bx + 69}" y="{cy + 26}" fill="{MINT}" font-family="Menlo, DejaVu Sans Mono, monospace" '
                    f'font-size="13.5" font-weight="700" text-anchor="middle">BEST CHOICE</text>'
                )
            yield text(lx, cy + 63, compact_models(run), 16.5, MUTED, mono=True, limit=40)
            score_str = f'{v["campaignScore"]}/100' if v else DASH
            yield text(500, cy + 34, score_str, 30, MINT if is_hi and v and v["campaignScore"] == 100 else INK, bold=True)
            ui = "UI built" if run["has_game_html"] else "UI missing"
            yield text(500, cy + 64, replay_count(run) + " replays" if run.get("replays") else ui, 18, MUTED)
            yield text(686, cy + 32, f'{v["passedCount"]}/15' if v else DASH, 29, bold=True)
            for k, level in enumerate(levels(run)):
                yield rect(686 + k * 17 + (k // 5) * 6, cy + 47, 13, 17, level_color(level), 2)
            tokens = f'{t["active_total"]:,}' if run["has_usage"] else DASH
            yield text(982, cy + 34, tokens, min(29, 290 // len(tokens)), bold=True)
            yield from token_bar(run, 982, cy + 52, 180, maximum)
            yield text(1198, cy + 35, wall, 27, INK, bold=True)
            rx = 1520 if is_hi else 1536
            yield text(rx, cy + 36, cost, min(30, 250 // len(cost)), MINT if is_hi else INK, end=True, bold=True)
            if is_hi and fo_cost and cost_val and cost_val < fo_cost:
                ratio = fo_cost / cost_val
                yield text(rx, cy + 64, f"{ratio:.1f}× cheaper", 18, MINT, end=True, bold=True)
        else:
            y = row_top + (height - 154) // 2
            lx = 84 if is_hi else 64
            yield text(lx, y + 61, title, 40, COLORS[track], bold=True)
            for j, model in enumerate(models(run).split(" + ")[:2]):
                yield text(lx, y + 99 + j * 30, model, 20, MUTED, mono=True, limit=36)
            yield text(500, y + 62, f'{v["campaignScore"]}/100' if v else DASH, 34, bold=True)
            ui = "UI built" if run["has_game_html"] else "UI missing"
            yield text(500, y + 107, replay_count(run) + " replays" if run.get("replays") else ui, 23, MUTED)
            yield text(686, y + 62, f'{v["passedCount"]}/15' if v else DASH, 34, bold=True)
            for k, level in enumerate(levels(run)):
                yield rect(686 + k * 17 + (k // 5) * 6, y + 89, 13, 20, level_color(level), 2)
            tokens = f'{t["active_total"]:,}' if run["has_usage"] else DASH
            yield text(982, y + 62, tokens, min(36, 340 // len(tokens)), bold=True)
            yield from token_bar(run, 982, y + 93, 180, maximum)
            yield text(1198, y + 62, wall, 32, INK, bold=True)
            rx = 1520 if is_hi else 1536
            yield text(rx, y + 62, cost, min(34, 270 // len(cost)), MINT if is_hi else INK, end=True, bold=True)
            if timed and "forge_passed" in run["meta"]:
                yield text(686, y + 141, f'{run["meta"]["forge_passed"]}/15 before repairs', 21, MUTED)
    yield rect(64, 774 if compact else 770, 1472, 2)
    yield from legend(64, 838)
    yield text(1102, 838, "■ Local", 23, CYAN, mono=True)
    yield text(1270, 838, "■ Frontier", 23, LILAC, mono=True)


def render_svg(game, label, runs, *, highlight=None):
    track = runs[0]["track"]
    tag = track_title(runs[0]) if len(runs) == 1 else (f"{len(runs)} runs" if len(runs) > 3 else f"{len(runs)} tracks")
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">',
        rect(0, 0, 1600, 900, "#0b1427"),
        '<path d="M64 94L91 46H106L79 94Z" fill="#49dff4"/>'
        '<path d="M86 94L109 53L117 67L102 94Z" fill="#bd9bff"/>'
        '<path d="M109 94L120 74L132 94Z" fill="#ffcc68"/>',
        text(154, 84, game, 33, bold=True, limit=25),
        text(1536, 83, "Hybrid Combos   /   " + tag, 29, COLORS[track] if len(runs) == 1 else INK, end=True),
        text(60, 186, label, min(78, 1960 // max(min(len(label), 50), 1)),
             bold=True, limit=50),
    ]
    parts.extend(single(runs[0]) if len(runs) == 1 else comparison(runs, highlight=highlight))
    return "\n".join(parts + ["</svg>", ""])


def generate_cards(out: Path, site: str, game: str, summaries: dict, presets: dict, comparisons: dict | None = None):
    renderer = shutil.which("rsvg-convert")
    base = site.rstrip("/") + "/compare/"
    missing_png = False

    def write(kind, key, label, runs, *, highlight=None):
        nonlocal missing_png
        folder = out / "cards" / kind
        folder.mkdir(parents=True, exist_ok=True)
        svg, png, page = (folder / f"{key}.{ext}" for ext in ("svg", "png", "html"))
        source = render_svg(game, label, runs, highlight=highlight)
        changed = not svg.exists() or svg.read_text(encoding="utf-8") != source
        if changed or not png.exists():
            if renderer:
                proc = subprocess.run([renderer], input=source.encode(), capture_output=True, check=True)
                png.write_bytes(proc.stdout)
            elif changed:
                png.unlink(missing_ok=True)
            svg.write_text(source, encoding="utf-8")
        missing_png |= not png.exists()
        image = png if png.exists() else svg
        title = escape(f"{game} — {label}")
        summary = escape(" · ".join(
            f'{row_title(r, kind == "comparisons")} {r["verify"]["campaignScore"]}/100' if r["verify"]
            else f'{r["run"]} unverified' for r in runs
        ))
        url = escape(base + str(image.relative_to(out)))
        if kind == "comparisons":
            run_ids = ",".join(r["run"] for r in runs)
            back_href = f'../../compare-card.html?runs={escape(run_ids)}'
            back_label = "Customize card"
        else:
            query = "run" if kind == "runs" else "experiment"
            back_href = f"../../?{query}={key}"
            back_label = "View results"
        page.write_text(f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{title}</title>
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{summary}">
  <meta name="twitter:image" content="{url}">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{summary}">
  <meta property="og:image" content="{url}">
  <meta property="og:image:width" content="1600">
  <meta property="og:image:height" content="900">
  <link rel="icon" href="../../prism.svg">
  <link rel="stylesheet" href="../../style.css">
</head>
<body class="preview">
  <main>
    <nav><a href="{back_href}">{back_label}</a><a href="../../x-card.html">All X cards</a>
      <a href="{svg.name}" download>SVG</a>
      <a class="action" href="{png.name}" download>Download PNG</a>
    </nav>
    <img src="{image.name}" alt="{title} · {summary}" width="1600" height="900">
  </main>
  <script src="../../card.js"></script>
</body>
</html>
""", encoding="utf-8")
        return str(page.relative_to(out))

    for name, run in summaries.items():
        run["card"] = write("runs", name, name, [run])
    for key, preset in presets.items():
        runs = list(preset["runs"].values())
        preset["card"] = write("experiments", key, preset["label"], runs) if len(runs) > 1 else runs[0]["card"]
    for key, comp in (comparisons or {}).items():
        comp["card"] = write("comparisons", key, comp["label"], comp["runs"], highlight=comp.get("highlight"))
    if missing_png:
        print("SVG cards ready. Install rsvg-convert for static PNGs or download PNGs in the browser.", file=sys.stderr)
