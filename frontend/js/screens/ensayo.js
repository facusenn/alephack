// Paso 1 · Ensayo: lote (demo, dibujado o subido) + ensayo de ejemplo + resumen de lo cargado.
// El formulario completo con chips de origen y el asistente vienen después (SPEC › Pantallas › Ensayo).
/* global L */
import { EXAMPLE_BLURBS } from "../api.js";
import { showField, clearStrips, escapeHTML, treatmentSwatch, showZones, clearZones, ZONE_COLORS } from "../map.js";
import { errorAlert } from "../ui.js";
import { initDrawUI, startDrawing, editField, stopDrawing, isDrawing } from "../draw.js";
import { defaultForm, renderForm, validateForm, scenarioFrom } from "../trial-form.js";
import { treatmentColors } from "../colors.js";

const SOURCE_CHIP = {
  user: `<span class="chip user">Lo cargaste vos</span>`,
  file: `<span class="chip file">Del archivo</span>`,
  inferred: `<span class="chip inferred">Sugerido, revisar</span>`,
};

let drawReady = false;

export function enter(ctx) {
  const { state } = ctx;
  clearStrips(state);
  if (state.field) showField(state.map, state.field, state);
  if (!state.lotId && state.ambient?.estado === "listo") showZones(state.map, state.ambient.zonas, state);
  setupMapTools(ctx);
  draw(ctx);
  if (!state.examples) loadExamples(ctx);
}

export function leave(ctx) {
  stopDrawing();
  clearZones(ctx.state);
  document.getElementById("map-empty").hidden = true;
}

async function loadExamples(ctx) {
  try {
    await ctx.loadExamples();
  } catch (err) {
    ctx.state.examplesError = err;
  }
  // Solo se actualiza la lista: redibujar el panel entero pisaría un "Cargando…" o un error en curso.
  renderExamples(ctx);
}

function renderExamples(ctx) {
  const { state, panel } = ctx;
  const box = panel.querySelector("[data-examples]");
  if (!box || state.screen !== "ensayo" || mode(state) !== "ejemplo") return;
  box.innerHTML = examplesHTML(state);
  box.querySelector("[data-retry-examples]")?.addEventListener("click", () => { state.examplesError = null; renderExamples(ctx); loadExamples(ctx); });
  box.querySelectorAll("input[name=trial]").forEach((r) => r.addEventListener("change", () => {
    ctx.pickExample(r.value);
    drawSummary(ctx);
    updateGenerate(ctx);
  }));
}

function setupMapTools(ctx) {
  const { state } = ctx;
  const empty = document.getElementById("map-empty");
  empty.hidden = Boolean(state.field);

  document.getElementById("load-demo").onclick = async () => {
    clearTimeout(pollTimer); clearZones(state); state.ambient = null;
    const lot = await ctx.withLoading("Cargando el lote demo…", () => ctx.loadDemoLot());
    if (lot) fieldLoaded(ctx);
  };
  document.getElementById("upload-geojson").onchange = (e) => readUpload(ctx, e.target);

  if (!drawReady) { initDrawUI(); drawReady = true; }
  document.getElementById("start-draw").onclick = () => { beginDraw(ctx); draw(ctx); };
}

function beginDraw(ctx) {
  const empty = document.getElementById("map-empty");
  empty.hidden = true;
  startDrawing(ctx.state.map, {
    onDone: (fc) => setOwnField(ctx, fc, "user"),
    onCancel: () => { if (!ctx.state.field) { empty.hidden = false; document.getElementById("start-draw").focus(); } },
  });
}

function beginEdit(ctx) {
  const { state } = ctx;
  state.fieldLayer?.remove();
  editField(state.map, state.field, {
    onDone: (fc) => setOwnField(ctx, fc, "user"),
    onCancel: () => { showField(state.map, state.field, state); draw(ctx); },
  });
}

// Lote dibujado o subido: no tiene capas en el motor (lotId = null) y se diseña a ciegas.
function setOwnField(ctx, fc, source) {
  Object.assign(ctx.state, { field: fc, fieldSource: source, lotId: null, design: null, report: null, ambient: null });
  clearZones(ctx.state);
  if (ctx.state.trialMode !== "propio") switchMode(ctx, "propio", false);
  fieldLoaded(ctx);
  startAmbient(ctx);
}

// ---------- ambientación satelital del lote marcado (backend/lot_layers.py) ----------
let pollTimer = null;
async function startAmbient(ctx) {
  const { state } = ctx;
  clearTimeout(pollTimer);
  const field = state.field;
  try {
    state.ambient = await ctx.api.ownLot(field);
  } catch (err) {
    state.ambient = { estado: "error", mensaje: err.message };
  }
  if (state.field !== field) return;
  onAmbient(ctx);
}

