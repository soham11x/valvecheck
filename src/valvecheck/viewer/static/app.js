"use strict";

const state = {
  runs: [],
  currentRun: null,
  activeSection: "overview",
  highlightValve: true,
  flipModeRoles: {},
};

const els = {
  runSelect: document.getElementById("runSelect"),
  refreshBtn: document.getElementById("refreshBtn"),
  emptyState: document.getElementById("emptyState"),
  emptyDiagramsDir: document.getElementById("emptyDiagramsDir"),
  kpiGrid: document.getElementById("kpiGrid"),
  evalStatusBadge: document.getElementById("evalStatusBadge"),
  leaderboardEmpty: document.getElementById("leaderboardEmpty"),
  leaderboardWrap: document.getElementById("leaderboardWrap"),
  leaderboardBody: document.getElementById("leaderboardBody"),
  errorTaxonomyPanel: document.getElementById("errorTaxonomyPanel"),
  taxonomyBody: document.getElementById("taxonomyBody"),
  chartsPanel: document.getElementById("chartsPanel"),
  chartsGrid: document.getElementById("chartsGrid"),
  cfEmpty: document.getElementById("cfEmpty"),
  cfSideContainer: document.getElementById("cfSideContainer"),
  cfFlipContainer: document.getElementById("cfFlipContainer"),
  highlightValveToggle: document.getElementById("highlightValveToggle"),
  taskCountBadge: document.getElementById("taskCountBadge"),
  filterModel: document.getElementById("filterModel"),
  filterTier: document.getElementById("filterTier"),
  filterTaskType: document.getElementById("filterTaskType"),
  filterOutcome: document.getElementById("filterOutcome"),
  filterError: document.getElementById("filterError"),
  tasksGrid: document.getElementById("tasksGrid"),
  diagramCountBadge: document.getElementById("diagramCountBadge"),
  diagramsGrid: document.getElementById("diagramsGrid"),
  imageDialog: document.getElementById("imageDialog"),
  dialogTitle: document.getElementById("dialogTitle"),
  dialogSubtitle: document.getElementById("dialogSubtitle"),
  dialogStage: document.getElementById("dialogStage"),
  dialogImg: document.getElementById("dialogImg"),
};

function fmtPct(v) {
  if (v === null || v === undefined) return "N/A";
  return `${(v * 100).toFixed(1)}%`;
}

function fmtSignedPct(v) {
  if (v === null || v === undefined) return "N/A";
  const pct = (v * 100).toFixed(1);
  return `${v >= 0 ? "+" : ""}${pct}%`;
}

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function computeHighlightStyle(editBbox, viewBox) {
  if (!editBbox || !viewBox || editBbox.length !== 4 || viewBox.length !== 4) {
    return null;
  }
  const [vx, vy, vw, vh] = viewBox;
  const [bx, by, bw, bh] = editBbox;
  if (!vw || !vh) return null;
  const pad = 10;
  const left = Math.max(0, ((bx - pad - vx) / vw) * 100);
  const top = Math.max(0, ((by - pad - vy) / vh) * 100);
  const width = Math.min(100 - left, ((bw + pad * 2) / vw) * 100);
  const height = Math.min(100 - top, ((bh + pad * 2) / vh) * 100);
  return `left:${left.toFixed(2)}%;top:${top.toFixed(2)}%;width:${width.toFixed(2)}%;height:${height.toFixed(2)}%;`;
}

function openImageModal(src, title, subtitle = "", highlightStyle = null) {
  els.dialogImg.src = src;
  els.dialogTitle.textContent = title;
  els.dialogSubtitle.textContent = subtitle;
  const existing = els.dialogStage.querySelector(".valve-highlight");
  if (existing) existing.remove();
  if (highlightStyle) {
    const box = document.createElement("div");
    box.className = "valve-highlight";
    box.setAttribute("style", highlightStyle);
    els.dialogStage.appendChild(box);
  }
  els.imageDialog.showModal();
}

// Mandatory fallback for browsers without <dialog closedby="any"> support (e.g. Safari)
if (!("closedBy" in HTMLDialogElement.prototype)) {
  els.imageDialog.addEventListener("click", (event) => {
    if (event.target !== els.imageDialog) return;
    const rect = els.imageDialog.getBoundingClientRect();
    const isDialogContent =
      rect.top <= event.clientY &&
      event.clientY <= rect.top + rect.height &&
      rect.left <= event.clientX &&
      event.clientX <= rect.left + rect.width;
    if (isDialogContent) return;
    els.imageDialog.close();
  });
}

