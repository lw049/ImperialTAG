"use strict";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const fmt = (value, digits = 2) => {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(digits) : "–";
};

const signed = (value, digits = 2) => {
  const n = Number(value);
  return Number.isFinite(n) ? `${n >= 0 ? "+" : ""}${n.toFixed(digits)}` : "–";
};

const cap = (text) => String(text).charAt(0).toUpperCase() + String(text).slice(1);

const esc = (text) => String(text).replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[c]));

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  let data = {};
  try { data = await response.json(); } catch (err) { /* empty body */ }
  if (!response.ok) throw new Error(data.error || `${response.status} ${response.statusText}`);
  return data;
}

function setStatus(id, message, isError = false) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = message;
  el.classList.toggle("is-error", isError);
}

function debounce(fn, delay = 250) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

const STAGE_LABELS = { stage_1: "Stage 1", stage_2: "Stage 2", statutory: "Statutory" };
const stageLabel = (stage) => STAGE_LABELS[stage] || stage;

// ---------------------------------------------------------------------------
// Chart exports (CSV and PNG)
// ---------------------------------------------------------------------------
const CHARTS = {};

const slugify = (text) => String(text).toLowerCase()
  .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "chart";

function download(filename, blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportCsv(spec) {
  const quote = (value) => {
    const text = String(value ?? "");
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const lines = [spec.headers, ...spec.rows.map((row) => [row.label, ...row.displays])];
  const csv = lines.map((line) => line.map(quote).join(",")).join("\r\n");
  download(`${slugify(spec.title)}.csv`,
    new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
}

function exportPng(spec) {
  const scale = 2;
  const width = 760;
  const left = 205;
  const right = 105;
  const top = 44 + (spec.subtitle ? 18 : 0) + (spec.series.length > 1 ? 22 : 0);
  const rowHeights = spec.rows.map((row) => 14 + row.values.length * 14);
  const height = top + rowHeights.reduce((a, b) => a + b, 0) + 20;

  const canvas = document.createElement("canvas");
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);
  ctx.textBaseline = "middle";

  ctx.fillStyle = "#232333";
  ctx.font = "600 18px 'Imperial Sans Display', Arial, sans-serif";
  ctx.fillText(spec.title, 24, 26);
  if (spec.subtitle) {
    ctx.fillStyle = "#708090";
    ctx.font = "400 12px 'Imperial Sans Text', Arial, sans-serif";
    ctx.fillText(spec.subtitle, 24, 45);
  }
  if (spec.series.length > 1) {
    let lx = 24;
    const ly = 45 + (spec.subtitle ? 18 : 0) + 6;
    spec.series.forEach((series) => {
      ctx.fillStyle = series.color;
      ctx.fillRect(lx, ly - 4, 10, 8);
      ctx.fillStyle = "#232333";
      ctx.font = "400 11px 'Imperial Sans Text', Arial, sans-serif";
      ctx.fillText(series.name, lx + 14, ly);
      lx += 32 + ctx.measureText(series.name).width;
    });
  }

  const max = spec.max ?? Math.max(1e-9, ...spec.rows.flatMap((row) => row.values));
  const plotWidth = width - left - right;
  let y = top;
  spec.rows.forEach((row, rowIndex) => {
    const rowHeight = rowHeights[rowIndex];
    ctx.fillStyle = "#232333";
    ctx.font = "500 12px 'Imperial Sans Text', Arial, sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(row.label, left - 12, y + rowHeight / 2);
    ctx.textAlign = "left";
    row.values.forEach((value, seriesIndex) => {
      const barY = y + 7 + seriesIndex * 14;
      const barWidth = Math.max(1, plotWidth * Math.max(0, value) / max);
      ctx.fillStyle = spec.series[seriesIndex]?.color || "#0000CD";
      ctx.fillRect(left, barY, barWidth, 8);
      ctx.fillStyle = "#708090";
      ctx.font = "400 11px 'Imperial Sans Text', Arial, sans-serif";
      ctx.fillText(row.displays?.[seriesIndex] ?? fmt(value), left + barWidth + 6, barY + 4);
    });
    y += rowHeight;
  });

  canvas.toBlob((blob) => {
    if (blob) download(`${slugify(spec.title)}.png`, blob);
  }, "image/png");
}

// ---------------------------------------------------------------------------
// State and demo data (mirrors research_cli.py)
// ---------------------------------------------------------------------------
let META = null;

const DEMO_POLICY = new Set([
  "heterogeneous_agents", "household_interaction", "purpose_chain", "substitution",
  "capacity", "opening_hours", "space_time_accessibility", "time_of_day",
  "time_budget", "vehicle_ownership",
]);

const DEMO_LEGS = [
  { purpose: "work", start_min: 540, end_min: 1020, distance_km: 8 },
  { purpose: "shopping", start_min: 1040, end_min: 1060, distance_km: 3 },
  { purpose: "home", start_min: 1080, end_min: 1110, distance_km: 5 },
];

const DEMO_ZONES = [
  { id: "city-centre", accessibility: 8, supply: 10, base_rent: 0 },
  { id: "inner-suburb", accessibility: 5, supply: 14, base_rent: 0 },
  { id: "outer-suburb", accessibility: 2, supply: 20, base_rent: 0 },
];

const DEMO_BIDDERS = [
  { id: "households", wtp_base: 10, wtp_access: 4, demand: 26 },
  { id: "firms", wtp_base: 8, wtp_access: 5, demand: 22 },
];

// ---------------------------------------------------------------------------
// Tabs
// ---------------------------------------------------------------------------
function initTabs() {
  const tabs = $$(".tab");
  const activate = (tab, moveFocus = true) => {
    tabs.forEach((t) => {
      const active = t === tab;
      t.classList.toggle("is-active", active);
      t.setAttribute("aria-selected", String(active));
      t.tabIndex = active ? 0 : -1;
    });
    $$(".panel").forEach((panel) => {
      const active = panel.id === `panel-${tab.dataset.tab}`;
      panel.classList.toggle("is-active", active);
      panel.hidden = !active;
    });
    if (moveFocus) tab.focus();
  };
  tabs.forEach((tab, index) => {
    tab.tabIndex = tab.classList.contains("is-active") ? 0 : -1;
    tab.addEventListener("click", () => activate(tab, false));
    tab.addEventListener("keydown", (event) => {
      let next = null;
      if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
      else if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      if (next === null) return;
      event.preventDefault();
      activate(tabs[next]);
    });
  });
}

// ---------------------------------------------------------------------------
// JSON workbench tools (validation, junction, safety)
// ---------------------------------------------------------------------------
const JSON_TOOLS = {
  validation: { path: "/api/research/validation", input: "input-validation",
                output: "output-validation", status: "status-validation" },
  junction: { path: "/api/research/junction", input: "input-junction",
              output: "output-junction", status: "status-junction" },
  safety: { path: "/api/research/safety", input: "input-safety",
            output: "output-safety", status: "status-safety" },
  observations: { path: "/api/research/observations", input: "input-observations",
                  output: "output-observations", status: "status-observations" },
  cycling: { path: "/api/research/cycling", input: "input-cycling",
             output: "output-cycling", status: "status-cycling" },
};

async function runJsonTool(tool) {
  const spec = JSON_TOOLS[tool];
  if (!spec) return;
  const input = document.getElementById(spec.input);
  const output = document.getElementById(spec.output);
  let payload;
  try {
    payload = JSON.parse(input.value);
  } catch (err) {
    setStatus(spec.status, `Invalid JSON: ${err.message}`, true);
    return;
  }
  setStatus(spec.status, "Running…");
  try {
    const data = await api(spec.path, payload);
    output.textContent = JSON.stringify(data, null, 2);
    setStatus(spec.status, "Done.");
  } catch (err) {
    setStatus(spec.status, err.message, true);
  }
}

// ---------------------------------------------------------------------------
// Module 1: tour ABM
// ---------------------------------------------------------------------------
let abmSeq = 0;

function buildDimensions() {
  $("#abm-dimensions").innerHTML = META.dimensions.map((dim) => `
    <fieldset class="dimension">
      <legend>${esc(cap(dim.key))}<span class="baseline">4-stage ${fmt(dim.four_stage_baseline, 1)}</span></legend>
      ${dim.indicators.map((ind) => `
        <label class="check">
          <input type="checkbox" data-dim="${esc(dim.key)}" value="${esc(ind.key)}" ${DEMO_POLICY.has(ind.key) ? "checked" : ""}>
          <span>${esc(ind.label)}</span>
        </label>`).join("")}
    </fieldset>`).join("");
}

function collectPolicy() {
  const policy = {};
  $$("#abm-dimensions input[type=checkbox]:checked").forEach((box) => {
    (policy[box.dataset.dim] ||= []).push(box.value);
  });
  return policy;
}

function addLegRow(leg = { purpose: "shopping", start_min: 600, end_min: 630, distance_km: 4 }) {
  const row = document.createElement("tr");
  row.innerHTML = `
    <td><input type="text" class="leg-purpose" value="${esc(leg.purpose)}" aria-label="Leg purpose"></td>
    <td><input type="number" class="leg-start" value="${leg.start_min}" step="5" aria-label="Leg start minute"></td>
    <td><input type="number" class="leg-end" value="${leg.end_min}" step="5" aria-label="Leg end minute"></td>
    <td><input type="number" class="leg-km" value="${leg.distance_km}" min="0" step="0.5" aria-label="Leg distance km"></td>
    <td><button class="icon-btn remove-leg" type="button" aria-label="Remove leg">×</button></td>`;
  $("#leg-body").appendChild(row);
}

function collectLegs() {
  return $$("#leg-body tr").map((row) => ({
    purpose: $(".leg-purpose", row).value.trim() || "activity",
    start_min: Number($(".leg-start", row).value),
    end_min: Number($(".leg-end", row).value),
    distance_km: Number($(".leg-km", row).value),
  })).filter((leg) => [leg.start_min, leg.end_min, leg.distance_km].every(Number.isFinite));
}

function renderMatrix(matrix) {
  $("#abm-matrix").innerHTML = Object.entries(matrix.scores).map(([dim, score]) => {
    const gap = matrix.four_stage_gap[dim];
    const breaking = matrix.breaking_points.includes(dim);
    return `
      <div class="metric-row">
        <span class="metric-label">${esc(cap(dim))}</span>
        <span class="bar-track"><span class="bar-fill" style="width:${Math.max(0, Math.min(100, score * 10))}%"></span></span>
        <span class="metric-value">${fmt(score, 1)}</span>
        <span class="metric-note ${breaking ? "warn" : ""}">${signed(gap, 1)} vs 4-stage${breaking ? " · breaks down" : ""}</span>
      </div>`;
  }).join("") + `<p class="aggregate">Aggregate <strong>${fmt(matrix.aggregate, 2)}</strong> / 10</p>`;

  CHARTS["abm-matrix"] = {
    title: "Six-dimensional ABM matrix",
    subtitle: `Aggregate ${fmt(matrix.aggregate, 2)} / 10`,
    max: 10,
    headers: ["Dimension", "Score (1-10)", "Four-stage gap", "Breaking point"],
    series: [{ name: "Score", color: "#0000CD" }],
    rows: Object.entries(matrix.scores).map(([dim, score]) => ({
      label: cap(dim),
      values: [score],
      displays: [fmt(score, 1), signed(matrix.four_stage_gap[dim], 1),
        matrix.breaking_points.includes(dim) ? "yes" : "no"],
    })),
  };
}

function startText(counts) {
  return Object.entries(counts).map(([key, value]) => `${value} ${key}`).join(", ");
}

function renderTour(tour) {
  if (!tour) {
    delete CHARTS["abm-tour"];
    $("#abm-tour").innerHTML = '<p class="muted">Add at least one leg.</p>';
    return;
  }
  const rows = META.pollutants.map((p) => `
    <tr>
      <td>${esc(p.toUpperCase())}</td>
      <td class="num">${fmt(tour.chained.totals_g[p])}</td>
      <td class="num">${fmt(tour.independent.totals_g[p])}</td>
      <td class="num">${fmt(tour.saved_g[p])}</td>
      <td class="num">${fmt(tour.saved_pct[p], 1)}%</td>
    </tr>`).join("");
  $("#abm-tour").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Pollutant</th><th class="num">Chained (g)</th><th class="num">Independent (g)</th><th class="num">Saved (g)</th><th class="num">Saved %</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p class="muted">Starts: chained ${startText(tour.chained.start_counts)} · independent ${startText(tour.independent.start_counts)}</p>`;

  CHARTS["abm-tour"] = {
    title: "Chained tour vs independent trips",
    subtitle: "Emissions in grams",
    headers: ["Pollutant", "Chained (g)", "Independent (g)", "Saved (g)", "Saved %"],
    series: [{ name: "Chained", color: "#0000CD" },
      { name: "Independent", color: "#C71585" }],
    rows: META.pollutants.map((p) => ({
      label: p.toUpperCase(),
      values: [tour.chained.totals_g[p], tour.independent.totals_g[p]],
      displays: [fmt(tour.chained.totals_g[p]), fmt(tour.independent.totals_g[p]),
        fmt(tour.saved_g[p]), `${fmt(tour.saved_pct[p], 1)}%`],
    })),
  };
}

function renderLegAttribution(legs) {
  if (!legs.length) {
    $("#abm-legs").innerHTML = '<p class="muted">No legs.</p>';
    return;
  }
  $("#abm-legs").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Leg</th><th class="num">Soak (min)</th><th>Start</th><th class="num">km</th><th class="num">NOx (g)</th><th class="num">CO (g)</th><th class="num">HC (g)</th></tr></thead>
      <tbody>${legs.map((leg) => `
        <tr>
          <td>${esc(leg.purpose)}</td>
          <td class="num">${fmt(leg.soak_min, 0)}</td>
          <td><span class="chip">${esc(leg.start)}</span></td>
          <td class="num">${fmt(leg.distance_km, 1)}</td>
          <td class="num">${fmt(leg.emissions_g.nox)}</td>
          <td class="num">${fmt(leg.emissions_g.co)}</td>
          <td class="num">${fmt(leg.emissions_g.hc)}</td>
        </tr>`).join("")}</tbody>
    </table>`;
}

async function refreshAbm() {
  const seq = ++abmSeq;
  setStatus("status-abm", "Updating…");
  try {
    const data = await api("/api/research/abm", {
      policy: collectPolicy(),
      legs: collectLegs(),
    });
    if (seq !== abmSeq) return;
    renderMatrix(data.matrix);
    renderTour(data.tour);
    renderLegAttribution(data.legs);
    setStatus("status-abm", "");
  } catch (err) {
    if (seq === abmSeq) setStatus("status-abm", err.message, true);
  }
}

// ---------------------------------------------------------------------------
// Module 2: bid-rent land market
// ---------------------------------------------------------------------------
let bidRentSeq = 0;

function addZoneRow(zone = { id: "new-zone", accessibility: 5, supply: 10, base_rent: 0 }) {
  const row = document.createElement("tr");
  row.innerHTML = `
    <td><input type="text" class="zone-id" value="${esc(zone.id)}" aria-label="Zone name"></td>
    <td><input type="number" class="zone-access" value="${zone.accessibility}" step="0.5" aria-label="Accessibility"></td>
    <td><input type="number" class="zone-supply" value="${zone.supply}" min="0" step="1" aria-label="Supply"></td>
    <td><input type="number" class="zone-base" value="${zone.base_rent}" step="0.5" aria-label="Exogenous base rent"></td>
    <td><button class="icon-btn remove-zone" type="button" aria-label="Remove zone">×</button></td>`;
  $("#zone-body").appendChild(row);
}

function addBidderRow(bidder = { id: "new-bidder", wtp_base: 10, wtp_access: 4, demand: 10 }) {
  const row = document.createElement("tr");
  row.innerHTML = `
    <td><input type="text" class="bidder-id" value="${esc(bidder.id)}" aria-label="Bidder name"></td>
    <td><input type="number" class="bidder-wtp" value="${bidder.wtp_base}" step="0.5" aria-label="WTP base"></td>
    <td><input type="number" class="bidder-access" value="${bidder.wtp_access}" step="0.5" aria-label="WTP per accessibility"></td>
    <td><input type="number" class="bidder-demand" value="${bidder.demand}" min="0.1" step="1" aria-label="Demand plots"></td>
    <td><button class="icon-btn remove-bidder" type="button" aria-label="Remove bidder">×</button></td>`;
  $("#bidder-body").appendChild(row);
}

function collectZones() {
  return $$("#zone-body tr").map((row) => ({
    id: $(".zone-id", row).value.trim() || "zone",
    accessibility: Number($(".zone-access", row).value),
    supply: Number($(".zone-supply", row).value),
    base_rent: Number($(".zone-base", row).value),
  })).filter((zone) => [zone.accessibility, zone.supply, zone.base_rent].every(Number.isFinite) && zone.supply >= 0);
}

function collectBidders() {
  return $$("#bidder-body tr").map((row) => ({
    id: $(".bidder-id", row).value.trim() || "bidder",
    wtp_base: Number($(".bidder-wtp", row).value),
    wtp_access: Number($(".bidder-access", row).value),
    demand: Number($(".bidder-demand", row).value),
  })).filter((bidder) => [bidder.wtp_base, bidder.wtp_access, bidder.demand].every(Number.isFinite) && bidder.demand > 0);
}

function renderBidRent(data) {
  const zoneIds = Object.keys(data.rents);
  $("#bidrent-rents").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Zone</th><th class="num">Rent</th><th class="num">Demand</th><th class="num">Excess</th></tr></thead>
      <tbody>${zoneIds.map((id) => `
        <tr><td>${esc(id)}</td><td class="num">${fmt(data.rents[id])}</td><td class="num">${fmt(data.zone_demand[id])}</td><td class="num">${signed(data.excess_demand[id], 4)}</td></tr>`).join("")}</tbody>
    </table>
    <p class="muted">${data.iterations} iterations · ${data.converged ? "converged" : "not converged"} · consumer surplus ${fmt(data.consumer_surplus)} · rent revenue ${fmt(data.rent_revenue)}</p>`;

  CHARTS["bidrent-rents"] = {
    title: "Cleared zonal rents",
    subtitle: `${data.iterations} iterations · ${data.converged ? "converged" : "not converged"}`,
    headers: ["Zone", "Rent", "Demand", "Excess demand"],
    series: [{ name: "Cleared rent", color: "#0000CD" }],
    rows: zoneIds.map((id) => ({
      label: id,
      values: [data.rents[id]],
      displays: [fmt(data.rents[id]), fmt(data.zone_demand[id]),
        signed(data.excess_demand[id], 4)],
    })),
  };

  const bidderIds = Object.keys(data.allocation);
  $("#bidrent-allocation").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Bidder</th>${zoneIds.map((id) => `<th class="num">${esc(id)}</th>`).join("")}</tr></thead>
      <tbody>${bidderIds.map((id) => `
        <tr><th scope="row">${esc(id)}</th>${zoneIds.map((zoneId) => `<td class="num">${fmt(data.allocation[id][zoneId])}</td>`).join("")}</tr>`).join("")}</tbody>
    </table>`;

  const exo = data.exogenous;
  $("#bidrent-exogenous").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Zone</th><th class="num">Endogenous rent</th><th class="num">Exogenous rent</th><th class="num">Gap</th></tr></thead>
      <tbody>${zoneIds.map((id) => `
        <tr><td>${esc(id)}</td><td class="num">${fmt(data.rents[id])}</td><td class="num">${fmt(exo.rents[id])}</td><td class="num">${signed(exo.rent_gap[id])}</td></tr>`).join("")}</tbody>
    </table>
    <p class="muted">Allocation shift ${fmt(exo.allocation_shift_plots)} plots · consumer surplus Δ ${signed(exo.consumer_surplus_delta)} · revalued: ${exo.zones_revalued.map(esc).join(", ") || "–"} · devalued: ${exo.zones_devalued.map(esc).join(", ") || "–"}</p>`;
}

async function refreshBidRent() {
  const seq = ++bidRentSeq;
  setStatus("status-bidrent", "Updating…");
  try {
    const data = await api("/api/research/bid-rent", {
      zones: collectZones(),
      bidders: collectBidders(),
      beta: Number($("#beta").value),
    });
    if (seq !== bidRentSeq) return;
    renderBidRent(data);
    setStatus("status-bidrent", "");
  } catch (err) {
    if (seq === bidRentSeq) setStatus("status-bidrent", err.message, true);
  }
}

// ---------------------------------------------------------------------------
// Module 3: Flyvbjerg + Five Case governance
// ---------------------------------------------------------------------------
let governanceSeq = 0;

function failureLabels() {
  const map = {};
  Object.values(META.failure_modes).flat().forEach((mode) => { map[mode.key] = mode.label; });
  return map;
}

function governanceLabels() {
  const map = {};
  META.governance_items.forEach((item) => { map[item.key] = item.label; });
  return map;
}

function buildExposure(mode) {
  const modes = META.failure_modes[mode] || [];
  $("#exposure-controls").innerHTML = modes.map((m) => `
    <div class="slider-row">
      <div class="slider-head">
        <label for="exp-${esc(m.key)}">#${m.rank} ${esc(m.label)}</label>
        <output id="out-exp-${esc(m.key)}" for="exp-${esc(m.key)}">1.00</output>
      </div>
      <input id="exp-${esc(m.key)}" data-mode="${esc(m.key)}" type="range" min="0" max="1" step="0.05" value="1">
    </div>`).join("");
  $$("#exposure-controls input[type=range]").forEach((slider) => {
    slider.addEventListener("input", () => {
      $(`#out-exp-${slider.dataset.mode}`).textContent = Number(slider.value).toFixed(2);
    });
  });
}