function onAmbient(ctx) {
  const { state } = ctx;
  const a = state.ambient;
  if (!a) return;
  if (a.estado === "listo" && a.zonas) showZones(state.map, a.zonas, state);
  renderAmbient(ctx);
  if (a.estado === "calculando" || a.estado === "pendiente") {
    const field = state.field;
    pollTimer = setTimeout(async () => {
      if (state.field !== field || !a.id) return;
      try { state.ambient = await ctx.api.ownLotStatus(a.id); } catch { /* reintenta en el próximo ciclo */ }
      if (state.field === field) onAmbient(ctx);
    }, 5000);
  }
}

function renderAmbient(ctx) {
  const box = ctx.panel.querySelector("[data-ambient]");
  if (!box || ctx.state.screen !== "ensayo") return;
  box.innerHTML = ambientHTML(ctx.state.ambient);
}

function ambientHTML(a) {
  if (!a || a.estado === "no_disponible") return "";
  if (a.estado === "calculando" || a.estado === "pendiente") {
    const paso = (a.paso ?? 0) + 1, total = a.pasos_total ?? 4;
    return `<div class="ambient">
      <p><b>Analizando tu lote con imágenes satelitales…</b> Paso ${paso} de ${total}: ${escapeHTML(a.mensaje ?? "")}.</p>
      <progress max="${total}" value="${paso - 0.5}" aria-label="Avance de la ambientación">${paso} de ${total}</progress>
      <p class="muted">Tarda unos minutos. Mientras, cargá el ensayo: si generás el diseño antes de que termine, se hace a ciegas.</p>
    </div>`;
  }
  if (a.estado === "listo") {
    const r = a.resumen ?? {};
    const z = r.zonas_ha ?? {};
    const zonas = ["baja", "media", "alta"].filter((k) => z[k] != null)
      .map((k) => `<span class="zone-key"><i style="background:${ZONE_COLORS[k]}"></i>${k} ${fmt(z[k])} ha</span>`).join("");
    return `<div class="ambient ok">
      <p><b>Ambientes listos.</b> ${r.campanias ? `Analizamos ${r.campanias} campañas${r.secas ? ` (${r.secas} secas)` : ""} con imágenes satelitales y el relieve del lote.` : ""} El diseño va a ubicar los bloques donde el lote es más parejo.</p>
      ${zonas ? `<p class="zones">Productividad: ${zonas}</p>` : ""}
    </div>`;
  }
  return `<p class="muted ambient">${escapeHTML(a.mensaje || "No se pudo analizar el lote con imágenes satelitales. El diseño se hace a ciegas.")}</p>`;
}

// Con el lote demo se puede elegir un ejemplo o cargar el propio; con un lote propio, solo el propio.
const mode = (state) => (state.lotId ? state.trialMode : "propio");

function switchMode(ctx, m, redraw = true) {
  const { state } = ctx;
  state.trialMode = m;
  Object.assign(state, { design: null, report: null, prices: null });
  if (m === "propio") {
    state.form ??= defaultForm();
    syncScenarioFromForm(state);
  } else {
    const ex = state.trialKey && state.examples?.find((e) => e.id === state.trialKey);
    state.scenario = ex ? structuredClone(ex.escenario) : null;
    state.colorInfo = state.scenario ? treatmentColors(state.scenario.tratamientos, state.scenario.testigo) : null;
  }
  if (redraw) draw(ctx);
}

function syncScenarioFromForm(state) {
  state.scenario = scenarioFrom(state.form);
  const trts = state.scenario.tratamientos.filter(Boolean);
  state.colorInfo = trts.length ? treatmentColors(trts, state.scenario.testigo) : null;
}

function renderTrialForm(ctx) {
  const { state, panel } = ctx;
  const box = panel.querySelector("[data-trial-form]");
  if (!box) return;
  state.form ??= defaultForm();
  renderForm(box, state.form, () => {
    syncScenarioFromForm(state);
    Object.assign(state, { design: null, report: null });
    updateGenerate(ctx);
  });
}

function fieldLoaded(ctx) {
  showField(ctx.state.map, ctx.state.field, ctx.state);
  document.getElementById("map-empty").hidden = true;
  draw(ctx);
}

