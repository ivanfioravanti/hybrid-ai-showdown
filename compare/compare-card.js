"use strict";

const INK = "#eff4ff";
const MUTED = "#97a9c4";
const LINE = "#28354b";
const CYAN = "#49dff4";
const LILAC = "#bd9bff";
const GOLD = "#ffcc68";
const MINT = "#53e5b0";
const RED = "#ff7d8e";
const COLORS = {"local-only": CYAN, hybrid: LILAC, "frontier-only": GOLD, run: INK};
const TRACK_NAMES = {"local-only": "Local-Only", hybrid: "Hybrid", "frontier-only": "Frontier-Only", run: "Run"};
const DASH = "—";

const byId = id => document.getElementById(id);
const esc = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const fmt = n => Number(n).toLocaleString("en-US");
function fmtWall(run) {
  const raw = run.meta?.elapsed_seconds;
  if (raw == null) return DASH;
  const s = Math.round(raw);
  if (s >= 3600) return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
  return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}

function svgText(x, y, value, size = 24, color = INK, {bold = false, mono = false, end = false, anchor = null, limit = 0} = {}) {
  let str = String(value);
  if (limit && str.length > limit) str = str.slice(0, limit - 1) + "…";
  const font = mono ? "Menlo, DejaVu Sans Mono, monospace" : "Avenir Next, Avenir, Trebuchet MS, sans-serif";
  const align = anchor || (end ? "end" : "start");
  return `<text x="${x}" y="${y}" fill="${color}" font-family="${font}" font-size="${size}" font-weight="${bold ? 700 : 400}" text-anchor="${align}">${esc(str)}</text>`;
}

function svgRect(x, y, w, h, color = LINE, radius = 0) {
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${radius}" fill="${color}"/>`;
}

function checkpointOf(run) {
  const hay = `${run.run || ""} ${run.meta?.checkpoint || ""} ${run.meta?.worker_checkpoint || ""}`;
  if (hay.includes("1214")) return "1214";
  if (hay.includes("1017")) return "1017";
  const allModels = [
    ...(run.phases || []).map(p => p.model || ""),
    ...(run.tokens?.local?.models || []),
    run.meta?.model || "",
  ].join(" ");
  if (allModels.includes("deepseek-v4.1-flash")) return "1017";
  return null;
}

function formatModelName(name, run) {
  const short = String(name || "").split("/").pop();
  if (short === "deepseek-v4.1-flash") {
    const ckpt = checkpointOf(run);
    if (ckpt) return `${short}-${ckpt}`;
  }
  return short;
}

function compactModelsLabel(run) {
  const names = run.phases?.length
    ? [...new Set(run.phases.map(p => formatModelName(p.model, run)))]
    : [...(run.tokens.local.models || []), ...(run.tokens.frontier.models || [])].map(m => formatModelName(m, run));
  let joined = names.join(" + ") || formatModelName(run.meta?.model, run) || "Model unreported";
  if (joined.length > 39) joined = joined.replaceAll("gemini-4-neon", "neon");
  return joined;
}

function modelsLabel(run) {
  if (run.phases?.length) {
    return [...new Set(run.phases.map(p => `${formatModelName(p.model, run)} (${p.effort || "default"})`))].join(" + ");
  }
  const names = [...(run.tokens.local.models || []), ...(run.tokens.frontier.models || [])]
    .map(m => formatModelName(m, run));
  return names.join(" + ") || formatModelName(run.meta?.model, run) || "Model unreported";
}

function trackTitle(run) {
  if (run.phases?.length === 2) {
    const [worker, director] = run.phases;
    const sameModel = worker.model === director.model;
    const sameEffort = worker.effort === director.effort;
    if (sameModel && !sameEffort && director.effort) {
      return director.effort[0].toUpperCase() + director.effort.slice(1) + " orchestrator";
    }
    if (run.track === "run" && director.effort) {
      return director.effort[0].toUpperCase() + director.effort.slice(1) + (sameModel && sameEffort ? " only" : " orchestrator");
    }
  }
  return TRACK_NAMES[run.track] || "Run";
}

