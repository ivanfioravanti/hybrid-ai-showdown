"use strict";

const byId = id => document.getElementById(id);
const esc = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const LS_BASE = "prism_studio_base_url";
const LS_PROVIDER = "prism_studio_provider_label";

let mode = "local-only";
let agyAvailable = false;
let codexAvailable = false;
let agyModels = [];
let activeJobId = null;
let pollTimer = null;

const FALLBACK_AGY_MODELS = [
  {id: "gemini-4-neon-high", label: "Gemini 4 Neon (High)"},
  {id: "gemini-4-neon-medium", label: "Gemini 4 Neon (Medium)"},
  {id: "gemini-4-neon-low", label: "Gemini 4 Neon (Low)"},
  {id: "gemini-4-neon-xhigh", label: "Gemini 4 Neon (XHigh)"},
  {id: "gemini-pro-orchestrator-neon", label: "Orchestrator (Neon)"},
  {id: "claude-opus-5-5-high", label: "Claude Opus 5.5 (High)"},
  {id: "claude-sonnet-5-5-high", label: "Claude Sonnet 5.5 (High)"},
];
const CODEX_MODELS = [
  {id: "gpt-6.3-astra", label: "GPT 6.3 Astra"},
  {id: "gpt-5", label: "GPT 5"},
];

function formatElapsed(sec) {
  const s = Math.max(0, Math.round(sec || 0));
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  if (h > 0) return `${h}h ${m % 60}m ${String(s % 60).padStart(2, "0")}s`;
  return `${m}m ${String(s % 60).padStart(2, "0")}s`;
}

function selectedEfforts() {
  return [...byId("effort-pills").querySelectorAll("input:checked")].map(el => el.value);
}

function buildRunName(m, tag, effort) {
  const clean = tag.trim().replace(/[^a-zA-Z0-9._-]+/g, "-").replace(/^-+|-+$/g, "");
  return [m, clean, effort].filter(Boolean).join("-");
}

function updatePreview() {
  const efforts = selectedEfforts();
  const tag = byId("run-tag").value;
  const host = byId("run-preview");
  if (!efforts.length) {
    host.innerHTML = `<span class="tag-warn">Pick at least one reasoning effort</span>`;
    return;
  }
  host.innerHTML = efforts.map(e => `<code class="run-chip">${esc(buildRunName(mode, tag, e))}</code>`).join("");
}

function refreshFrontierModels(resetSelection = false) {
  const cli = byId("frontier-cli").value;
  const list = cli === "agy" ? (agyModels.length ? agyModels : FALLBACK_AGY_MODELS) : CODEX_MODELS;
  const dl = byId("frontier-models");
  dl.innerHTML = list.map(m => `<option value="${esc(m.id)}">${esc(m.label || m.id)}</option>`).join("");
  if (resetSelection) {
    byId("orch-model").value = cli === "agy" ? "gemini-4-neon-high" : "gpt-6.3-astra";
    byId("orch-effort").value = cli === "agy" ? "high" : "medium";
  }
  syncOrchEffortDisabled();
}

function syncOrchEffortDisabled() {
  const cli = byId("frontier-cli").value;
  const modelVal = byId("orch-model").value.trim();
  const hasSuffix = cli === "agy" && /-(none|low|medium|high|xhigh|max)$/.test(modelVal);
  byId("orch-effort").disabled = mode === "frontier-only" || hasSuffix;
}

function setMode(next) {
  mode = next;
  for (const btn of byId("mode-tabs").querySelectorAll(".mode-tab")) {
    btn.classList.toggle("active", btn.dataset.mode === mode);
  }
  const needsOrch = mode === "hybrid" || mode === "frontier-only";
  byId("orch-fields").hidden = !needsOrch;
  syncOrchEffortDisabled();
  const localDisabled = mode === "frontier-only";
  byId("base-url").disabled = localDisabled;
  byId("model-select").disabled = localDisabled;
  byId("provider-label").disabled = localDisabled;
  byId("probe-btn").disabled = localDisabled;
  if (mode === "hybrid") byId("max-tokens").value = "32768";
  if (mode === "local-only") byId("max-tokens").value = "65536";
  updatePreview();
}

function suggestTagFromCheckpoint(checkpoint) {
  const m = String(checkpoint || "").match(/(\d{4})$/);
  if (m) return `ds41-${m[1]}`;
  return String(checkpoint || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 24);
}