async function readUpload(ctx, input) {
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  try {
    const gj = JSON.parse(await file.text());
    const features = gj.type === "FeatureCollection" ? gj.features : gj.type === "Feature" ? [gj] : [{ type: "Feature", geometry: gj, properties: {} }];
    const polys = features.filter((f) => ["Polygon", "MultiPolygon"].includes(f?.geometry?.type));
    if (!polys.length) throw new Error("El archivo no tiene ningún polígono. Subí el contorno del lote en GeoJSON (EPSG:4326).");
    setOwnField(ctx, { type: "FeatureCollection", features: [polys[0]] }, "file");
  } catch (err) {
    const msg = err instanceof SyntaxError ? "No se pudo leer el archivo: no es un GeoJSON válido." : err.message;
    showInlineError(ctx, { message: msg });
  }
}

function showInlineError(ctx, err) {
  const box = ctx.panel.querySelector("[data-errors]");
  if (box) { box.innerHTML = errorAlert(err); box.hidden = false; }
}

function fieldHectares(fc) {
  let m2 = 0;
  for (const f of fc.features) {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    for (const p of polys) m2 += L.GeometryUtil.geodesicArea(p[0].map(([x, y]) => L.latLng(y, x)));
  }
  return m2 / 10000;
}

function examplesHTML(state) {
  if (state.examplesError) {
    return `<ul class="alerts">${errorAlert(state.examplesError)}</ul>
      <div class="btnrow" style="margin-top:8px"><button type="button" class="btn btn-secondary" data-retry-examples>Reintentar</button></div>`;
  }
  if (!state.examples) return `<p class="state-msg" role="status">Cargando los ensayos de ejemplo…</p>`;
  return `<fieldset class="choices">
    <legend class="muted" style="padding:0;margin-bottom:8px">Ensayos de ejemplo sobre el lote demo</legend>
    ${state.examples.map((t) => `
      <label class="choice"><input type="radio" name="trial" value="${escapeHTML(t.id)}" ${state.trialKey === t.id ? "checked" : ""}>
        <strong>${escapeHTML(t.nombre)}</strong><span>${escapeHTML(EXAMPLE_BLURBS[t.id] ?? "")}</span></label>`).join("")}
  </fieldset>`;
}

function draw(ctx) {
  const { state, panel } = ctx;
  const ha = state.field ? fieldHectares(state.field).toLocaleString("es-AR", { maximumFractionDigits: 1 }) : null;

  panel.innerHTML = `
    <div>
      <h1 class="screen-title">Cargar el ensayo</h1>
      <p class="lede">Elegí el lote y qué querés probar. El diseño (bloques, franjas y sorteo) lo arma el motor.</p>
    </div>
    <ul class="alerts" data-errors hidden></ul>

    <section aria-labelledby="h-lote">
      <h2 class="section-label" id="h-lote">Lote</h2>
      ${state.field ? `
        <dl class="facts">
          <div><dt>${state.lotId ? "Lote demo (sudeste de Córdoba)" : "Tu lote"} ${SOURCE_CHIP[state.fieldSource]}</dt><span class="lead"></span><dd class="num">${ha} ha</dd></div>
        </dl>
        <div class="btnrow">
          ${state.lotId ? "" : `<button type="button" class="btn btn-secondary" data-edit-field>Ajustar esquinas</button>`}
          <button type="button" class="btn btn-ghost" data-clear-field>Cambiar lote</button></div>
        ${state.lotId ? "" : `<div data-ambient aria-live="polite">${ambientHTML(state.ambient)}</div>`}`
      : isDrawing()
        ? `<p class="muted">Estás marcando el lote en el mapa. Seguí las indicaciones de la barra de abajo.</p>`
        : `<p class="muted">Todavía no hay lote. Marcalo en el mapa, usá el lote demo o subí un archivo.</p>
           <div class="btnrow"><button type="button" class="btn btn-secondary" data-start-draw>Marcar mi lote en el mapa</button></div>`}
    </section>

    <section aria-labelledby="h-trial">
      <h2 class="section-label" id="h-trial">Qué querés probar</h2>
      ${state.lotId ? `
      <div class="seg" role="radiogroup" aria-label="Tipo de ensayo">
        <label><input type="radio" name="trial-mode" value="ejemplo" ${mode(state) === "ejemplo" ? "checked" : ""}> Un ensayo de ejemplo</label>
        <label><input type="radio" name="trial-mode" value="propio" ${mode(state) === "propio" ? "checked" : ""}> Mi propio ensayo</label>
      </div>` : ""}
      ${mode(state) === "ejemplo" ? `<div data-examples></div>` : `<div data-trial-form></div>`}
    </section>

    <section aria-labelledby="h-summary" data-summary ${state.scenario ? "" : "hidden"}></section>

    <div class="actions btnrow">
      <button type="button" class="btn btn-primary" data-generate>Generar diseño</button>
      <p class="hint" data-hint></p>
    </div>`;

  panel.querySelector("[data-edit-field]")?.addEventListener("click", () => beginEdit(ctx));
  panel.querySelector("[data-start-draw]")?.addEventListener("click", () => { beginDraw(ctx); draw(ctx); });
  panel.querySelector("[data-clear-field]")?.addEventListener("click", () => {
    clearTimeout(pollTimer); clearZones(state);
    Object.assign(state, { field: null, lotId: null, design: null, report: null, ambient: null });
    state.fieldLayer?.remove(); state.fieldLayer = null;
    document.getElementById("map-empty").hidden = false;
    draw(ctx);
  });
  panel.querySelectorAll("input[name=trial-mode]").forEach((r) => r.addEventListener("change", () => {
    switchMode(ctx, r.value);
    panel.querySelector(`input[name=trial-mode][value="${r.value}"]`)?.focus();
  }));
  if (mode(state) === "ejemplo") renderExamples(ctx);
  else { if (!state.form) switchMode(ctx, "propio", false); renderTrialForm(ctx); }
  panel.querySelector("[data-generate]").addEventListener("click", () => generate(ctx));
  if (state.scenario && mode(state) === "ejemplo") drawSummary(ctx);
  updateGenerate(ctx);
}