function collectExposure() {
  const exposure = {};
  $$("#exposure-controls input[type=range]").forEach((slider) => {
    exposure[slider.dataset.mode] = Number(slider.value);
  });
  return exposure;
}

function buildEvidenceChecklist() {
  $("#evidence-checklist").innerHTML = META.governance_items.map((item) => `
    <label class="check">
      <input type="checkbox" value="${esc(item.key)}" checked>
      <span><strong>${esc(item.label)}</strong><br><span class="muted">${esc(item.owner)} · ${esc(stageLabel(item.stage))}</span></span>
    </label>`).join("");
}

function collectAvailable() {
  return $$("#evidence-checklist input:checked").map((box) => box.value);
}

function renderProfile(profile) {
  const labels = failureLabels();
  $("#governance-profile").innerHTML = profile.ranking.map((key) => `
    <div class="metric-row">
      <span class="metric-label">${esc(labels[key] || key)}</span>
      <span class="bar-track"><span class="bar-fill accent" style="width:${Math.max(0, Math.min(100, profile.risk_scores[key]))}%"></span></span>
      <span class="metric-value">${fmt(profile.risk_scores[key], 1)}</span>
      <span class="metric-note">risk contribution</span>
    </div>`).join("") + `
    <p class="aggregate">Overall risk index <strong>${fmt(profile.overall_risk, 1)}</strong> / 100</p>
    <h3>Recommended input validation controls</h3>
    <ul class="controls-list">${profile.recommended_controls.map((control) => `<li>${esc(control)}</li>`).join("")}</ul>`;

  CHARTS["governance-profile"] = {
    title: `Forecast risk profile · ${profile.transport_mode}`,
    subtitle: `Overall risk index ${fmt(profile.overall_risk, 1)} / 100`,
    max: 100,
    headers: ["Failure mode", "Risk contribution"],
    series: [{ name: "Risk", color: "#C71585" }],
    rows: profile.ranking.map((key) => ({
      label: labels[key] || key,
      values: [profile.risk_scores[key]],
      displays: [fmt(profile.risk_scores[key], 1)],
    })),
  };
}