async function probeServer(auto = false) {
  const baseUrl = byId("base-url").value.trim();
  const statusEl = byId("probe-status");
  if (!baseUrl) {
    if (!auto) statusEl.textContent = "Enter a base URL first (e.g. http://localhost:8000/v1).";
    return;
  }
  localStorage.setItem(LS_BASE, baseUrl);
  statusEl.textContent = "Probing /models…";
  statusEl.className = "probe-status";
  try {
    const resp = await fetch("/api/probe", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({base_url: baseUrl}),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || resp.statusText);
    const list = data.models || [];
    const dl = byId("detected-models");
    dl.innerHTML = list.map(m => `<option value="${esc(m.id)}">${esc(m.checkpoint)}</option>`).join("");
    if (list.length) {
      const first = list[0];
      byId("model-select").value = first.id;
      const ctx = first.max_model_len ? ` · ${Number(first.max_model_len).toLocaleString("en-US")} ctx` : "";
      statusEl.textContent = `Connected: ${first.checkpoint} (id: ${first.id}${ctx})`;
      statusEl.className = "probe-status ok";
      if (!byId("run-tag").value.trim()) {
        byId("run-tag").value = suggestTagFromCheckpoint(first.checkpoint);
        updatePreview();
      }
    } else {
      statusEl.textContent = "Connected, but /models returned an empty list.";
      statusEl.className = "probe-status warn";
    }
  } catch (err) {
    statusEl.textContent = `Probe failed: ${err.message}`;
    statusEl.className = "probe-status err";
  }
}

function renderJob(job) {
  if (!job) return;
  const badge = byId("job-status-badge");
  badge.hidden = false;
  badge.textContent = job.status.toUpperCase();
  badge.className = `status-pill state-${job.status}`;

  byId("stop-btn").hidden = job.status !== "running";
  byId("launch-btn").disabled = job.status === "running";

  const progress = `${job.completed_runs.length}/${job.run_names.length} runs`;
  const cur = job.current_run ? ` · active: ${job.current_run}` : "";
  byId("job-meta").textContent = `${job.mode} · ${job.model} · ${progress}${cur} · ${formatElapsed(job.elapsed_seconds)}`;

  const logEl = byId("job-log");
  const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 60;
  const lines = job.logs || [];
  logEl.textContent = lines.length ? lines.join("\n") : (job.error || "Starting…");
  if (atBottom) logEl.scrollTop = logEl.scrollHeight;

  const linksEl = byId("job-links");
  if (job.completed_runs.length) {
    const compareList = [...job.completed_runs, "hybrid", "local-only-high", "frontier-only"]
      .filter((v, i, a) => a.indexOf(v) === i)
      .slice(0, 6);
    linksEl.hidden = false;
    linksEl.innerHTML = job.completed_runs.map(r =>
      `<a class="btn-secondary btn-sm" href="./?run=${encodeURIComponent(r)}">View ${esc(r)}</a>
       <a class="btn-secondary btn-sm" href="cards/runs/${encodeURIComponent(r)}.html">X card</a>`
    ).join("") + `<a class="action btn-sm" href="compare-card.html?runs=${encodeURIComponent(compareList.join(","))}">Compare with previous runs</a>`;
  } else {
    linksEl.hidden = true;
  }
}

function renderRecent(jobs) {
  const wrap = byId("recent-wrap");
  const host = byId("recent-jobs");
  if (!jobs || !jobs.length) {
    wrap.hidden = true;
    return;
  }
  wrap.hidden = false;
  host.innerHTML = jobs.map(j => `
    <button type="button" class="recent-item ${j.id === activeJobId ? "active" : ""}" data-job="${esc(j.id)}">
      <span class="recent-main"><strong>${esc(j.run_names.join(", "))}</strong><small>${esc(j.mode)} · ${esc(j.model)} · ${formatElapsed(j.elapsed_seconds)}</small></span>
      <span class="status-pill state-${esc(j.status)}">${esc(j.status)}</span>
    </button>
  `).join("");
}

