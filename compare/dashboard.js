"use strict";

const byId = id => document.getElementById(id);
const fmt = n => n.toLocaleString("en-US");
const money = n => n == null ? "—" : "$" + n.toFixed(4);
const duration = seconds => {
  if (seconds == null) return "—";
  const s = Math.round(seconds);
  if (s >= 3600) return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
  return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
};
const replays = run => run.replays ? `${run.replays.passed}/${run.replays.tested} replays` : "";
const esc = value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const trackNames = {"local-only": "Local-Only", hybrid: "Hybrid", "frontier-only": "Frontier-Only", run: "Run"};
const track = run => {
  if (!run.phases) return trackNames[run.track];
  const [worker, director] = run.phases;
  const same = worker.model === director.model && worker.effort === director.effort;
  const effort = same ? worker.effort : director.effort;
  return effort ? effort[0].toUpperCase() + effort.slice(1) + (same ? " only" : " orchestrator") : trackNames[run.track];
};
const models = run => run.phases
  ? [...new Set(run.phases.map(p => `${p.model} (${p.effort})`))].join(" + ")
  : [...run.tokens.local.models, ...run.tokens.frontier.models].join(" + ") || run.meta.model || "";
const levelAt = (run, id) => run.verify?.levels.find(level => level.id === id);
const cardLink = run => `<a class="card-link" href="${run.card}" aria-label="X card for ${esc(run.run)}">X card</a>`;
const table = (headers, rows) => `<table><thead><tr>${headers.map(h => `<th scope="col">${h}</th>`).join("")}
  </tr></thead><tbody>${rows.join("")}</tbody></table>`;

function renderCampaign(runs, selected) {
  const maximum = Math.max(1, ...runs.flatMap(run => (run.verify?.levels || []).map(l => l.minMoves || 0)));
  function tile(run, id) {
    const l = levelAt(run, id);
    const state = !l ? "missing" : l.passed ? "pass" : l.solvable ? "warn" : "fail";
    const par = l?.solvable ? l.minMoves : l ? "×" : "–";
    const caption = `${track(run)}, level ${id}, ${l ? l.title : "missing"}`;
    return `<button class="tile ${state}" data-level="${id}" aria-pressed="false"
      style="--height:${100 * (l?.minMoves || 0) / maximum}%"
      title="${esc(caption)}" aria-label="${esc(caption)}, ${state}, par ${par}">${par}</button>`;
  }
  byId("campaign").innerHTML = `
    <div class="campaign-row"><span>Track</span><span>Score / 100</span><span>Spatial vaults</span>
      <span>Optics &amp; portals</span><span>Patrol synthesis</span><span>Share</span></div>
    ${runs.map(run => `
      <div class="campaign-row ${run.track}">
        <div class="identity"><a href="#game-${run.run}"><strong>${esc(track(run))}</strong></a><small>${esc(models(run))}${run.meta.elapsed_seconds != null ? ` · ${duration(run.meta.elapsed_seconds)}` : ""}</small></div>
        <div class="score">${run.verify ? `${run.verify.campaignScore}<small>${run.verify.passedCount}/15 passed</small>` : "—"}</div>
        ${[1,6,11].map(start => `<div class="chapter">${Array.from({length: 5}, (_, i) => tile(run, start + i)).join("")}</div>`).join("")}
        ${cardLink(run)}
      </div>`).join("")}`;
  byId("campaign").onclick = event => {
    const tile = event.target.closest(".tile");
    if (!tile) return;
    const id = tile.getAttribute("aria-pressed") === "true" ? null : Number(tile.dataset.level);
    for (const other of document.querySelectorAll(".tile")) {
      other.setAttribute("aria-pressed", String(Number(other.dataset.level) === id));
    }
    byId("inspection").innerHTML = id ? `<h3>Level ${id}</h3>` + runs.map(run => {
      const l = levelAt(run, id);
      const result = l ? [
        l.title, l.solvable ? `par ${l.minMoves}` : "unsolvable",
        Number.isFinite(l.botWinRate) && `bot wins ${Math.round(l.botWinRate * 100)}%`,
        l.passed ? "passed" : l.failures.join(", ")
      ].filter(Boolean).join(" / ") : "No verification result";
      return `<p class="${run.track}"><strong>${esc(track(run))}</strong> &nbsp; ${esc(result)}</p>`;
    }).join("") : "";
  };

  const lo = selected.runs[selected.comparison.baseline || "local-only"], hy = selected.runs.hybrid;
  const delta = selected.comparison.quality_delta;
  const parts = [];
  if (delta != null) {
    const unit = Math.abs(delta) === 1 ? "point" : "points";
    const baseline = lo.phases ? "the solo run" : track(lo);
    parts.push(delta === 0 ? `tied ${baseline}` :
      `scored ${Math.abs(delta)} ${unit} ${delta > 0 ? "above" : "below"} ${baseline}`);
  }
  if (lo?.tokens.active_total && hy?.tokens.active_total) {
    const pct = (hy.tokens.active_total / lo.tokens.active_total - 1) * 100;
    if (Math.abs(pct) >= 0.1) parts.push(`used ${Math.abs(pct).toFixed(1)}% ${pct > 0 ? "more" : "fewer"} active tokens`);
  }
  const subject = hy?.phases ? "The orchestrated run" : "Hybrid";
  byId("summary").textContent = parts.length ? `${subject} ${parts.join(" and ")}.` : "";
  const measured = runs.filter(r => r.phases);
  byId("stages").hidden = !measured.length;
  if (measured.length) {
    byId("stage-table").innerHTML = table(
      ["Run", "After workers", "Final", "Missing", "AI replays", "Worker tokens", "Orchestrator tokens", "Active tokens", "Time"],
      measured.map(r => `<tr><td>${esc(track(r))}</td>
        <td>${r.meta.forge_passed == null ? "—" : r.meta.forge_passed + "/15"}</td>
        <td>${r.verify ? r.verify.passedCount + "/15" : "—"}</td>
        <td>${r.verify ? Math.max(0, 15 - r.verify.totalLevels) : "—"}</td>
        <td>${r.replays ? r.replays.passed + "/" + r.replays.tested : "—"}</td>
        <td>${fmt(r.phases[0].active_tokens)}</td><td>${fmt(r.phases[1].active_tokens)}</td>
        <td>${fmt(r.tokens.active_total)}</td><td>${duration(r.meta.elapsed_seconds)}</td></tr>`));
  }
}