function renderGovernanceMatrix(matrix) {
  const labels = governanceLabels();
  $("#governance-matrix").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Case</th>${META.stages.map((stage) => `<th>${esc(stageLabel(stage))}</th>`).join("")}</tr></thead>
      <tbody>${META.five_cases.map((caseKey) => `
        <tr>
          <th scope="row">${esc(cap(caseKey))}</th>
          ${META.stages.map((stage) => {
            const items = (matrix[caseKey] && matrix[caseKey].by_stage[stage]) || [];
            return `<td>${items.map((key) => `<span class="chip">${esc(labels[key] || key)}</span>`).join("") || '<span class="muted">–</span>'}</td>`;
          }).join("")}
        </tr>`).join("")}</tbody>
    </table>`;
}

function renderGaps(gaps) {
  if (!gaps) {
    $("#governance-gaps").innerHTML = "";
    return;
  }
  const labels = governanceLabels();
  $("#governance-gaps").innerHTML = Object.entries(gaps).map(([caseKey, detail]) => {
    if (detail.complete) {
      return `<div class="gap-row ok"><strong>${esc(cap(caseKey))}</strong> complete</div>`;
    }
    const missing = Object.entries(detail.missing).flatMap(([stage, keys]) =>
      keys.map((key) => `${labels[key] || key} (${stageLabel(stage)})`));
    return `<div class="gap-row warn"><strong>${esc(cap(caseKey))}</strong> missing ${esc(missing.join(", "))}</div>`;
  }).join("");
}

async function refreshGovernance() {
  const seq = ++governanceSeq;
  setStatus("status-governance", "Updating…");
  try {
    const data = await api("/api/research/governance", {
      transport_mode: $("#governance-mode").value,
      exposure: collectExposure(),
      available: collectAvailable(),
    });
    if (seq !== governanceSeq) return;
    renderProfile(data.profile);
    renderGovernanceMatrix(data.matrix);
    renderGaps(data.gaps);
    setStatus("status-governance", "");
  } catch (err) {
    if (seq === governanceSeq) setStatus("status-governance", err.message, true);
  }
}

// ---------------------------------------------------------------------------
// Events and boot
// ---------------------------------------------------------------------------
function initEvents() {
  const updateAbm = debounce(refreshAbm);
  const updateBidRent = debounce(refreshBidRent);
  const updateGovernance = debounce(refreshGovernance);

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-chart-export]");
    if (!button) return;
    const spec = CHARTS[button.dataset.chartExport];
    if (!spec) return;
    if (button.dataset.format === "csv") exportCsv(spec);
    else exportPng(spec);
  });

  $("#add-leg").addEventListener("click", () => { addLegRow(); refreshAbm(); });
  $("#leg-body").addEventListener("click", (event) => {
    if (!event.target.closest(".remove-leg")) return;
    event.target.closest("tr").remove();
    refreshAbm();
  });
  $("#panel-abm").addEventListener("input", updateAbm);
  $("#panel-abm").addEventListener("change", updateAbm);

  $("#add-zone").addEventListener("click", () => { addZoneRow(); refreshBidRent(); });
  $("#add-bidder").addEventListener("click", () => { addBidderRow(); refreshBidRent(); });
  $("#zone-body").addEventListener("click", (event) => {
    if (!event.target.closest(".remove-zone")) return;
    event.target.closest("tr").remove();
    refreshBidRent();
  });
  $("#bidder-body").addEventListener("click", (event) => {
    if (!event.target.closest(".remove-bidder")) return;
    event.target.closest("tr").remove();
    refreshBidRent();
  });
  $("#panel-bidrent").addEventListener("input", updateBidRent);
  $("#panel-bidrent").addEventListener("change", updateBidRent);

  $("#governance-mode").addEventListener("change", () => {
    buildExposure($("#governance-mode").value);
    refreshGovernance();
  });
  $("#panel-governance").addEventListener("input", updateGovernance);
  $("#panel-governance").addEventListener("change", updateGovernance);

  Object.keys(JSON_TOOLS).forEach((tool) => {
    const button = document.getElementById(`run-${tool}`);
    if (button) button.addEventListener("click", () => runJsonTool(tool));
  });
}

async function boot() {
  initTabs();
  try {
    META = await api("/api/research/meta");
  } catch (err) {
    document.body.insertAdjacentHTML("afterbegin",
      `<p class="status is-error" style="padding:16px 24px">Cannot reach the research API: ${esc(err.message)}</p>`);
    return;
  }
  buildDimensions();
  DEMO_LEGS.forEach(addLegRow);
  DEMO_ZONES.forEach(addZoneRow);
  DEMO_BIDDERS.forEach(addBidderRow);
  buildExposure("rail");
  buildEvidenceChecklist();
  initEvents();
  await Promise.all([refreshAbm(), refreshBidRent(), refreshGovernance()]);
}

document.addEventListener("DOMContentLoaded", boot);
