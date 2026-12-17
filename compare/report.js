"use strict";

async function loadReport() {
  const response = await fetch("./report.json", {cache: "no-cache"});
  if (!response.ok) throw new Error(response.statusText);
  const report = await response.json();
  report.experiments = report.experiment_order.map(id => [id, report.presets[id]]);
  for (const [, preset] of report.experiments) {
    if (preset.uses_default_frontier) preset.runs["frontier-only"] = report.frontier_only;
  }
  return report;
}