function renderMatrix(entries, selectedKey) {
  const unique = new Map();
  for (const [key, experiment] of entries) {
    for (const run of Object.values(experiment.runs)) {
      if (!unique.has(run.run)) unique.set(run.run, {run, keys: []});
      unique.get(run.run).keys.push(key);
    }
  }
  byId("count").textContent = `All runs (${unique.size})`;
  const rows = [...unique.values()].sort((a,b) => a.keys.length - b.keys.length);
  const max = Math.max(1, ...rows.map(({run}) => run.tokens.active_total));
  const plot = (label, first, second = null) => `
    <div class="plot ${second == null ? "" : "tokens"}">
      <i><b style="width:${first}%"></b>${second == null ? "" : `<b style="width:${second}%"></b>`}</i>
      <span>${label}</span>
    </div>`;

  const picked = new Set();
  const compareBtn = byId("compare-selected");
  const sweepBtn = byId("pick-hybrid-sweep");
  const updatePicked = () => {
    if (!compareBtn) return;
    compareBtn.textContent = `Compare selected (${picked.size})`;
    compareBtn.disabled = picked.size < 2;
    for (const box of byId("matrix").querySelectorAll("input[data-pick]")) {
      box.checked = picked.has(box.dataset.pick);
      box.disabled = !box.checked && picked.size >= 6;
      box.closest("tr")?.classList.toggle("picked", box.checked);
    }
  };
  if (compareBtn) {
    compareBtn.onclick = () => {
      if (picked.size < 2) return;
      location.href = "compare-card.html?runs=" + encodeURIComponent([...picked].join(","));
    };
  }
  if (sweepBtn) {
    sweepBtn.onclick = () => {
      picked.clear();
      for (const id of ["hybrid-none", "hybrid-low", "hybrid-high", "hybrid", "frontier-only"]) {
        if (unique.has(id)) picked.add(id);
      }
      updatePicked();
    };
  }

  byId("matrix").innerHTML = table(
    ["Pick", "Experiment", "Run", "Score / 100", "Passed", "Game UI", "Active tokens", "Wall time", "Cloud cost", "Share"],
    rows.map(({run, keys}) => {
      const active = keys.includes(selectedKey);
      const key = active ? selectedKey : keys[0];
      const t = run.tokens, v = run.verify;
      return `<tr class="${run.track} ${active ? "active" : ""}">
        <td class="pick-cell"><input type="checkbox" data-pick="${esc(run.run)}" aria-label="Select ${esc(run.run)} for comparison"></td>
        <td class="exp-cell">${keys.length > 1 ? "Shared" : `<a href="?experiment=${key}">${key}</a>`}</td>
        <td class="name"><a href="?experiment=${key}&amp;run=${run.run}#game-${run.run}">${run.run}</a></td>
        <td>${v ? plot(v.campaignScore, v.campaignScore) : "—"}</td>
        <td>${v ? v.passedCount + "/15" : "—"}</td>
        <td>${replays(run) || (run.has_game_html ? "Built" : "Missing")}</td>
        <td>${run.has_usage ? plot(fmt(t.active_total), 100*t.local.active_tokens/max, 100*t.frontier.active_tokens/max) : "—"}</td>
        <td>${duration(run.meta.elapsed_seconds)}</td><td>${run.has_usage ? money(t.total_cost_usd) : "—"}</td><td>${cardLink(run)}</td>
      </tr>`;
    }));
  byId("matrix").onclick = event => {
    const cell = event.target.closest("td.pick-cell");
    if (!cell || event.target.matches("input")) return;
    const box = cell.querySelector("input[data-pick]");
    if (box && !box.disabled) {
      box.checked = !box.checked;
      box.dispatchEvent(new Event("change", {bubbles: true}));
    }
  };
  byId("matrix").onchange = event => {
    const box = event.target.closest("input[data-pick]");
    if (!box) return;
    if (box.checked) picked.add(box.dataset.pick);
    else picked.delete(box.dataset.pick);
    updatePicked();
  };
  updatePicked();
}