async function pollJob() {
  if (!activeJobId) return;
  try {
    const resp = await fetch(`/api/jobs/${activeJobId}`, {cache: "no-store"});
    const data = await resp.json();
    if (data.ok && data.job) {
      renderJob(data.job);
      const listResp = await fetch("/api/jobs", {cache: "no-store"});
      const listData = await listResp.json();
      if (listData.ok) renderRecent(listData.jobs);
      if (data.job.status !== "running") {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    }
  } catch (err) {
    console.error(err);
  }
}

function watchJob(jobId) {
  activeJobId = jobId;
  if (pollTimer) clearInterval(pollTimer);
  pollJob();
  pollTimer = setInterval(pollJob, 2000);
}

async function boot() {
  const pill = byId("server-pill");
  try {
    const resp = await fetch("/api/status", {cache: "no-store"});
    if (!resp.ok) throw new Error("Static server");
    const status = await resp.json();
    if (!status.ok) throw new Error("Studio API unavailable");

    agyAvailable = Boolean(status.agy_available);
    codexAvailable = Boolean(status.codex_available);
    const clis = [agyAvailable && "agy", codexAvailable && "codex"].filter(Boolean);
    pill.textContent = clis.length
      ? `Local Studio Ready · ${clis.join(" + ")} CLI detected`
      : "Local Studio Ready · Local-Only mode";
    pill.className = "status-pill state-done";
    byId("runner-app").hidden = false;

    const cliSelect = byId("frontier-cli");
    cliSelect.value = agyAvailable ? "agy" : "codex";
    refreshFrontierModels(true);
    if (agyAvailable) {
      fetch("/api/agy-models", {cache: "no-store"})
        .then(r => r.json())
        .then(d => {
          if (d.ok && Array.isArray(d.models) && d.models.length) {
            agyModels = d.models;
            refreshFrontierModels(false);
          }
        })
        .catch(() => {});
    }

    const savedUrl = localStorage.getItem(LS_BASE);
    const initialUrl = (status.default_base_url && !status.default_base_url.includes("localhost"))
      ? status.default_base_url
      : (savedUrl || status.default_base_url || "http://localhost:8000/v1");
    byId("base-url").value = initialUrl;
    byId("model-select").value = status.default_model || "deepseek-v4.1-flash";
    byId("provider-label").value = localStorage.getItem(LS_PROVIDER) || status.default_provider_label || "local-dgx-openai-v1";
    byId("concurrency").value = String(status.default_concurrency || 5);

    setMode("local-only");
    updatePreview();

    if (status.jobs?.length) {
      renderRecent(status.jobs);
      const running = status.jobs.find(j => j.status === "running") || status.jobs[0];
      watchJob(running.id);
    }
    probeServer(true);
  } catch {
    pill.textContent = "Static mode (read-only)";
    pill.className = "status-pill state-stopped";
    byId("static-notice").hidden = false;
    return;
  }

  byId("mode-tabs").onclick = e => {
    const btn = e.target.closest(".mode-tab");
    if (btn) setMode(btn.dataset.mode);
  };
  byId("effort-pills").onchange = updatePreview;
  byId("run-tag").oninput = updatePreview;
  byId("frontier-cli").onchange = () => refreshFrontierModels(true);
  byId("orch-model").oninput = syncOrchEffortDisabled;
  byId("probe-btn").onclick = () => probeServer(false);
  byId("recent-jobs").onclick = e => {
    const btn = e.target.closest("[data-job]");
    if (btn) watchJob(btn.dataset.job);
  };
  byId("stop-btn").onclick = async () => {
    if (!activeJobId) return;
    byId("stop-btn").disabled = true;
    await fetch(`/api/jobs/${activeJobId}/stop`, {method: "POST"});
    byId("stop-btn").disabled = false;
    pollJob();
  };

  byId("launch-form").onsubmit = async e => {
    e.preventDefault();
    const errEl = byId("form-error");
    errEl.textContent = "";
    const efforts = selectedEfforts();
    if (!efforts.length) {
      errEl.textContent = "Select at least one reasoning effort.";
      return;
    }
    const baseUrl = byId("base-url").value.trim();
    const providerLabel = byId("provider-label").value.trim() || "local-openai-v1";
    if (baseUrl) localStorage.setItem(LS_BASE, baseUrl);
    localStorage.setItem(LS_PROVIDER, providerLabel);

    const payload = {
      mode,
      base_url: baseUrl,
      model: byId("model-select").value.trim(),
      provider_label: providerLabel,
      tag: byId("run-tag").value.trim(),
      efforts,
      append_effort: true,
      frontier_cli: byId("frontier-cli").value,
      orchestrator_model: byId("orch-model").value.trim(),
      orchestrator_effort: byId("orch-effort").value,
      max_tokens: Number(byId("max-tokens").value),
      concurrency: Number(byId("concurrency").value),
      max_attempts: Number(byId("max-attempts").value),
      timeout: Number(byId("timeout-sec").value),
      reset: byId("reset-run").checked,
    };

    byId("launch-btn").disabled = true;
    try {
      const resp = await fetch("/api/jobs", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(data.error || resp.statusText);
      watchJob(data.job.id);
    } catch (err) {
      errEl.textContent = err.message;
      byId("launch-btn").disabled = false;
    }
  };
}

boot();