function rowTitle(run, duplicateTrack, mixedCheckpoints = false) {
  const base = run.track === "hybrid" && mixedCheckpoints ? "Hybrid" : trackTitle(run);
  if (!duplicateTrack && !mixedCheckpoints) return base;
  const ckpt = mixedCheckpoints ? checkpointOf(run) : null;
  const effort = run.phases?.length === 2 ? run.phases[0].effort : run.reasoning_effort;
  if (run.track === "local-only" || run.track === "hybrid") {
    const parts = [ckpt, effort].filter(Boolean);
    if (parts.length) return `${base} · ${parts.join("-")}`;
  }
  if (run.track === "frontier-only" && duplicateTrack) {
    const mode = String(run.meta?.mode || "");
    return (mode === "agy-3phase" || mode === "codex-3phase") ? "Frontier · matched" : "Frontier · interactive";
  }
  return base;
}

function levelColor(level) {
  if (!level) return LINE;
  return level.passed ? MINT : level.solvable ? GOLD : RED;
}

function runLevels(run) {
  const map = new Map((run.verify?.levels || []).map(l => [l.id, l]));
  return Array.from({length: 15}, (_, i) => map.get(i + 1) || null);
}

function tokenBar(run, x, y, width, maximum) {
  const parts = [svgRect(x, y, width, 12)];
  if (maximum) {
    const local = Math.round(width * run.tokens.local.active_tokens / maximum);
    const total = Math.round(width * run.tokens.active_total / maximum);
    if (local > 0) parts.push(svgRect(x, y, local, 12, CYAN));
    if (total > local) parts.push(svgRect(x + local, y, total - local, 12, LILAC));
  }
  return parts;
}

function legend(x, y) {
  const parts = [];
  let cx = x;
  for (const [label, color] of [["Passed", MINT], ["Solvable only", GOLD], ["Unsolvable", RED], ["Missing", LINE]]) {
    parts.push(svgRect(cx, y - 16, 16, 16, color, 3));
    parts.push(svgText(cx + 25, y, label, 21, MUTED));
    cx += label.length * 11 + 55;
  }
  return parts;
}

function pickBestValue(runs) {
  const scored = runs.filter(r => r.verify && r.verify.campaignScore > 0);
  if (!scored.length) return null;
  const sorted = [...scored].sort((a, b) => {
    const scoreDiff = (b.verify.campaignScore || 0) - (a.verify.campaignScore || 0);
    if (scoreDiff !== 0) return scoreDiff;
    const uiDiff = Number(b.has_game_html) - Number(a.has_game_html);
    if (uiDiff !== 0) return uiDiff;
    const costA = a.tokens.total_cost_usd ?? Infinity;
    const costB = b.tokens.total_cost_usd ?? Infinity;
    if (costA !== costB) return costA - costB;
    return (a.tokens.active_total || Infinity) - (b.tokens.active_total || Infinity);
  });
  return sorted[0]?.run || null;
}

