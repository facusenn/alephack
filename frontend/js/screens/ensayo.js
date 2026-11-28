// Paso 1 · Ensayo: lote (ejemplo, dibujado o subido) + ensayo de ejemplo + resumen de lo cargado.
// El formulario completo con chips de origen y el asistente vienen después (SPEC › Pantallas › Ensayo).
/* global L */
import { SAMPLE_TRIALS } from "../api.js";
import { showField, clearStrips, escapeHTML, treatmentSwatch } from "../map.js";
import { treatmentColors } from "../colors.js";

const SOURCE_CHIP = {
  user: `<span class="chip user">Lo cargaste vos</span>`,
  file: `<span class="chip file">Del archivo</span>`,
  inferred: `<span class="chip inferred">Sugerido, revisar</span>`,
};

let drawControl = null;

export function enter(ctx) {
  const { state } = ctx;
  clearStrips(state);
  if (state.field) showField(state.map, state.field, state);
  setupMapTools(ctx);
  draw(ctx);
}

export function leave(ctx) {
  if (drawControl) { ctx.state.map.removeControl(drawControl); drawControl = null; }
  ctx.state.map.off(L.Draw.Event.CREATED);
  document.getElementById("map-empty").hidden = true;
}

function setupMapTools(ctx) {
  const { state, api } = ctx;
  const empty = document.getElementById("map-empty");
  empty.hidden = Boolean(state.field);

  document.getElementById("load-demo").onclick = async () => {
    const fc = await ctx.withLoading("Cargando el lote demo…", () => api.loadDemoField());
    if (fc) setField(ctx, fc, "file", true);
  };
  document.getElementById("upload-geojson").onchange = (e) => readUpload(ctx, e.target);

  if (!drawControl) {
    drawControl = new L.Control.Draw({
      position: "topleft",
      draw: { polygon: { showArea: true, metric: true, shapeOptions: { color: "#15241B" } },
        polyline: false, rectangle: false, circle: false, marker: false, circlemarker: false },
    });
    state.map.addControl(drawControl);
  }
  state.map.off(L.Draw.Event.CREATED);
  state.map.on(L.Draw.Event.CREATED, (e) => {
    setField(ctx, { type: "FeatureCollection", features: [e.layer.toGeoJSON()] }, "user", false);
  });
}

function setField(ctx, fc, source, isDemo) {
  const { state } = ctx;
  state.field = fc;
  state.fieldSource = source;
  state.fieldIsDemo = isDemo;
  state.design = null;
  showField(state.map, fc, state);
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
    setField(ctx, { type: "FeatureCollection", features: [polys[0]] }, "file", false);
  } catch (err) {
    const msg = err instanceof SyntaxError ? "No se pudo leer el archivo: no es un GeoJSON válido." : err.message;
    showInlineError(ctx, msg);
  }
}

function showInlineError(ctx, msg) {
  const box = ctx.panel.querySelector("[data-errors]");
  if (box) { box.innerHTML = `<li class="alert err" role="alert"><b>Error</b><span>${escapeHTML(msg)}</span></li>`; box.hidden = false; }
}

function fieldHectares(fc) {
  let m2 = 0;
  for (const f of fc.features) {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    for (const p of polys) m2 += L.GeometryUtil.geodesicArea(p[0].map(([x, y]) => L.latLng(y, x)));
  }
  return m2 / 10000;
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
          <div><dt>${state.fieldIsDemo ? "Lote demo (sudeste de Córdoba)" : "Lote"} ${SOURCE_CHIP[state.fieldSource]}</dt><span class="lead"></span><dd class="num">${ha} ha</dd></div>
        </dl>
        <div class="btnrow"><button type="button" class="btn btn-ghost" data-clear-field>Cambiar lote</button></div>`
      : `<p class="muted">Todavía no hay lote. Dibujalo en el mapa con la herramienta de polígono, subí un GeoJSON o cargá el lote demo.</p>`}
    </section>

    <section aria-labelledby="h-trial">
      <h2 class="section-label" id="h-trial">Qué querés probar</h2>
      <fieldset class="choices">
        <legend class="muted" style="padding:0;margin-bottom:8px">Ensayos de ejemplo sobre el lote demo</legend>
        ${SAMPLE_TRIALS.map((t) => `
          <label class="choice"><input type="radio" name="trial" value="${t.key}" ${state.trialKey === t.key ? "checked" : ""}>
            <strong>${escapeHTML(t.title)}</strong><span>${escapeHTML(t.blurb)}</span></label>`).join("")}
      </fieldset>
    </section>

    <section aria-labelledby="h-summary" data-summary ${state.scenario ? "" : "hidden"}></section>

    <div class="actions btnrow">
      <button type="button" class="btn btn-primary" data-generate>Generar diseño</button>
      <p class="hint" data-hint></p>
    </div>`;

  panel.querySelector("[data-clear-field]")?.addEventListener("click", () => {
    state.field = null; state.design = null; state.fieldLayer?.remove(); state.fieldLayer = null;
    document.getElementById("map-empty").hidden = false;
    draw(ctx);
  });
  panel.querySelectorAll("input[name=trial]").forEach((r) => r.addEventListener("change", () => pickTrial(ctx, r.value)));
  panel.querySelector("[data-generate]").addEventListener("click", () => generate(ctx));
  if (state.scenario) drawSummary(ctx);
  updateGenerate(ctx);
}

async function pickTrial(ctx, key) {
  const { state, api } = ctx;
  state.trialKey = key;
  state.design = null;
  const section = ctx.panel.querySelector("[data-summary]");
  section.hidden = false;
  section.innerHTML = `<p class="state-msg" role="status">Leyendo el ensayo…</p>`;
  try {
    state.scenario = await api.loadScenario(key);
    drawSummary(ctx);
  } catch (err) {
    state.scenario = null;
    section.innerHTML = `<ul class="alerts"><li class="alert err" role="alert"><b>Error</b><span>${escapeHTML(err.message)}</span></li></ul>
      <button type="button" class="btn btn-primary" style="margin-top:12px">Reintentar</button>`;
    section.querySelector("button").onclick = () => pickTrial(ctx, key);
  }
  updateGenerate(ctx);
}

function drawSummary(ctx) {
  const s = ctx.state.scenario;
  const section = ctx.panel.querySelector("[data-summary]");
  const info = treatmentColors(s.tratamientos, s.testigo);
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
  else if (!state.trialKey || !state.scenario) reason = "Elegí qué querés probar.";
  else if (ctx.api.mode === "ejemplo" && !state.fieldIsDemo)
    reason = "Para diseñar sobre tu propio lote hace falta el motor (API). Mientras tanto, probá con el lote demo.";
  btn.disabled = Boolean(reason);
  hint.textContent = reason;
}

async function generate(ctx) {
  const { state, api } = ctx;
  const design = await ctx.withLoading("Calculando el diseño…", () => api.design(state.trialKey), () => generate(ctx));
  if (!design) return;
  state.design = design;
  state.colorInfo = treatmentColors(state.scenario.tratamientos, state.scenario.testigo);
  ctx.go("diseno");
}

const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
const fmt = (n) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: 1 }));