function drawSummary(ctx) {
  const s = ctx.state.scenario;
  const section = ctx.panel.querySelector("[data-summary]");
  const info = ctx.state.colorInfo;
  const chip = SOURCE_CHIP.file;
  const machines = (s.maquinas_tratamiento ?? []).map((m) =>
    `<div><dt>${escapeHTML(cap(m.nombre))}${m.voleo ? " (al voleo)" : ""} ${chip}</dt><span class="lead"></span><dd class="num">${fmt(m.ancho_m)} m</dd></div>`).join("");
  section.hidden = false;
  section.innerHTML = `
    <h2 class="section-label" id="h-summary">Datos del ensayo</h2>
    <dl class="facts">
      <div><dt>Cultivo ${chip}</dt><span class="lead"></span><dd>${escapeHTML(cap(s.cultivo ?? "—"))}</dd></div>
      <div><dt>Repeticiones (bloques) ${chip}</dt><span class="lead"></span><dd class="num">${s.repeticiones ?? "—"}</dd></div>
      ${machines}
      <div><dt>Cabezal de la cosechadora ${chip}</dt><span class="lead"></span><dd class="num">${fmt(s.ancho_cabezal_m)} m</dd></div>
    </dl>
    <h3 class="section-label" style="margin-top:16px">Tratamientos</h3>
    <div class="order">${info.order.map((t, i) =>
      `<span class="trt">${treatmentSwatch(info.colors.get(t))}T${i + 1} · ${escapeHTML(t)}${t === info.control && !/testigo/i.test(t) ? " (testigo)" : ""}</span>`).join("")}</div>`;
}

function updateGenerate(ctx) {
  const { state, panel } = ctx;
  const btn = panel.querySelector("[data-generate]");
  const hint = panel.querySelector("[data-hint]");
  let reason = "";
  let fixable = false;
  if (!state.field) reason = "Falta el lote: marcalo en el mapa o usá el lote demo.";
  else if (mode(state) === "propio") {
    const errs = Object.keys(validateForm(state.form ?? defaultForm()));
    if (errs.length) { reason = `Faltan ${errs.length === 1 ? "1 dato" : `${errs.length} datos`} del ensayo.`; fixable = true; }
  } else if (!state.scenario) reason = "Elegí qué querés probar.";
  // Con datos incompletos el botón sigue activo: al tocarlo muestra qué falta y lleva al primer campo.
  btn.disabled = Boolean(reason) && !fixable;
  btn.dataset.incomplete = fixable ? "1" : "";
  hint.id = "generate-hint";
  if (reason) btn.setAttribute("aria-describedby", "generate-hint"); else btn.removeAttribute("aria-describedby");
  hint.textContent = reason;
}

async function generate(ctx) {
  const { state, panel } = ctx;
  if (mode(state) === "propio" && Object.keys(validateForm(state.form)).length) {
    state.form.showAll = true;
    renderTrialForm(ctx);
    const box = panel.querySelector("[data-trial-form]");
    const bad = box.querySelector('[aria-invalid="true"]') ?? box.querySelector(".field-err:not([hidden])")?.closest(".tf-field,.tf-group")?.querySelector("input,select");
    bad?.focus();
    bad?.scrollIntoView({ block: "center", behavior: "smooth" });
    return;
  }
  if (!state.scenario) return;
  const design = await ctx.withLoading("Calculando el diseño (unos segundos)…", () => ctx.runDesign(), () => generate(ctx));
  if (design) ctx.go("diseno");
}

const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
const fmt = (n) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: 1 }));
