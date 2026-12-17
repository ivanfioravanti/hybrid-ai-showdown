"use strict";

async function gallery() {
  const {experiments, comparisons = {}} = await loadReport();
  const query = new URLSearchParams(location.search);
  const seen = new Set();
  function add(section, title, path) {
    const link = document.createElement("a");
    const image = new Image(1600, 900);
    image.src = path.replace(/\.html$/, ".svg");
    image.alt = "";
    image.loading = "lazy";
    link.href = path;
    link.append(image, title);
    document.querySelector(`#${section} .gallery`).append(link);
  }
  for (const [id, comp] of Object.entries(comparisons)) {
    if (query.get("comparison") === id) return location.replace(comp.card);
    if (comp.card) add("multi", comp.label, comp.card);
  }
  for (const [id, experiment] of experiments) {
    if (query.get("experiment") === id || query.get("preset") === id) return location.replace(experiment.card);
    if (Object.keys(experiment.runs).length > 1) add("comparisons", experiment.label, experiment.card);
    for (const run of Object.values(experiment.runs)) {
      if (query.get("run") === run.run) return location.replace(run.card);
      if (seen.has(run.run)) continue;
      seen.add(run.run);
      add("runs", run.run, run.card);
    }
  }
  for (const grid of document.querySelectorAll(".gallery")) grid.parentElement.hidden = !grid.childElementCount;
  document.getElementById("notice").textContent = seen.size ?
    "Open a card to share its link or download a 1600 × 900 image." :
    "Run python3 tools/metrics.py report after adding your first run.";
  if (location.hash === "#runs") document.getElementById("runs").scrollIntoView();
}

if (document.getElementById("gallery")) {
  gallery().catch(error => {
    console.error(error);
    document.getElementById("notice").textContent = "Couldn’t load the cards. Rebuild the report and open this page through a static server.";
  });
} else {
  // Builds without rsvg-convert can still export the exact same SVG in a browser.
  const img = document.querySelector("img");
  if (img.src.endsWith(".svg")) {
    const download = document.querySelector(".action");
    download.onclick = async event => {
      event.preventDefault();
      await img.decode();
      const canvas = document.createElement("canvas");
      canvas.width = 1600;
      canvas.height = 900;
      canvas.getContext("2d").drawImage(img, 0, 0);
      const anchor = document.createElement("a");
      anchor.download = img.src.split("/").pop().replace(/\.svg$/, ".png");
      anchor.href = canvas.toDataURL("image/png");
      anchor.click();
    };
  }
}