// Top-level section navigation
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.section;
    state.activeSection = target;
    document.querySelectorAll(".nav-btn").forEach((b) => {
      if (b.dataset.section === target) {
        b.setAttribute("aria-current", "page");
      } else {
        b.removeAttribute("aria-current");
      }
    });
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.hidden = sec.id !== `section-${target}`;
    });
  });
});

// In-panel Counterfactual comparison mode tablist
const cfTabs = [
  document.getElementById("cf-tab-side"),
  document.getElementById("cf-tab-flip"),
];
const cfPanels = [
  document.getElementById("cf-panel-side"),
  document.getElementById("cf-panel-flip"),
];

function selectCfTab(selectedTab) {
  cfTabs.forEach((tab, idx) => {
    const active = tab === selectedTab;
    tab.setAttribute("aria-selected", active ? "true" : "false");
    tab.toggleAttribute("focusgroupstart", active);
    if (active) {
      cfPanels[idx].removeAttribute("hidden");
    } else {
      cfPanels[idx].hidden = "until-found";
    }
  });
}

cfTabs.forEach((tab) => {
  tab.addEventListener("click", () => selectCfTab(tab));
});
cfPanels.forEach((panel, idx) => {
  panel.addEventListener("beforematch", () => selectCfTab(cfTabs[idx]));
});

els.highlightValveToggle.addEventListener("change", () => {
  state.highlightValve = els.highlightValveToggle.checked;
  if (state.currentRun) renderCounterfactuals(state.currentRun);
});

["filterModel", "filterTier", "filterTaskType", "filterOutcome", "filterError"].forEach((id) => {
  els[id].addEventListener("change", () => {
    if (state.currentRun) renderTasks(state.currentRun);
  });
});

async function fetchRuns() {
  const res = await fetch("/api/runs");
  const data = await res.json();
  state.runs = data.runs || [];
  els.emptyDiagramsDir.textContent = data.diagrams_dir || "outputs/diagrams";

  els.runSelect.innerHTML = "";
  if (!state.runs.length) {
    els.emptyState.hidden = false;
    document.querySelectorAll(".view-section").forEach((s) => (s.hidden = true));
    return;
  }

  els.emptyState.hidden = true;
  state.runs.forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r.run_name;
    const evalTag = r.has_eval ? ` · ${r.models.length} model(s)` : " · no eval";
    opt.textContent = `${r.run_name} (${r.total_diagrams} diagrams${evalTag})`;
    els.runSelect.appendChild(opt);
  });

  const preferred =
    state.currentRun && state.runs.some((r) => r.run_name === state.currentRun.run_name)
      ? state.currentRun.run_name
      : state.runs[0].run_name;
  els.runSelect.value = preferred;
  await loadRun(preferred);
}

async function loadRun(runName) {
  const res = await fetch(`/api/run/${encodeURIComponent(runName)}`);
  if (!res.ok) return;
  const run = await res.json();
  state.currentRun = run;

  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.hidden = sec.id !== `section-${state.activeSection}`;
  });

  populateModelFilter(run);
  renderOverview(run);
  renderCounterfactuals(run);
  renderTasks(run);
  renderDiagrams(run);
}

function populateModelFilter(run) {
  const models = run.eval?.summary?.models || [];
  els.filterModel.innerHTML = `<option value="ALL">All Models (${models.length || 0})</option>`;
  models.forEach((m) => {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    els.filterModel.appendChild(opt);
  });
}

