// Paso 1 · Ensayo: lote (demo, dibujado o subido) + ensayo de ejemplo + resumen de lo cargado.
// El formulario completo con chips de origen y el asistente vienen después (SPEC › Pantallas › Ensayo).
/* global L */
import { EXAMPLE_BLURBS } from "../api.js";
import { showField, clearStrips, escapeHTML, treatmentSwatch } from "../map.js";
import { errorAlert } from "../ui.js";
import { initDrawUI, startDrawing, editField, stopDrawing, isDrawing } from "../draw.js";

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
  setupMapTools(ctx);
  draw(ctx);
  if (!state.examples) loadExamples(ctx);
}

export function leave(ctx) {
  stopDrawing();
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
  if (!box || state.screen !== "ensayo") return;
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

// Lote dibujado o subido: todavía no tiene capas en el motor (lotId = null).
function setOwnField(ctx, fc, source) {
  Object.assign(ctx.state, { field: fc, fieldSource: source, lotId: null, design: null, report: null });
  fieldLoaded(ctx);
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
          <button type="button" class="btn btn-ghost" data-clear-field>Cambiar lote</button></div>`
      : isDrawing()
        ? `<p class="muted">Estás marcando el lote en el mapa. Seguí las indicaciones de la barra de abajo.</p>`
        : `<p class="muted">Todavía no hay lote. Marcalo en el mapa, usá el lote demo o subí un archivo.</p>
           <div class="btnrow"><button type="button" class="btn btn-secondary" data-start-draw>Marcar mi lote en el mapa</button></div>`}
    </section>

    <section aria-labelledby="h-trial">
      <h2 class="section-label" id="h-trial">Qué querés probar</h2>
      <div data-examples></div>
    </section>

    <section aria-labelledby="h-summary" data-summary ${state.scenario ? "" : "hidden"}></section>

    <div class="actions btnrow">
      <button type="button" class="btn btn-primary" data-generate>Generar diseño</button>
      <p class="hint" data-hint></p>
    </div>`;

  panel.querySelector("[data-edit-field]")?.addEventListener("click", () => beginEdit(ctx));
  panel.querySelector("[data-start-draw]")?.addEventListener("click", () => { beginDraw(ctx); draw(ctx); });
  panel.querySelector("[data-clear-field]")?.addEventListener("click", () => {
    Object.assign(state, { field: null, lotId: null, design: null, report: null });
    state.fieldLayer?.remove(); state.fieldLayer = null;
    document.getElementById("map-empty").hidden = false;
    draw(ctx);
  });
  renderExamples(ctx);
  panel.querySelector("[data-generate]").addEventListener("click", () => generate(ctx));
  if (state.scenario) drawSummary(ctx);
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
  if (!state.field) reason = "Falta el lote.";
  else if (!state.scenario) reason = "Elegí qué querés probar.";
  else if (!state.lotId) reason = "Tu lote quedó marcado. Por ahora el motor solo tiene preparados el relieve, el satélite y los ambientes del lote demo: para ver un diseño, usá el lote demo.";
  btn.disabled = Boolean(reason);
  hint.textContent = reason;
}

async function generate(ctx) {
  const design = await ctx.withLoading("Calculando el diseño (unos segundos)…", () => ctx.runDesign(), () => generate(ctx));
  if (design) ctx.go("diseno");
}

const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
const fmt = (n) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: 1 }));