function renderComparisonSvg(brand, label, runs, highlightId) {
  const tag = runs.length === 1 ? trackTitle(runs[0]) : runs.length > 3 ? `${runs.length} runs` : `${runs.length} tracks`;
  const maximum = Math.max(1, ...runs.map(r => r.tokens.active_total || 0));
  const compact = runs.length > 3;
  const trackCounts = runs.reduce((acc, r) => ((acc[r.track] = (acc[r.track] || 0) + 1), acc), {});
  const distinctCkpts = new Set(runs.map(checkpointOf).filter(Boolean));
  const mixedCkpts = distinctCkpts.size > 1;
  const foRun = runs.find(r => r.track === "frontier-only" && r.has_usage && r.tokens.total_cost_usd > 0);
  const foCost = foRun ? foRun.tokens.total_cost_usd : null;

  const titleSize = Math.min(78, Math.floor(1960 / Math.max(Math.min(label.length, 50), 1)));
  const parts = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">',
    svgRect(0, 0, 1600, 900, "#0b1427"),
    '<path d="M64 94L91 46H106L79 94Z" fill="#49dff4"/>' +
      '<path d="M86 94L109 53L117 67L102 94Z" fill="#bd9bff"/>' +
      '<path d="M109 94L120 74L132 94Z" fill="#ffcc68"/>',
    svgText(154, 84, brand, 33, INK, {bold: true, limit: 25}),
    svgText(1536, 83, "Hybrid Combos   /   " + tag, 29, INK, {end: true}),
    svgText(60, 186, label, titleSize, INK, {bold: true, limit: 50}),
  ];

  const headerY = compact ? 264 : 273;
  for (const [x, col, isEnd] of [
    [64, compact ? "Run and model" : "Track and model", false],
    [500, "Score", false],
    [686, "Levels passed", false],
    [982, "Active tokens", false],
    [1198, "Wall time", false],
    [1536, "Cloud cost", true],
  ]) {
    parts.push(svgText(x, headerY, col, compact ? 23 : 25, MUTED, {end: isEnd}));
  }

  const startY = compact ? 290 : 301;
  const span = compact ? 480 : 464;
  const height = Math.floor(span / runs.length);

  runs.forEach((run, i) => {
    const rowTop = startY + i * height;
    const v = run.verify;
    const t = run.tokens;
    const isHi = Boolean(highlightId && run.run === highlightId);
    parts.push(svgRect(64, rowTop, 1472, 2));
    if (isHi) {
      parts.push(svgRect(64, rowTop + 4, 1472, height - 8, "#142744", 10));
      parts.push(svgRect(64, rowTop + 4, 6, height - 8, MINT, 3));
    }

    const title = rowTitle(run, trackCounts[run.track] > 1, mixedCkpts);
    const ui = run.replays ? `${run.replays.passed}/${run.replays.tested} replays` : (run.has_game_html ? "UI built" : "UI missing");
    const tokens = run.has_usage ? fmt(t.active_total) : DASH;
    const wall = fmtWall(run);
    const costVal = t.total_cost_usd;
    const cost = run.has_usage && costVal != null ? "$" + costVal.toFixed(4) : DASH;

    if (compact) {
      const lx = isHi ? 84 : 64;
      const cy = rowTop + Math.floor((height - 76) / 2);
      parts.push(svgText(lx, cy + 32, title, 29, COLORS[run.track] || INK, {bold: true}));
      if (isHi) {
        const bx = Math.min(lx + title.length * 15 + 20, 368);
        parts.push(svgRect(bx, cy + 7, 138, 28, "#123b33", 14));
        parts.push(svgText(bx + 69, cy + 26, "BEST CHOICE", 13.5, MINT, {bold: true, mono: true, anchor: "middle"}));
      }
      parts.push(svgText(lx, cy + 63, compactModelsLabel(run), 16.5, MUTED, {mono: true, limit: 40}));
      parts.push(svgText(500, cy + 34, v ? `${v.campaignScore}/100` : DASH, 30, isHi && v?.campaignScore === 100 ? MINT : INK, {bold: true}));
      parts.push(svgText(500, cy + 64, ui, 18, MUTED));
      parts.push(svgText(686, cy + 32, v ? `${v.passedCount}/15` : DASH, 29, INK, {bold: true}));
      runLevels(run).forEach((lvl, k) => {
        parts.push(svgRect(686 + k * 17 + Math.floor(k / 5) * 6, cy + 47, 13, 17, levelColor(lvl), 2));
      });
      parts.push(svgText(982, cy + 34, tokens, Math.min(29, Math.floor(290 / tokens.length)), INK, {bold: true}));
      parts.push(...tokenBar(run, 982, cy + 52, 180, maximum));
      parts.push(svgText(1198, cy + 35, wall, 27, INK, {bold: true}));
      const rx = isHi ? 1520 : 1536;
      parts.push(svgText(rx, cy + 36, cost, Math.min(30, Math.floor(250 / cost.length)), isHi ? MINT : INK, {end: true, bold: true}));
      if (isHi && foCost && costVal != null && costVal > 0 && costVal < foCost) {
        parts.push(svgText(rx, cy + 64, `${(foCost / costVal).toFixed(1)}× cheaper`, 18, MINT, {end: true, bold: true}));
      }
    } else {
      const y = rowTop + Math.floor((height - 154) / 2);
      const lx = isHi ? 84 : 64;
      parts.push(svgText(lx, y + 61, title, 40, COLORS[run.track] || INK, {bold: true}));
      if (isHi) {
        const bx = Math.min(lx + title.length * 22 + 20, 360);
        parts.push(svgRect(bx, y + 32, 148, 30, "#123b33", 15));
        parts.push(svgText(bx + 74, y + 53, "BEST CHOICE", 15, MINT, {bold: true, mono: true, anchor: "middle"}));
      }
      modelsLabel(run).split(" + ").slice(0, 2).forEach((m, j) => {
        parts.push(svgText(lx, y + 99 + j * 30, m, 20, MUTED, {mono: true, limit: 36}));
      });
      parts.push(svgText(500, y + 62, v ? `${v.campaignScore}/100` : DASH, 34, isHi && v?.campaignScore === 100 ? MINT : INK, {bold: true}));
      parts.push(svgText(500, y + 107, ui, 23, MUTED));
      parts.push(svgText(686, y + 62, v ? `${v.passedCount}/15` : DASH, 34, INK, {bold: true}));
      runLevels(run).forEach((lvl, k) => {
        parts.push(svgRect(686 + k * 17 + Math.floor(k / 5) * 6, y + 89, 13, 20, levelColor(lvl), 2));
      });
      parts.push(svgText(982, y + 62, tokens, Math.min(36, Math.floor(340 / tokens.length)), INK, {bold: true}));
      parts.push(...tokenBar(run, 982, y + 93, 180, maximum));
      parts.push(svgText(1198, y + 62, wall, 32, INK, {bold: true}));
      const rx = isHi ? 1520 : 1536;
      parts.push(svgText(rx, y + 62, cost, Math.min(34, Math.floor(270 / cost.length)), isHi ? MINT : INK, {end: true, bold: true}));
      if (isHi && foCost && costVal != null && costVal > 0 && costVal < foCost) {
        parts.push(svgText(rx, y + 98, `${(foCost / costVal).toFixed(1)}× cheaper`, 20, MINT, {end: true, bold: true}));
      }
    }
  });

  parts.push(svgRect(64, compact ? 774 : 770, 1472, 2));
  parts.push(...legend(64, 838));
  parts.push(svgText(1102, 838, "■ Local", 23, CYAN, {mono: true}));
  parts.push(svgText(1270, 838, "■ Frontier", 23, LILAC, {mono: true}));
  parts.push("</svg>");
  return parts.join("\n");
}