function renderOverview(run) {
  const summary = run.eval?.summary || { models: [], per_model: {} };
  const models = summary.models || [];
  const perModel = summary.per_model || {};

  let bestModel = null;
  let bestAcc = -1;
  let bestCfs = null;
  models.forEach((m) => {
    const acc = perModel[m]?.overall_acc;
    if (typeof acc === "number" && acc > bestAcc) {
      bestAcc = acc;
      bestModel = m;
    }
    const cfs = perModel[m]?.cfs;
    if (typeof cfs === "number" && (bestCfs === null || cfs > bestCfs)) {
      bestCfs = cfs;
    }
  });

  els.kpiGrid.innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Diagrams</div>
      <div class="kpi-value">${run.total_diagrams}</div>
      <div class="kpi-sub">${run.pairs.length} counterfactual pair(s)</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Reasoning Tasks</div>
      <div class="kpi-value">${run.total_tasks}</div>
      <div class="kpi-sub">Seed ${esc(run.seed)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Models Evaluated</div>
      <div class="kpi-value">${models.length}</div>
      <div class="kpi-sub">${run.eval.results.length} total graded record(s)</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Top Multimodal Acc</div>
      <div class="kpi-value">${bestModel ? fmtPct(bestAcc) : "N/A"}</div>
      <div class="kpi-sub">${bestModel ? esc(bestModel) : "Run evaluate first"}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Best Counterfactual CFS</div>
      <div class="kpi-value">${bestCfs !== null ? fmtPct(bestCfs) : "N/A"}</div>
      <div class="kpi-sub">Both base &amp; edit correct</div>
    </div>
  `;

  if (!models.length) {
    els.evalStatusBadge.textContent = "Not evaluated yet";
    els.evalStatusBadge.className = "badge badge-warn";
    els.leaderboardEmpty.hidden = false;
    els.leaderboardWrap.hidden = true;
    els.errorTaxonomyPanel.hidden = true;
    els.chartsPanel.hidden = true;
    return;
  }

  els.evalStatusBadge.textContent = `${models.length} model(s) graded`;
  els.evalStatusBadge.className = "badge badge-pass";
  els.leaderboardEmpty.hidden = true;
  els.leaderboardWrap.hidden = false;
  els.errorTaxonomyPanel.hidden = false;

  els.leaderboardBody.innerHTML = models
    .map((m) => {
      const d = perModel[m];
      const bt = d.by_tier || {};
      return `
        <tr>
          <th scope="row"><code>${esc(m)}</code></th>
          <td><strong>${fmtPct(d.overall_acc)}</strong></td>
          <td>${fmtPct(bt.EASY)}</td>
          <td>${fmtPct(bt.MEDIUM)}</td>
          <td>${fmtPct(bt.HARD)}</td>
          <td>${fmtPct(d.cfs)}</td>
          <td>${fmtPct(d.stubbornness_rate)}</td>
          <td>${fmtPct(d.blind_acc)}</td>
          <td>${fmtSignedPct(d.visual_gain)}</td>
          <td>${fmtPct(d.json_compliance)}</td>
        </tr>
      `;
    })
    .join("");

  const cats = [
    "JSON_PARSE_ERROR",
    "VISUAL_BLINDNESS_VALVE",
    "VISUAL_BLINDNESS_CROSSING",
    "VISUAL_BLINDNESS_DIRECTION",
    "SIGNAL_FLUID_CONFUSION",
    "MULTI_HOP_REASONING_ERROR",
  ];
  els.taxonomyBody.innerHTML = models
    .map((m) => {
      const ec = perModel[m].error_counts || {};
      const cells = cats.map((c) => `<td>${ec[c] || 0}</td>`).join("");
      return `<tr><th scope="row"><code>${esc(m)}</code></th>${cells}</tr>`;
    })
    .join("");

  const charts = run.eval?.charts || [];
  if (charts.length) {
    els.chartsPanel.hidden = false;
    els.chartsGrid.innerHTML = charts
      .map(
        (c) => `
        <div class="chart-card" data-chart-url="${esc(c.url)}" data-chart-name="${esc(c.name)}">
          <img src="${esc(c.url)}" alt="${esc(c.name)}" loading="lazy" />
          <div class="chart-title">${esc(c.name.replaceAll("_", " "))}</div>
        </div>
      `
      )
      .join("");
    els.chartsGrid.querySelectorAll(".chart-card").forEach((card) => {
      card.addEventListener("click", () => {
        openImageModal(card.dataset.chartUrl, card.dataset.chartName.replaceAll("_", " "));
      });
    });
  } else {
    els.chartsPanel.hidden = true;
  }
}

function renderCfModels(pair) {
  if (!pair.models || !pair.models.length) {
    return `<p class="muted" style="margin-top:0.75rem;">No VLM predictions recorded for this pair yet.</p>`;
  }
  return `
    <div class="cf-models-row">
      ${pair.models
        .map((m) => {
          let badge = `<span class="badge badge-warn">PARTIAL</span>`;
          if (m.cfs_pass) badge = `<span class="badge badge-pass">CFS PASS &check;</span>`;
          else if (m.stubborn) badge = `<span class="badge badge-fail">STUBBORN (VALVE BLIND)</span>`;
          const bPred = m.base ? JSON.stringify(m.base.parsed_json) : "N/A";
          const ePred = m.edit ? JSON.stringify(m.edit.parsed_json) : "N/A";
          return `
            <div class="cf-model-chip">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;margin-bottom:0.35rem;">
                <code>${esc(m.model_id)}</code>
                ${badge}
              </div>
              <div><strong>Base:</strong> <code>${esc(bPred)}</code></div>
              <div><strong>Edit:</strong> <code>${esc(ePred)}</code></div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderCounterfactuals(run) {
  const pairs = run.pairs || [];
  if (!pairs.length) {
    els.cfEmpty.hidden = false;
    els.cfSideContainer.innerHTML = "";
    els.cfFlipContainer.innerHTML = "";
    return;
  }
  els.cfEmpty.hidden = true;

  // Side-by-side cards
  els.cfSideContainer.innerHTML = pairs
    .map((p) => {
      const hlStyle = state.highlightValve
        ? computeHighlightStyle(p.edit_bbox_viewbox, p.viewBox)
        : null;
      const hlHtml = hlStyle ? `<div class="valve-highlight" style="${hlStyle}"></div>` : "";
      return `
        <article class="cf-card">
          <div class="cf-card-head">
            <div>
              <strong>${esc(p.pair_id)}</strong>
              <span class="badge">${esc(p.tier)}</span>
              <span class="badge">${esc(p.edit_type || "VALVE_STATE_FLIP")}</span>
            </div>
            <span class="muted">GT: <code>${esc(JSON.stringify(p.base.ground_truth))}</code> &rarr; <code>${esc(JSON.stringify(p.edit.ground_truth))}</code></span>
          </div>
          <p class="cf-desc">${esc(p.description || p.question)}</p>
          <div class="cf-images-grid">
            <div class="cf-image-box">
              <div class="cf-image-bar">
                <span>BASE &mdash; ${esc(p.base.diagram_id)}</span>
                <span class="badge">${esc(JSON.stringify(p.base.ground_truth))}</span>
              </div>
              <div class="schematic-stage" data-zoom-src="${esc(p.base.image_url)}" data-zoom-title="BASE: ${esc(p.base.diagram_id)}" data-zoom-sub="${esc(p.base.reasoning_trace)}" data-zoom-hl="${esc(hlStyle || "")}">
                <img src="${esc(p.base.image_url)}" alt="Base diagram ${esc(p.base.diagram_id)}" />
                ${hlHtml}
              </div>
            </div>
            <div class="cf-image-box">
              <div class="cf-image-bar">
                <span>EDIT &mdash; ${esc(p.edit.diagram_id)}</span>
                <span class="badge badge-warn">${esc(JSON.stringify(p.edit.ground_truth))}</span>
              </div>
              <div class="schematic-stage" data-zoom-src="${esc(p.edit.image_url)}" data-zoom-title="EDIT: ${esc(p.edit.diagram_id)}" data-zoom-sub="${esc(p.edit.reasoning_trace)}" data-zoom-hl="${esc(hlStyle || "")}">
                <img src="${esc(p.edit.image_url)}" alt="Edit diagram ${esc(p.edit.diagram_id)}" />
                ${hlHtml}
              </div>
            </div>
          </div>
          ${renderCfModels(p)}
        </article>
      `;
    })
    .join("");

  // Flip-toggle cards (instant flicker compare on same viewport)
  els.cfFlipContainer.innerHTML = pairs
    .map((p) => {
      const activeRole = state.flipModeRoles[p.pair_id] || "base";
      const cur = activeRole === "edit" ? p.edit : p.base;
      const hlStyle = state.highlightValve
        ? computeHighlightStyle(p.edit_bbox_viewbox, p.viewBox)
        : null;
      const hlHtml = hlStyle ? `<div class="valve-highlight" style="${hlStyle}"></div>` : "";
      return `
        <article class="cf-card">
          <div class="cf-flip-bar">
            <div>
              <strong>${esc(p.pair_id)}</strong>
              <span class="badge">${esc(p.tier)}</span>
              <span class="badge ${activeRole === "edit" ? "badge-warn" : ""}">Viewing: ${activeRole.toUpperCase()}</span>
            </div>
            <button type="button" class="btn btn-primary flip-toggle-btn" data-pair-id="${esc(p.pair_id)}">
              Flip to ${activeRole === "base" ? "EDIT" : "BASE"}
            </button>
          </div>
          <p class="cf-desc">${esc(p.description || p.question)} &mdash; <strong>Ground Truth (${activeRole.toUpperCase()}):</strong> <code>${esc(JSON.stringify(cur.ground_truth))}</code></p>
          <div class="cf-image-box" style="max-width:960px;margin:0 auto;">
            <div class="schematic-stage" data-zoom-src="${esc(cur.image_url)}" data-zoom-title="${activeRole.toUpperCase()}: ${esc(cur.diagram_id)}" data-zoom-sub="${esc(cur.reasoning_trace)}" data-zoom-hl="${esc(hlStyle || "")}">
              <img src="${esc(cur.image_url)}" alt="${activeRole} diagram ${esc(cur.diagram_id)}" />
              ${hlHtml}
            </div>
          </div>
          ${renderCfModels(p)}
        </article>
      `;
    })
    .join("");

  document.querySelectorAll(".schematic-stage").forEach((stage) => {
    stage.addEventListener("click", () => {
      openImageModal(
        stage.dataset.zoomSrc,
        stage.dataset.zoomTitle,
        stage.dataset.zoomSub,
        stage.dataset.zoomHl || null
      );
    });
  });

  document.querySelectorAll(".flip-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pid = btn.dataset.pairId;
      state.flipModeRoles[pid] = state.flipModeRoles[pid] === "edit" ? "base" : "edit";
      renderCounterfactuals(run);
    });
  });
}

function renderTasks(run) {
  const tasksById = Object.fromEntries((run.tasks || []).map((t) => [t.task_id, t]));
  const evalResults = run.eval?.results || [];
  const mmResults = evalResults.filter((r) => r.prompt_mode === "multimodal");
  const blindIndex = {};
  evalResults
    .filter((r) => r.prompt_mode === "text_only")
    .forEach((r) => {
      blindIndex[`${r.model_id}::${r.task_id}`] = r;
    });

  const fModel = els.filterModel.value;
  const fTier = els.filterTier.value;
  const fTaskType = els.filterTaskType.value;
  const fOutcome = els.filterOutcome.value;
  const fError = els.filterError.value;

  let items = [];
  if (mmResults.length) {
    items = mmResults
      .map((r) => ({ evalRec: r, task: tasksById[r.task_id] }))
      .filter(({ evalRec, task }) => {
        if (!task) return false;
        if (fModel !== "ALL" && evalRec.model_id !== fModel) return false;
        if (fTier !== "ALL" && evalRec.difficulty_tier !== fTier) return false;
        if (fTaskType !== "ALL" && evalRec.task_type !== fTaskType) return false;
        if (fOutcome === "FAIL" && evalRec.primary_score >= 1.0) return false;
        if (fOutcome === "PASS" && evalRec.primary_score < 1.0) return false;
        if (fError !== "ALL" && evalRec.error_category !== fError) return false;
        return true;
      });
  } else {
    items = (run.tasks || [])
      .map((t) => ({ evalRec: null, task: t }))
      .filter(({ task }) => {
        if (fTier !== "ALL" && task.difficulty_tier !== fTier) return false;
        if (fTaskType !== "ALL" && task.task_type !== fTaskType) return false;
        return true;
      });
  }

  els.taskCountBadge.textContent = `${items.length} shown`;
  if (!items.length) {
    els.tasksGrid.innerHTML = `<div class="inline-notice">No tasks match the current filters.</div>`;
    return;
  }

  els.tasksGrid.innerHTML = items
    .map(({ evalRec, task }) => {
      let statusBadge = `<span class="badge">GROUND TRUTH</span>`;
      let predBlock = "";
      if (evalRec) {
        const passed = evalRec.primary_score >= 1.0;
        statusBadge = passed
          ? `<span class="badge badge-pass">PASS (${evalRec.primary_score.toFixed(2)})</span>`
          : `<span class="badge badge-fail">${esc(evalRec.error_category || "FAIL")} (${evalRec.primary_score.toFixed(2)})</span>`;
        const blind = blindIndex[`${evalRec.model_id}::${evalRec.task_id}`];
        const blindHtml = blind
          ? `<div class="kv-line"><strong>Blind Baseline:</strong> <code>${esc(JSON.stringify(blind.parsed_json))}</code> (score ${blind.primary_score.toFixed(2)})</div>`
          : "";
        predBlock = `
          <div class="kv-line"><strong>Model:</strong> <code>${esc(evalRec.model_id)}</code> &middot; ${(evalRec.latency_ms / 1000).toFixed(2)}s</div>
          <div class="kv-line"><strong>Predicted:</strong> <code>${esc(JSON.stringify(evalRec.parsed_json))}</code></div>
          ${blindHtml}
        `;
      }
      return `
        <article class="task-card">
          <div class="task-card-top">
            <div>
              <strong><code>${esc(task.task_id)}</code></strong>
              <span class="badge">${esc(task.difficulty_tier)}</span>
              <span class="badge">${esc(task.task_type)}</span>
            </div>
            ${statusBadge}
          </div>
          <div class="task-thumb" data-zoom-src="${esc(task.image_url)}" data-zoom-title="${esc(task.task_id)}" data-zoom-sub="${esc(task.question)}">
            <img src="${esc(task.image_url)}" alt="${esc(task.diagram_id)}" loading="lazy" />
          </div>
          <p class="muted">${esc(task.question)}</p>
          <div class="task-meta-grid">
            <div class="kv-line"><strong>Ground Truth:</strong> <code>${esc(JSON.stringify(task.ground_truth))}</code></div>
            ${predBlock}
            <div class="kv-line"><strong>Solver Trace:</strong> <span class="muted">${esc(task.reasoning_trace)}</span></div>
          </div>
        </article>
      `;
    })
    .join("");

  els.tasksGrid.querySelectorAll(".task-thumb").forEach((thumb) => {
    thumb.addEventListener("click", () => {
      openImageModal(thumb.dataset.zoomSrc, thumb.dataset.zoomTitle, thumb.dataset.zoomSub);
    });
  });
}

function renderDiagrams(run) {
  const diagrams = run.diagrams || [];
  els.diagramCountBadge.textContent = `${diagrams.length} bundle(s)`;
  els.diagramsGrid.innerHTML = diagrams
    .map((d) => {
      const k = d.achieved_knobs || {};
      const v = d.valve_states || {};
      return `
        <article class="diagram-card">
          <div class="task-card-top">
            <div>
              <strong><code>${esc(d.diagram_id)}</code></strong>
              <span class="badge">${esc(d.tier)}</span>
              <span class="badge ${d.role === "edit" ? "badge-warn" : ""}">${esc(d.role.toUpperCase())}</span>
            </div>
            ${d.svg_url ? `<a href="${esc(d.svg_url)}" target="_blank" rel="noopener" class="muted">Raw SVG &nearr;</a>` : ""}
          </div>
          <div class="task-thumb" data-zoom-src="${esc(d.png_url)}" data-zoom-title="${esc(d.diagram_id)}" data-zoom-sub="Family: ${esc(d.family)} · Seed ${esc(d.seed)}">
            <img src="${esc(d.png_url)}" alt="${esc(d.diagram_id)}" loading="lazy" />
          </div>
          <div class="diagram-stats">
            <span class="stat-pill">Family: <strong>${esc(d.family)}</strong></span>
            <span class="stat-pill">Equipment: <strong>${k.equipment_count ?? "?"}</strong></span>
            <span class="stat-pill">Crossings: <strong>${k.crossing_count ?? "?"}</strong></span>
            <span class="stat-pill">Manual Valves: <strong>${v.open_manual ?? 0} open / ${v.closed_manual ?? 0} closed</strong></span>
          </div>
        </article>
      `;
    })
    .join("");

  els.diagramsGrid.querySelectorAll(".task-thumb").forEach((thumb) => {
    thumb.addEventListener("click", () => {
      openImageModal(thumb.dataset.zoomSrc, thumb.dataset.zoomTitle, thumb.dataset.zoomSub);
    });
  });
}

els.runSelect.addEventListener("change", () => loadRun(els.runSelect.value));
els.refreshBtn.addEventListener("click", () => fetchRuns());

fetchRuns();