function build(run) {
  const path = `../runs/${run.run}/`;
  const failed = run.replays?.tested > 0 && run.replays.passed === 0;
  const v = run.verify, engine = run.tokens.local.by_role["local-orchestrator-engine"] || run.tokens.frontier.by_role["orchestrator-engine"];
  const elapsed = run.meta.elapsed_seconds;
  const info = [
    v ? `${v.passedCount}/15 passed, ${v.solvableCount} solvable, average par ${v.avgPar}` : "Unverified",
    replays(run),
    elapsed != null ? `wall ${duration(elapsed)}` : "",
    run.tokens.frontier_leverage_ratio ? `${run.tokens.active_frontier_share_pct}% frontier tokens` : ""
  ].filter(Boolean);
  return `<article id="game-${run.run}" class="build ${run.track}">
    <div class="build-head">
      <div><h3>${esc(track(run))} <span>${run.run}</span></h3><small>${esc(info.join(" / "))}</small></div>
      ${run.has_game_html ? `<a href="${path}" target="_blank" rel="noopener">${failed ? "Open original game" : "Open game"}</a>` : ""}
    </div>
    ${failed ? `<div class="build-info">
      <h3>0 of ${run.replays.tested} replays passed</h3>
      <p>None of the tested solutions won at the optimal move count in this game. Open the original game to inspect the build or view the replay checks below.</p>
    </div>` : run.has_game_html ? `<div class="stage"><iframe loading="lazy" src="${path}index.html" title="${run.run}"></iframe></div>` : `
      <div class="build-info">
        <h3>No playable build</h3>
        <p>${run.run} has no game HTML. ${v ? "You can still inspect the verified levels." : ""}</p>
        ${engine ? `<p>The UI phase used ${fmt(engine.total_tokens)} tokens in ${engine.calls} attempts,
          including ${fmt(engine.reasoning_tokens)} reasoning tokens.</p>` : ""}
      </div>`}
    <div class="links">
      ${run.has_levels_json ? `<a href="${path}levels.json">Levels</a>` : ""}
      ${run.has_brief ? `<a href="${path}design_brief.json">Design brief</a>` : ""}
      ${run.has_usage ? `<a href="${path}metrics/tokens.jsonl">Token log</a>` : ""}
      ${run.replays ? `<a href="${path}metrics/replays.json">Replay checks</a>` : ""}
      ${cardLink(run)}
    </div>
  </article>`;
}