function collectRuns(report) {
  const map = new Map();
  for (const [, exp] of report.experiments) {
    for (const run of Object.values(exp.runs)) {
      if (!map.has(run.run)) map.set(run.run, run);
    }
  }
  return map;
}

async function boot() {
  const report = await loadReport();
  const brand = report.brand || report.game || "PRISM HYBRID";
  const allRuns = collectRuns(report);
  if (allRuns.size < 2) {
    byId("notice").textContent = "Add at least two runs under runs/ and run python3 tools/metrics.py report.";
    return;
  }

  const quickPresets = [
    {
      id: "matched-flagship",
      label: "Matched Harness: ds41-1214 vs Hybrid vs Frontier",
      title: "Matched Harness: ds41-1214 vs Hybrid vs Frontier",
      runs: ["local-only-ds41-1214-max", "hybrid-ds41-1214-neonmed-max", "frontier-only-neonmed", "frontier-only"],
      highlight: "hybrid-ds41-1214-neonmed-max",
    },
    {
      id: "ds41-1017-vs-1214",
      label: "ds41-1017 vs ds41-1214 + Both Frontier Baselines",
      title: "DeepSeek 1017 vs 1214 Hybrid Comparison",
      runs: ["hybrid", "hybrid-ds41-1214-low", "hybrid-ds41-1214-max", "hybrid-ds41-1214-neonmed-max", "frontier-only", "frontier-only-neonmed"],
      highlight: "hybrid-ds41-1214-neonmed-max",
    },
    {
      id: "hybrid-sweep-fo",
      label: "ds41-1017 Hybrid: none · low · high · max + Frontier",
      title: "ds41-1017 Hybrid sweep / Neon-high",
      runs: ["hybrid-none", "hybrid-low", "hybrid-high", "hybrid", "frontier-only"],
      highlight: "hybrid",
    },
    {
      id: "hybrid-sweep",
      label: "ds41-1017 Hybrid only (none · low · high · max)",
      title: "ds41-1017 Hybrid sweep · Max wins",
      runs: ["hybrid-none", "hybrid-low", "hybrid-high", "hybrid"],
      highlight: "hybrid",
    },
    {
      id: "local-sweep",
      label: "ds41-1017 Local-Only (none · low · high · max)",
      title: "ds41-1017 Local-Only sweep",
      runs: ["local-only-none", "local-only-low", "local-only-high", "local-only"],
      highlight: "local-only-high",
    },
    {
      id: "best-tracks",
      label: "Best of each track",
      title: "Best Local vs Hybrid Max vs Frontier",
      runs: ["local-only-high", "hybrid", "frontier-only"],
      highlight: "hybrid",
    },
  ].map(p => ({...p, runs: p.runs.filter(id => allRuns.has(id))})).filter(p => p.runs.length >= 2);

  const params = new URLSearchParams(location.search);
  const urlRuns = (params.get("runs") || "").split(",").map(s => s.trim()).filter(id => allRuns.has(id));
  let selected = urlRuns.length >= 2 ? urlRuns.slice(0, 6) : (quickPresets[0]?.runs || [...allRuns.keys()].slice(0, 4));
  let titleValue = params.get("title") || (urlRuns.length >= 2 ? "Multi-run comparison" : (quickPresets[0]?.title || "Multi-run comparison"));
  let highlightMode = params.has("highlight") ? params.get("highlight") : "auto";
  let currentSvg = "";

  const titleInput = byId("card-title");
  const highlightSelect = byId("highlight-pick");
  const picker = byId("run-picker");
  const presetsEl = byId("presets");

  titleInput.value = titleValue;

  presetsEl.innerHTML = quickPresets.map(p =>
    `<button type="button" class="preset-pill" data-preset="${esc(p.id)}">${esc(p.label)}</button>`
  ).join("");

  presetsEl.onclick = e => {
    const btn = e.target.closest("[data-preset]");
    if (!btn) return;
    const p = quickPresets.find(x => x.id === btn.dataset.preset);
    if (!p) return;
    selected = [...p.runs];
    titleValue = p.title;
    titleInput.value = titleValue;
    highlightMode = p.highlight || "auto";
    render();
  };

  function syncUrl() {
    const next = new URLSearchParams();
    next.set("runs", selected.join(","));
    if (titleValue.trim()) next.set("title", titleValue.trim());
    if (highlightMode !== "auto") next.set("highlight", highlightMode);
    history.replaceState(null, "", `?${next.toString()}`);
  }

  function renderControls() {
    byId("selected-count").textContent = String(selected.length);
    const activeRuns = selected.map(id => allRuns.get(id)).filter(Boolean);

    // Highlight dropdown
    const prev = highlightMode;
    highlightSelect.innerHTML = "";
    highlightSelect.add(new Option("Auto (best score & lowest cost)", "auto"));
    highlightSelect.add(new Option("None", "none"));
    for (const r of activeRuns) {
      const lbl = r.reasoning_effort ? `${r.run} (${r.reasoning_effort})` : r.run;
      highlightSelect.add(new Option(lbl, r.run));
    }
    if (prev !== "auto" && prev !== "none" && !selected.includes(prev)) {
      highlightMode = "auto";
    }
    highlightSelect.value = highlightMode;

    // Run list grouped nicely: hybrid, local-only, frontier-only
    const order = ["hybrid", "local-only", "frontier-only", "run"];
    const sortedAll = [...allRuns.values()].sort((a, b) => {
      const td = order.indexOf(a.track) - order.indexOf(b.track);
      if (td !== 0) return td;
      return a.run.localeCompare(b.run);
    });

    picker.innerHTML = sortedAll.map(r => {
      const checked = selected.includes(r.run);
      const disabled = !checked && selected.length >= 6;
      const v = r.verify;
      const cost = r.has_usage && r.tokens.total_cost_usd != null ? "$" + r.tokens.total_cost_usd.toFixed(2) : "—";
      const ckpt = checkpointOf(r);
      const modelTag = ckpt ? `ds41-${ckpt} · ` : "";
      const meta = `${modelTag}${v ? v.campaignScore + "/100" : "—"} · ${fmtWall(r)} · ${cost}`;
      return `<label class="run-opt ${r.track} ${checked ? "is-checked" : ""} ${disabled ? "is-disabled" : ""}">
        <input type="checkbox" value="${esc(r.run)}" ${checked ? "checked" : ""} ${disabled ? "disabled" : ""}>
        <span class="run-opt-body"><strong>${esc(r.run)}</strong><small>${esc(meta)}</small></span>
      </label>`;
    }).join("");

    for (const btn of presetsEl.querySelectorAll("[data-preset]")) {
      const p = quickPresets.find(x => x.id === btn.dataset.preset);
      const match = p && p.runs.length === selected.length && p.runs.every((id, idx) => id === selected[idx]);
      btn.classList.toggle("active", Boolean(match));
    }
  }

  function render() {
    renderControls();
    const runs = selected.map(id => allRuns.get(id)).filter(Boolean);
    const host = byId("svg-host");
    const canExport = runs.length >= 2;
    byId("download-png").disabled = !canExport;
    byId("download-svg").disabled = !canExport;
    byId("copy-link").disabled = !canExport;
    if (!canExport) {
      host.innerHTML = `<div class="svg-empty">Select at least 2 runs on the right to preview your comparison card.</div>`;
      currentSvg = "";
      return;
    }
    const hi = highlightMode === "none" ? null : (highlightMode === "auto" ? pickBestValue(runs) : highlightMode);
    currentSvg = renderComparisonSvg(brand, titleValue.trim() || "Multi-run comparison", runs, hi);
    host.innerHTML = currentSvg;
    syncUrl();
  }

  picker.onchange = e => {
    const box = e.target.closest("input[type=checkbox]");
    if (!box) return;
    if (box.checked) {
      if (!selected.includes(box.value) && selected.length < 6) selected.push(box.value);
    } else {
      selected = selected.filter(id => id !== box.value);
    }
    render();
  };

  titleInput.oninput = () => {
    titleValue = titleInput.value;
    render();
  };

  highlightSelect.onchange = () => {
    highlightMode = highlightSelect.value;
    render();
  };

  byId("clear-runs").onclick = () => {
    selected = [];
    render();
  };

  byId("download-svg").onclick = () => {
    if (!currentSvg) return;
    const blob = new Blob([currentSvg], {type: "image/svg+xml;charset=utf-8"});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `prism-compare-${selected.join("-")}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };

  byId("download-png").onclick = async () => {
    if (!currentSvg) return;
    const blob = new Blob([currentSvg], {type: "image/svg+xml;charset=utf-8"});
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.src = url;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = 3200;
    canvas.height = 1800;
    const ctx = canvas.getContext("2d");
    ctx.scale(2, 2);
    ctx.drawImage(img, 0, 0, 1600, 900);
    URL.revokeObjectURL(url);
    const a = document.createElement("a");
    a.href = canvas.toDataURL("image/png");
    a.download = `prism-compare-${selected.join("-")}.png`;
    a.click();
  };

  byId("copy-link").onclick = async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      const btn = byId("copy-link");
      btn.textContent = "Copied!";
      setTimeout(() => { btn.textContent = "Copy link"; }, 1600);
    } catch {
      prompt("Copy link:", location.href);
    }
  };

  byId("notice").hidden = true;
  byId("studio").hidden = false;
  render();
}

boot().catch(error => {
  console.error(error);
  byId("notice").textContent = "Couldn’t load results. Run python3 tools/metrics.py report and open this page through a static server.";
});