function renderUsage(runs, report, selectedRun) {
  const rows = [];
  for (const run of runs) {
    for (const tier of ["local", "frontier"]) {
      const t = run.tokens[tier];
      if (!t.calls) continue;
      rows.push(`<tr><td>${esc(track(run))} / ${tier}</td><td>${esc(t.models.join(", ") || "—")}</td>
        <td>${fmt(t.calls)}</td><td>${fmt(t.uncached_prompt_tokens)}</td><td>${fmt(t.completion_tokens)}</td>
        <td>${fmt(t.reasoning_tokens)}</td><td>${fmt(t.cached_tokens)}</td><td>${fmt(t.active_tokens)}</td>
        <td>${fmt(t.total_tokens)}</td><td>${t.avg_tok_per_sec || "—"}</td><td>${money(t.cost_usd)}</td></tr>`);
    }
  }
  byId("tokens").innerHTML = rows.length ? table(
    ["Track / tier", "Model", "Calls", "Uncached in", "Output", "Reasoning", "Cache read", "Active", "Total", "Tokens/s", "Cost"],
    rows) : "No token log for this experiment.";
  const frontier = runs.filter(run => run.frontier_turns.length);
  if (!frontier.length) return;
  byId("frontier").hidden = false;
  const select = byId("turns");
  for (const run of frontier) select.add(new Option(run.run, run.run));
  select.value = (frontier.find(r => r.run === selectedRun) || frontier.find(r => r.track === "frontier-only") || frontier[0]).run;
  select.onchange = () => {
    const run = frontier.find(r => r.run === select.value);
    const pricing = report.pricing_usd_per_1m;
    const [model] = run.tokens.frontier.models;
    const rate = pricing[Object.keys(pricing).find(key => model?.toLowerCase().includes(key.toLowerCase()))] || pricing.default;
    const priced = run.tokens.frontier.cost_usd != null;
    byId("rates").textContent = !priced ? "The provider reported tokens without a dollar cost." :
      rate && run.tokens.frontier.models.length === 1 ?
      `${model} costs $${rate.input} for input, $${rate.cached ?? rate.input * 0.25} for cache reads and $${rate.output} for output per million tokens.` : "";
    const totals = [0,0,0,0,0,0,0];
    const cells = items => items.map((n, i) => `<td>${i < 3 ? fmt(n) : money(n)}</td>`).join("");
    const rows = run.frontier_turns.map(t => {
      const values = [t.uncached_in,t.cached_tokens,t.output_tokens,t.cost_input_usd,t.cost_cached_usd,t.cost_output_usd,t.cost_usd];
      values.forEach((n,i) => { totals[i] = n == null || totals[i] == null ? null : totals[i] + n; });
      const label = t.effort ? `${t.action} (${t.effort})` : t.action;
      return `<tr><td>${t.turn}</td><td class="name">${esc(label)}</td>${cells(values)}<td>${money(totals[6])}</td></tr>`;
    });
    rows.push(`<tr><td>Total</td><td>${fmt(totals[0] + totals[2])} active tokens</td>${cells(totals)}<td>${money(totals[6])}</td></tr>`);
    byId("prices").innerHTML = table(
      ["Turn", "Action", "Uncached in", "Cache read", "Output", "Input $", "Cache $", "Output $", "Price", "Cumulative"], rows);
    byId("prices").scrollTop = 0;
  };
  select.onchange();
}

async function boot() {
  const report = await loadReport();
  const entries = report.experiments;
  if (!entries.length) {
    byId("notice").textContent = "Add a result under runs/ and run python3 tools/metrics.py report to see it here.";
    return;
  }
  const params = new URLSearchParams(location.search);
  const requested = params.get("experiment") || params.get("preset");
  const run = params.get("run");
  const contains = ([, p]) => Object.values(p.runs).some(r => r.run === run);
  const [key, selected] = entries.find(entry => entry[0] === requested && (!run || contains(entry))) ||
    entries.find(entry => entry[0] === report.default_preset && contains(entry)) ||
    entries.find(contains) || entries.find(([id]) => id === report.default_preset) || entries[0];
  const runs = Object.values(selected.runs);
  const choose = byId("choose");
  for (const [id, exp] of entries) choose.add(new Option(exp.label, id));
  choose.value = key;
  choose.onchange = () => { location.search = "?experiment=" + choose.value; };
  document.title = `${selected.label} | ${report.game} AI Showdown`;
  byId("experiment").textContent = selected.label;
  byId("comparison").href = selected.card;
  if (runs.length === 1) byId("comparison").textContent = "Run X card";
  document.querySelectorAll(".current").forEach(a => a.textContent = selected.label);
  renderCampaign(runs, selected);
  renderMatrix(entries, key);
  byId("builds").innerHTML = runs.map(build).join("");
  // Give fixed-width games room for their controls in narrow comparison columns.
  const fitGames = new ResizeObserver(entries => {
    for (const {target, contentRect} of entries) {
      const frame = target.querySelector("iframe");
      const scale = Math.min(1, contentRect.width / frame.offsetWidth);
      frame.style.transform = `scale(${scale})`;
      target.style.height = `${frame.offsetHeight * scale}px`;
    }
  });
  document.querySelectorAll(".stage").forEach(stage => fitGames.observe(stage));
  renderUsage(runs, report, run);
  const unknown = (run && !runs.some(r => r.run === run)) || (requested && requested !== key);
  byId("notice").hidden = !unknown;
  if (unknown) byId("notice").textContent = "The requested result is unavailable. Choose an experiment below.";
  byId("results").hidden = false;
  if (location.hash) byId(location.hash.slice(1))?.scrollIntoView();
}

boot().catch(error => {
  console.error(error);
  byId("notice").textContent = "Couldn’t load results. Run python3 tools/metrics.py report and open /compare/ through a static server.";
});
