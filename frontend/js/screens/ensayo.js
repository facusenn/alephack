// Paso 1 · Ensayo (SPEC › Pantallas › Ensayo): lote, formulario con chips de origen, opcionales
// (labores, históricos, suelo) y el asistente en un cajón lateral. Formulario y asistente escriben el
// mismo ensayo guardado (/trials/{id}); el diseño lo decide siempre el motor.
/* global L */
import { EXAMPLE_BLURBS } from "../api.js";
import { showField, clearStrips, escapeHTML, treatmentSwatch } from "../map.js";
import { errorAlert } from "../ui.js";

const SOURCE_CHIP = {
  user: `<span class="chip user">Lo cargaste vos</span>`,
  file: `<span class="chip file">Del archivo</span>`,
  inferred: `<span class="chip inferred">Sugerido, revisar</span>`,
  missing: `<span class="chip missing">Falta completar</span>`,
};

const CROPS = [["maíz", "Maíz"], ["soja", "Soja"], ["trigo", "Trigo"], ["girasol", "Girasol"], ["sorgo", "Sorgo"], ["cebada", "Cebada"]];
const GOALS = [
  ["general", "Comparar productos, híbridos o variedades"],
  ["fertilizacion_n", "Dosis o fuente de nitrógeno"],
  ["fertilizacion_p", "Dosis o fuente de fósforo"],
  ["por_ambiente", "Cómo responde cada ambiente (densidad, dosis)"],
];
const LABOR_TYPES = [["siembra", "Siembra"], ["fertilizacion", "Fertilización"], ["aplicacion_foliar", "Aplicación foliar"], ["pulverizacion", "Pulverización"], ["cosecha", "Cosecha"], ["otra", "Otra"]];

let drawControl = null;
let soilLayer = null;

// ---------- entrada y salida ----------
export function enter(ctx) {
  const { state } = ctx;
  clearStrips(state);
  if (state.field) showField(state.map, state.field, state);
  setupMapTools(ctx);
  showSoilSamples(ctx);
  draw(ctx);
  if (!state.examples) loadExamples(ctx);
  ctx.loadSchema().catch(() => {}); // solo marca qué campos son obligatorios
}

export function leave(ctx) {
  if (drawControl) { ctx.state.map.removeControl(drawControl); drawControl = null; }
  ctx.state.map.off(L.Draw.Event.CREATED);
  document.getElementById("map-empty").hidden = true;
  soilLayer?.remove(); soilLayer = null;
  closeDrawer();
}

async function loadExamples(ctx) {
  try { await ctx.loadExamples(); } catch (err) { ctx.state.examplesError = err; }
  // Solo se actualiza la lista: redibujar el panel entero pisaría un "Cargando…" o un error en curso.
  renderStart(ctx);
}

// ---------- mapa: lote demo, dibujado o subido ----------
function setupMapTools(ctx) {
  const { state } = ctx;
  document.getElementById("map-empty").hidden = Boolean(state.field);
  document.getElementById("load-demo").onclick = async () => {
    const lot = await ctx.withLoading("Cargando el lote demo…", () => ctx.loadDemoLot());
    if (lot) fieldLoaded(ctx);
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
  state.map.on(L.Draw.Event.CREATED, (e) => setOwnField(ctx, { type: "FeatureCollection", features: [e.layer.toGeoJSON()] }, "user"));
}

// Lote dibujado o subido: todavía no tiene capas en el motor (lotId = null), así que no hay ensayo guardado.
function setOwnField(ctx, fc, source) {
  Object.assign(ctx.state, { field: fc, fieldSource: source, lotId: null, trial: null, design: null, report: null });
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
    showTopError(ctx, { message: err instanceof SyntaxError ? "No se pudo leer el archivo: no es un GeoJSON válido." : err.message });
  }
}

function showSoilSamples(ctx) {
  soilLayer?.remove(); soilLayer = null;
  const pts = ctx.state.trial?.suelo?.muestras;
  if (!pts?.features?.length) return;
  soilLayer = L.geoJSON(pts, {
    pointToLayer: (_, latlng) => L.circleMarker(latlng, { radius: 5, color: "#15241B", weight: 1.5, fillColor: "#F2B233", fillOpacity: 1 }),
    onEachFeature: (f, l) => l.bindTooltip("Muestra de suelo", { className: "strip-tip" }),
  }).addTo(ctx.state.map);
}

function fieldHectares(fc) {
  let m2 = 0;
  for (const f of fc.features) {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    for (const p of polys) m2 += L.GeometryUtil.geodesicArea(p[0].map(([x, y]) => L.latLng(y, x)));
  }
  return m2 / 10000;
}

// ---------- panel ----------
function draw(ctx) {
  const { state, panel } = ctx;
  const ha = state.field ? fieldHectares(state.field).toLocaleString("es-AR", { maximumFractionDigits: 1 }) : null;
  panel.innerHTML = `
    <div>
      <h1 class="screen-title">Cargar el ensayo</h1>
      <p class="lede">Contanos qué querés probar. Bloques, franjas y sorteo los arma el motor.</p>
    </div>
    <ul class="alerts" data-errors hidden></ul>

    <section aria-labelledby="h-lote">
      <h2 class="section-label" id="h-lote">Lote</h2>
      ${state.field ? `
        <dl class="facts">
          <div><dt>${state.lotId ? "Lote demo (sudeste de Córdoba)" : "Tu lote"} ${SOURCE_CHIP[state.fieldSource]}</dt><span class="lead"></span><dd class="num">${ha} ha</dd></div>
        </dl>
        <div class="btnrow"><button type="button" class="btn btn-ghost" data-clear-field>Cambiar lote</button></div>`
      : `<p class="muted">Todavía no hay lote. Dibujalo en el mapa con la herramienta de polígono, subí un GeoJSON o cargá el lote demo.</p>`}
    </section>

    <section aria-labelledby="h-start" data-start></section>
    <div data-form></div>

    <div class="actions btnrow">
      <button type="button" class="btn btn-primary" data-generate>Generar diseño</button>
      <button type="button" class="btn btn-secondary" data-open-chat ${state.trial ? "" : "hidden"} aria-expanded="false" aria-controls="chat-drawer">Asistente</button>
      <span class="save-status" data-save-status role="status"></span>
      <p class="hint" data-hint></p>
    </div>`;

  panel.querySelector("[data-clear-field]")?.addEventListener("click", () => {
    Object.assign(state, { field: null, lotId: null, trial: null, design: null, report: null });
    state.fieldLayer?.remove(); state.fieldLayer = null;
    document.getElementById("map-empty").hidden = false;
    closeDrawer();
    draw(ctx);
  });
  panel.querySelector("[data-generate]").addEventListener("click", () => generate(ctx));
  panel.querySelector("[data-open-chat]").addEventListener("click", () => toggleDrawer(ctx));
  renderStart(ctx);
  renderForm(ctx);
  updateGenerate(ctx);
}

function showTopError(ctx, err) {
  const box = ctx.panel.querySelector("[data-errors]");
  if (box) { box.innerHTML = errorAlert(err); box.hidden = false; box.scrollIntoView({ block: "nearest" }); }
}

// "Qué querés probar": elegir un ejemplo o empezar vacío. Con un ensayo ya creado, se resume en una línea.
function renderStart(ctx) {
  const { state, panel } = ctx;
  const box = panel.querySelector("[data-start]");
  if (!box || state.screen !== "ensayo") return;
  if (!state.lotId) { box.innerHTML = ""; return; }
  if (state.trial) {
    const from = state.examples?.find((e) => e.id === state.trialKey)?.nombre;
    box.innerHTML = `<h2 class="section-label" id="h-start">Ensayo</h2>
      <p class="muted">${from ? `Empezaste desde el ejemplo «${escapeHTML(from)}». Cambiá lo que no coincida con tu campo.` : "Ensayo nuevo. Completá el formulario o contale al asistente."}
        Se guarda solo.</p>
      <div class="btnrow"><button type="button" class="btn btn-ghost" data-restart>Empezar otro ensayo</button></div>`;
    box.querySelector("[data-restart]").onclick = () => {
      Object.assign(state, { trial: null, trialKey: null, scenario: null, design: null, report: null });
      closeDrawer();
      draw(ctx);
    };
    return;
  }
  let list;
  if (state.examplesError) {
    list = `<ul class="alerts">${errorAlert(state.examplesError)}</ul><button type="button" class="btn btn-secondary" data-retry-examples>Reintentar</button>`;
  } else if (!state.examples) {
    list = `<p class="state-msg" role="status">Cargando los ensayos de ejemplo…</p>`;
  } else {
    list = `<div class="choices">${state.examples.map((t) => `
      <button type="button" class="choice choice-btn" data-example="${escapeHTML(t.id)}">
        <strong>${escapeHTML(t.nombre)}</strong><span>${escapeHTML(EXAMPLE_BLURBS[t.id] ?? "")}</span></button>`).join("")}
      <button type="button" class="choice choice-btn" data-example="">
        <strong>Empezar uno vacío</strong><span>Completás el formulario o se lo contás al asistente.</span></button></div>`;
  }
  box.innerHTML = `<h2 class="section-label" id="h-start">Qué querés probar</h2>${list}`;
  box.querySelector("[data-retry-examples]")?.addEventListener("click", () => { state.examplesError = null; renderStart(ctx); loadExamples(ctx); });
  box.querySelectorAll("[data-example]").forEach((b) => (b.onclick = () => startTrial(ctx, b.dataset.example || null)));
}

async function startTrial(ctx, exampleId) {
  const trial = await ctx.withLoading(exampleId ? "Cargando el ejemplo…" : "Creando el ensayo…", () => ctx.startTrial(exampleId), () => startTrial(ctx, exampleId));
  if (trial) { draw(ctx); showSoilSamples(ctx); }
}

// ---------- formulario ----------
function required(ctx) { return new Set(ctx.state.schema?.campos?.required ?? ["nombre", "objetivo", "tratamientos", "ancho_cabezal_m"]); }
function fieldOf(ctx, key) { return ctx.state.trial?.campos?.[key]; }
function sourceOf(ctx, key) {
  const f = fieldOf(ctx, key);
  if (f && f.value !== null && f.value !== "" && !(Array.isArray(f.value) && !f.value.length)) return f.source;
  return required(ctx).has(key) ? "missing" : null;
}

function chipHTML(ctx, keys) {
  const sources = keys.map((k) => sourceOf(ctx, k)).filter(Boolean);
  const s = sources.includes("missing") ? "missing" : sources.includes("inferred") ? "inferred" : sources.includes("user") ? "user" : sources[0];
  if (!s) return "";
  const confirm = s === "inferred" ? `<button type="button" class="btn btn-ghost btn-sm" data-confirm="${keys.filter((k) => sourceOf(ctx, k) === "inferred").join(",")}">Confirmar</button>` : "";
  return SOURCE_CHIP[s] + confirm;
}

function wrap(ctx, keys, label, inner, help = "", forId = null) {
  const inferred = keys.some((k) => sourceOf(ctx, k) === "inferred");
  return `<div class="field${inferred ? " is-inferred" : ""}" data-wrap="${keys.join(",")}">
    <div class="field-head">${forId ? `<label for="${forId}">${label}</label>` : `<span class="field-label">${label}</span>`}<span class="field-chip" data-chip="${keys.join(",")}">${chipHTML(ctx, keys)}</span></div>
    ${inner}${help ? `<p class="help">${help}</p>` : ""}</div>`;
}

const val = (ctx, key, fallback = "") => fieldOf(ctx, key)?.value ?? fallback;
const opts = (list, current) => list.map(([v, l]) => `<option value="${escapeHTML(v)}" ${v === current ? "selected" : ""}>${escapeHTML(l)}</option>`).join("");

function renderForm(ctx) {
  const { state, panel } = ctx;
  const box = panel.querySelector("[data-form]");
  if (!box) return;
  if (!state.trial) { box.innerHTML = ""; return; }
  const monitor = val(ctx, "monitor_rinde", true) !== false;
  box.innerHTML = `
    <section aria-labelledby="h-form" class="form-section">
      <h2 class="section-label" id="h-form">Datos del ensayo</h2>
      ${wrap(ctx, ["nombre"], "Nombre del ensayo", `<input id="f-nombre" type="text" data-field="nombre" value="${escapeHTML(val(ctx, "nombre"))}" placeholder="Ej.: Híbridos en el lote 7">`, "", "f-nombre")}
      <div class="field-row">
        ${wrap(ctx, ["cultivo"], "Cultivo", `<select id="f-cultivo" data-field="cultivo"><option value="">Elegí…</option>${opts(CROPS, val(ctx, "cultivo"))}</select>`, "", "f-cultivo")}
        ${wrap(ctx, ["repeticiones"], "Repeticiones (bloques)", `<input id="f-repeticiones" type="number" inputmode="numeric" min="3" max="10" step="1" data-field="repeticiones" data-type="int" value="${escapeHTML(val(ctx, "repeticiones", 4))}">`, "Mínimo 3. Con 4 o más se ven diferencias más chicas.", "f-repeticiones")}
      </div>
      ${wrap(ctx, ["objetivo"], "Qué querés averiguar", `<select id="f-objetivo" data-field="objetivo"><option value="">Elegí…</option>${opts(GOALS, val(ctx, "objetivo"))}</select>`, "", "f-objetivo")}
      ${treatmentsEditor(ctx)}
      ${machinesEditor(ctx)}
      ${wrap(ctx, ["ancho_cabezal_m"], "Ancho del cabezal de la cosechadora (m)", `<input id="f-cabezal" type="number" inputmode="decimal" min="1" step="0.1" data-field="ancho_cabezal_m" data-type="num" value="${escapeHTML(val(ctx, "ancho_cabezal_m"))}">`, "", "f-cabezal")}
      ${wrap(ctx, ["monitor_rinde", "plan_cosecha_alternativo"], "Cosecha", `
        <label class="check"><input type="checkbox" data-field="monitor_rinde" data-type="bool" ${monitor ? "checked" : ""}> La cosechadora tiene monitor de rinde con GPS</label>
        <label class="check" ${monitor ? "hidden" : ""}><input type="checkbox" data-field="plan_cosecha_alternativo" data-type="bool" ${val(ctx, "plan_cosecha_alternativo", false) ? "checked" : ""}> Cosecho cada franja aparte, con balanza o tolva</label>`,
        monitor ? "" : "Sin monitor, hace falta pesar cada franja por separado: si no, el diseño no pasa.")}
    </section>

    <details class="optional" ${state.openOptional ? "open" : ""} data-optional>
      <summary>Opcional <span class="muted">· labores, rindes históricos, análisis de suelo y avanzado</span></summary>
      <div class="optional-body">
        ${laborsSection(ctx)}
        ${historySection(ctx)}
        ${soilSection(ctx)}
        ${advancedSection(ctx)}
      </div>
    </details>`;
  bindForm(ctx, box);
}

function treatmentsEditor(ctx) {
  const names = val(ctx, "tratamientos", []);
  const control = val(ctx, "testigo", null);
  const info = ctx.state.colorInfo;
  const rows = (names.length ? names : ["", ""]).map((n, i) => {
    const c = n ? info?.colors.get(n) : null;
    return `<li class="trt-row">
      <span class="trt-sw">${c ? treatmentSwatch(c) : `<span class="sw sw-empty"></span>`}</span>
      <input type="text" aria-label="Tratamiento ${i + 1}" data-trt="${i}" value="${escapeHTML(n)}" placeholder="Ej.: Híbrido habitual">
      <label class="check radio"><input type="radio" name="testigo" value="${i}" ${n && n === control ? "checked" : ""}> Testigo</label>
      <button type="button" class="btn btn-ghost btn-sm" data-trt-remove="${i}" aria-label="Quitar tratamiento ${i + 1}">Quitar</button>
    </li>`;
  }).join("");
  return wrap(ctx, ["tratamientos", "testigo"], "Tratamientos",
    `<ol class="trt-list" data-trt-list>${rows}</ol>
     <button type="button" class="btn btn-ghost btn-sm" data-trt-add>Agregar tratamiento</button>`,
    "Mínimo 2. Marcá como testigo lo que hacés siempre.");
}

// Una sola máquina: alcanza con su ancho (ancho_aplicacion_m). Varias (ej.: fertilizadora y pulverizadora): lista.
function machinesEditor(ctx) {
  const list = val(ctx, "maquinas_tratamiento", null) ?? [];
  const single = wrap(ctx, ["ancho_aplicacion_m"], "Ancho de la máquina que aplica el tratamiento (m)",
    `<input id="f-aplicacion" type="number" inputmode="decimal" min="1" step="0.1" data-field="ancho_aplicacion_m" data-type="num-null" value="${escapeHTML(val(ctx, "ancho_aplicacion_m", ""))}">`,
    list.length ? "Como cargaste varias máquinas abajo, el motor usa esas." : "Si el tratamiento lo aplican varias máquinas, cargalas abajo.", "f-aplicacion");
  const rows = list.map((m, i) => `
    <li class="mach-row" data-mach="${i}">
      <input type="text" aria-label="Máquina ${i + 1}: nombre" data-m="nombre" value="${escapeHTML(m.nombre ?? "")}" placeholder="Sembradora">
      <label class="inline-num">Ancho <input type="number" inputmode="decimal" min="1" step="0.1" data-m="ancho_m" value="${escapeHTML(m.ancho_m ?? "")}"> m</label>
      <label class="check"><input type="checkbox" data-m="voleo" ${m.voleo ? "checked" : ""}> Al voleo</label>
      <label class="inline-num">Secciones de <input type="number" inputmode="decimal" min="1" step="0.1" data-m="seccion_m" value="${escapeHTML(m.seccion_m ?? "")}"> m</label>
      <button type="button" class="btn btn-ghost btn-sm" data-mach-remove="${i}" aria-label="Quitar máquina ${i + 1}">Quitar</button>
    </li>`).join("");
  return single + wrap(ctx, ["maquinas_tratamiento"], "Varias máquinas aplican el tratamiento",
    `<ol class="mach-list" data-mach-list>${rows}</ol>
     <button type="button" class="btn btn-ghost btn-sm" data-mach-add>${list.length ? "Agregar otra máquina" : "Cargar las máquinas"}</button>`,
    "El ancho de franja sale de estas máquinas y del cabezal. Las labores iguales para todo el ensayo no cuentan.");
}

function laborsSection(ctx) {
  const labores = ctx.state.trial.labores ?? [];
  const label = Object.fromEntries(LABOR_TYPES);
  return `<section class="opt-block" aria-labelledby="h-lab">
    <h3 class="opt-title" id="h-lab">Labores en la zona del ensayo</h3>
    ${labores.length ? `<ul class="labor-list">${labores.map((l) => `<li>
      <b>${escapeHTML(label[l.tipo] ?? l.tipo)}</b>${l.fecha ? ` · ${escapeHTML(l.fecha.split("-").reverse().join("/"))}` : ""}${l.maquina ? ` · ${escapeHTML(l.maquina)}` : ""}${l.ancho_m ? ` · ${fmt(l.ancho_m)} m` : ""}${l.producto ? ` · ${escapeHTML(l.producto)}${l.dosis != null ? ` ${fmt(l.dosis)} ${escapeHTML(l.unidad ?? "")}` : ""}` : ""}
      ${l.rumbo_grados != null ? ` · rumbo ${fmt(l.rumbo_grados)}°` : ""}${l.direccion_fija ? ` <span class="chip inferred">Dirección fija</span>` : ""}</li>`).join("")}</ul>`
      : `<p class="muted">Todavía no cargaste labores.</p>`}
    <form class="labor-form" data-labor-form>
      <div class="field-row">
        <label>Tipo<select name="tipo">${opts(LABOR_TYPES, "siembra")}</select></label>
        <label>Fecha<input type="date" name="fecha"></label>
      </div>
      <div class="field-row">
        <label>Máquina<input type="text" name="maquina" placeholder="Sembradora"></label>
        <label>Ancho (m)<input type="number" inputmode="decimal" name="ancho_m" min="1" step="0.1"></label>
      </div>
      <div class="field-row">
        <label>Producto<input type="text" name="producto" placeholder="Urea"></label>
        <label>Dosis<span class="dose"><input type="number" inputmode="decimal" name="dosis" min="0" step="0.1"><input type="text" name="unidad" placeholder="kg/ha" aria-label="Unidad"></span></label>
      </div>
      <div class="field-row">
        <label>Rumbo (grados desde el norte)<input type="number" inputmode="decimal" name="rumbo_grados" min="0" max="359.9" step="0.1"></label>
        <div class="checks">
          <label class="check"><input type="checkbox" name="direccion_fija"> Dirección fija (ej.: por vientos)</label>
          <label class="check"><input type="checkbox" name="uniforme" checked> Igual en todo el ensayo</label>
        </div>
      </div>
      <button type="submit" class="btn btn-secondary">Agregar labor</button>
      <p class="help">Una siembra con dirección fija es una restricción: el motor la respeta aunque no sea la orientación ideal.</p>
      <ul class="alerts" data-labor-error hidden></ul>
    </form>
  </section>`;
}

function historySection(ctx) {
  const h = ctx.state.trial.historicos;
  return `<section class="opt-block" aria-labelledby="h-hist">
    <h3 class="opt-title" id="h-hist">Mapas de rinde históricos</h3>
    ${h ? `<dl class="facts">
        <div><dt>Puntos dentro del lote</dt><span class="lead"></span><dd class="num">${fmt(h.puntos)}</dd></div>
        <div><dt>Rinde medio</dt><span class="lead"></span><dd class="num">${fmt(h.rinde_medio_kg_ha)} kg/ha</dd></div>
        ${h.cv_pct != null ? `<div><dt>Variación (CV)</dt><span class="lead"></span><dd class="num">${fmt(h.cv_pct, 1)}%</dd></div>` : ""}
        ${h.campanias?.length ? `<div><dt>Campañas</dt><span class="lead"></span><dd>${escapeHTML(h.campanias.join(", "))}</dd></div>` : ""}
      </dl>${(h.advertencias ?? []).length ? `<ul class="alerts compact">${h.advertencias.map((a) => `<li class="alert warn"><span>${escapeHTML(a.mensaje)}</span></li>`).join("")}</ul>` : ""}`
      : `<p class="muted">Un CSV con columnas lat, lon y rinde (y campania, si la tenés), de un mapa de rinde del monitor.</p>`}
    <label class="btn btn-secondary file-btn">${h ? "Reemplazar CSV" : "Subir CSV"}<input type="file" accept=".csv,text/csv" data-hist-file></label>
    <ul class="alerts" data-hist-error hidden></ul>
  </section>`;
}

function soilSection(ctx) {
  const s = ctx.state.trial.suelo;
  const avisos = s?.avisos ?? [];
  return `<section class="opt-block" aria-labelledby="h-soil">
    <h3 class="opt-title" id="h-soil">Análisis de suelo</h3>
    ${s ? `<dl class="facts">
        <div><dt>Muestras válidas</dt><span class="lead"></span><dd class="num">${fmt(s.muestras_validas)}</dd></div>
        ${Object.keys(s.variables ?? {}).length ? `<div><dt>Variables</dt><span class="lead"></span><dd>${escapeHTML(Object.keys(s.variables).join(", "))}</dd></div>` : ""}
      </dl>${avisos.length ? `<ul class="alerts compact">${avisos.map((a) => `<li class="alert warn"><span>${escapeHTML(a.mensaje)}</span></li>`).join("")}</ul>` : ""}
      <p class="help">Las muestras se ven en el mapa. El diseño las usa para ubicar los bloques.</p>`
      : `<p class="muted">Bajá la plantilla, completala con las muestras (latitud y longitud de cada una) y subila.</p>`}
    <div class="btnrow">
      <a class="btn btn-ghost" href="${ctx.api.soilTemplateUrl()}" download>Bajar la plantilla de Excel</a>
      <label class="btn btn-secondary file-btn">${s ? "Reemplazar análisis" : "Subir análisis (.xlsx)"}<input type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" data-soil-file></label>
    </div>
    <ul class="alerts" data-soil-error hidden></ul>
  </section>`;
}

function advancedSection(ctx) {
  return `<section class="opt-block" aria-labelledby="h-adv">
    <h3 class="opt-title" id="h-adv">Avanzado</h3>
    <div class="field-row">
      ${wrap(ctx, ["orientacion_grados"], "Dirección de las franjas (grados desde el este)", `<input id="f-orient" type="number" inputmode="decimal" min="0" max="179.9" step="0.1" data-field="orientacion_grados" data-type="num-null" value="${escapeHTML(val(ctx, "orientacion_grados", ""))}" placeholder="La elige el motor">`, "Vacío: el motor elige la mejor.", "f-orient")}
      ${wrap(ctx, ["semilla"], "Semilla del sorteo", `<input id="f-semilla" type="number" inputmode="numeric" min="0" step="1" data-field="semilla" data-type="int-null" value="${escapeHTML(val(ctx, "semilla", ""))}" placeholder="Al azar">`, "Repetirla repite el mismo sorteo.", "f-semilla")}
    </div>
  </section>`;
}

// ---------- guardado: cada cambio es un PATCH del campo (origen "user") ----------
function bindForm(ctx, box) {
  const { state } = ctx;
  box.querySelectorAll("[data-field]").forEach((el) => el.addEventListener("change", () => {
    const key = el.dataset.field;
    const t = el.dataset.type;
    let v = el.type === "checkbox" ? el.checked : el.value.trim();
    if (t === "int" || t === "num") v = v === "" ? null : Number(v);
    if (t === "int-null" || t === "num-null") v = v === "" ? null : Number(v);
    if (t === "int" && v != null) v = Math.round(v);
    save(ctx, { [key]: v }, key === "monitor_rinde");
  }));

  // tratamientos + testigo
  const list = box.querySelector("[data-trt-list]");
  const collect = () => {
    const rows = [...list.querySelectorAll(".trt-row")];
    const names = rows.map((r) => r.querySelector("[data-trt]").value.trim());
    const checked = rows.findIndex((r) => r.querySelector("input[type=radio]").checked);
    const clean = names.filter(Boolean);
    return { tratamientos: clean, testigo: checked >= 0 && names[checked] ? names[checked] : null };
  };
  list.addEventListener("change", () => save(ctx, collect(), true));
  box.querySelector("[data-trt-add]").onclick = () => {
    const i = list.children.length;
    list.insertAdjacentHTML("beforeend", `<li class="trt-row"><span class="trt-sw"><span class="sw sw-empty"></span></span>
      <input type="text" aria-label="Tratamiento ${i + 1}" data-trt="${i}" placeholder="Nuevo tratamiento">
      <label class="check radio"><input type="radio" name="testigo" value="${i}"> Testigo</label>
      <button type="button" class="btn btn-ghost btn-sm" data-trt-remove="${i}" aria-label="Quitar tratamiento ${i + 1}">Quitar</button></li>`);
    list.lastElementChild.querySelector("input").focus();
  };
  list.addEventListener("click", (e) => {
    const b = e.target.closest("[data-trt-remove]");
    if (!b) return;
    b.closest(".trt-row").remove();
    save(ctx, collect(), true);
  });

  // máquinas
  const mlist = box.querySelector("[data-mach-list]");
  const machines = () => [...mlist.querySelectorAll(".mach-row")].map((r) => {
    const g = (k) => r.querySelector(`[data-m=${k}]`);
    const m = { nombre: g("nombre").value.trim(), ancho_m: Number(g("ancho_m").value), voleo: g("voleo").checked };
    if (g("seccion_m").value) m.seccion_m = Number(g("seccion_m").value);
    return m;
  }).filter((m) => m.nombre && m.ancho_m >= 1);
  mlist.addEventListener("change", () => save(ctx, { maquinas_tratamiento: machines() }));
  box.querySelector("[data-mach-add]").onclick = () => {
    const i = mlist.children.length;
    mlist.insertAdjacentHTML("beforeend", `<li class="mach-row" data-mach="${i}">
      <input type="text" aria-label="Máquina ${i + 1}: nombre" data-m="nombre" placeholder="Pulverizadora">
      <label class="inline-num">Ancho <input type="number" inputmode="decimal" min="1" step="0.1" data-m="ancho_m"> m</label>
      <label class="check"><input type="checkbox" data-m="voleo"> Al voleo</label>
      <label class="inline-num">Secciones de <input type="number" inputmode="decimal" min="1" step="0.1" data-m="seccion_m"> m</label>
      <button type="button" class="btn btn-ghost btn-sm" data-mach-remove="${i}" aria-label="Quitar máquina ${i + 1}">Quitar</button></li>`);
    mlist.lastElementChild.querySelector("input").focus();
  };
  mlist.addEventListener("click", (e) => {
    const b = e.target.closest("[data-mach-remove]");
    if (!b) return;
    b.closest(".mach-row").remove();
    save(ctx, { maquinas_tratamiento: machines() });
  });

  // confirmar sugeridos (delegado: los chips se redibujan)
  box.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-confirm]");
    if (!b) return;
    b.disabled = true;
    try {
      let t = state.trial;
      for (const k of b.dataset.confirm.split(",").filter(Boolean)) t = await ctx.api.confirmField(t.id, k);
      ctx.setTrial(t);
      refreshChips(ctx);
      setStatus(ctx, "Confirmado");
    } catch (err) { showTopError(ctx, err); b.disabled = false; }
  });

  box.querySelector("[data-optional]").addEventListener("toggle", (e) => { state.openOptional = e.target.open; });
  box.querySelector("[data-labor-form]").addEventListener("submit", (e) => { e.preventDefault(); addLabor(ctx, e.target); });
  box.querySelector("[data-hist-file]").addEventListener("change", (e) => uploadHistory(ctx, e.target));
  box.querySelector("[data-soil-file]").addEventListener("change", (e) => uploadSoil(ctx, e.target));
}

async function save(ctx, campos, rerender = false) {
  setStatus(ctx, "Guardando…");
  try {
    ctx.setTrial(await ctx.api.patchFields(ctx.state.trial.id, campos));
    setStatus(ctx, "Guardado");
    if (rerender) { const y = ctx.panel.scrollTop; renderForm(ctx); ctx.panel.scrollTop = y; } else refreshChips(ctx);
    updateGenerate(ctx);
  } catch (err) {
    setStatus(ctx, "");
    showTopError(ctx, err);
  }
}

function refreshChips(ctx) {
  ctx.panel.querySelectorAll("[data-chip]").forEach((el) => {
    const keys = el.dataset.chip.split(",");
    el.innerHTML = chipHTML(ctx, keys);
    el.closest(".field")?.classList.toggle("is-inferred", keys.some((k) => sourceOf(ctx, k) === "inferred"));
  });
  updateGenerate(ctx);
}

function setStatus(ctx, text) {
  const el = ctx.panel.querySelector("[data-save-status]");
  if (el) el.textContent = text;
}

async function addLabor(ctx, form) {
  const fd = new FormData(form);
  const labor = { tipo: fd.get("tipo"), direccion_fija: fd.get("direccion_fija") === "on", uniforme: fd.get("uniforme") === "on" };
  for (const k of ["fecha", "maquina", "producto", "unidad"]) if (fd.get(k)) labor[k] = String(fd.get(k)).trim();
  for (const k of ["ancho_m", "dosis", "rumbo_grados"]) if (fd.get(k) !== "") labor[k] = Number(fd.get(k));
  const errBox = form.querySelector("[data-labor-error]");
  errBox.hidden = true;
  try {
    await ctx.api.addLabor(ctx.state.trial.id, labor);
    await ctx.refreshTrial();
    ctx.state.openOptional = true;
    const y = ctx.panel.scrollTop; renderForm(ctx); ctx.panel.scrollTop = y;
    setStatus(ctx, "Labor agregada");
  } catch (err) { errBox.innerHTML = errorAlert(err); errBox.hidden = false; }
}

async function uploadHistory(ctx, input) {
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  const errBox = ctx.panel.querySelector("[data-hist-error]");
  errBox.hidden = true;
  setStatus(ctx, "Leyendo el mapa de rinde…");
  try {
    await ctx.api.uploadHistoricos(ctx.state.trial.id, await file.text());
    await ctx.refreshTrial();
    const y = ctx.panel.scrollTop; renderForm(ctx); ctx.panel.scrollTop = y;
    setStatus(ctx, "Mapa de rinde cargado");
  } catch (err) { setStatus(ctx, ""); errBox.innerHTML = errorAlert(err); errBox.hidden = false; }
}

async function uploadSoil(ctx, input) {
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  const errBox = ctx.panel.querySelector("[data-soil-error]");
  errBox.hidden = true;
  setStatus(ctx, "Leyendo el análisis de suelo…");
  try {
    await ctx.api.uploadSoil(ctx.state.trial.id, await file.arrayBuffer());
    await ctx.refreshTrial();
    const y = ctx.panel.scrollTop; renderForm(ctx); ctx.panel.scrollTop = y;
    showSoilSamples(ctx);
    setStatus(ctx, "Análisis de suelo cargado");
  } catch (err) {
    setStatus(ctx, "");
    await ctx.refreshTrial().catch(() => {}); // un error borra el suelo anterior (SPEC)
    showSoilSamples(ctx);
    errBox.innerHTML = errorAlert(err); errBox.hidden = false;
  }
}

// ---------- generar ----------
function updateGenerate(ctx) {
  const { state, panel } = ctx;
  const btn = panel.querySelector("[data-generate]");
  const hint = panel.querySelector("[data-hint]");
  if (!btn) return;
  let reason = "";
  if (!state.field) reason = "Falta el lote.";
  else if (!state.lotId) reason = "Por ahora el motor solo tiene capas (relieve, NDVI, ambientes) del lote demo. Cargá el lote demo para generar el diseño.";
  else if (!state.trial) reason = "Elegí un ejemplo o empezá un ensayo vacío.";
  btn.disabled = Boolean(reason);
  const missing = state.trial ? [...required(ctx)].filter((k) => sourceOf(ctx, k) === "missing").length : 0;
  const inferred = state.trial ? Object.values(state.trial.campos).filter((f) => f.source === "inferred").length : 0;
  hint.textContent = reason
    || (missing ? `Faltan ${missing} ${missing === 1 ? "dato obligatorio" : "datos obligatorios"}: el motor te va a decir cuáles.` : "")
    || (inferred ? `${inferred} ${inferred === 1 ? "campo sugerido" : "campos sugeridos"} sin confirmar.` : "");
}

async function generate(ctx) {
  const design = await ctx.withLoading("Calculando el diseño (unos segundos)…", () => ctx.runDesign(), () => generate(ctx));
  if (design) ctx.go("diseno");
}

// ---------- asistente (cajón lateral) ----------
const drawerEl = () => document.getElementById("chat-drawer");
const screenEl = () => document.getElementById("main");

function toggleDrawer(ctx) {
  if (screenEl().classList.contains("has-drawer")) closeDrawer(); else openDrawer(ctx);
}

function closeDrawer() {
  screenEl().classList.remove("has-drawer");
  const d = drawerEl();
  if (d) { d.hidden = true; d.innerHTML = ""; }
  document.querySelector("[data-open-chat]")?.setAttribute("aria-expanded", "false");
  setTimeout(() => window.dispatchEvent(new Event("resize")), 0); // el mapa recalcula su tamaño
}

function openDrawer(ctx) {
  screenEl().classList.add("has-drawer");
  const d = drawerEl();
  d.hidden = false;
  document.querySelector("[data-open-chat]")?.setAttribute("aria-expanded", "true");
  renderDrawer(ctx);
  d.querySelector("textarea")?.focus();
  setTimeout(() => window.dispatchEvent(new Event("resize")), 0);
}

function renderDrawer(ctx, { pending = null, thinking = false } = {}) {
  const { state } = ctx;
  const d = drawerEl();
  if (!d || d.hidden) return;
  const msgs = (state.trial?.chat ?? []).map((m) => bubble(m.rol, m.texto, m.campos));
  if (pending) msgs.push(bubble("user", pending.texto, null, pending.failed ? "No se envió" : ""));
  d.innerHTML = `
    <div class="drawer-head"><h2>Asistente</h2><button type="button" class="btn btn-ghost btn-sm" data-close-chat>Cerrar</button></div>
    <p class="drawer-note">El asistente puede cometer errores. Verificá siempre la información.</p>
    ${state.chatUnavailable ? `<p class="drawer-off" role="status">El asistente no está disponible; seguí con el formulario.</p>` : ""}
    <div class="msgs" data-msgs aria-live="polite">
      ${bubble("assistant", "Contame qué querés probar, en qué cultivo y con qué máquinas. Yo voy completando el formulario y vos confirmás cada dato.")}
      ${msgs.join("")}
      ${thinking ? `<div class="msg assistant thinking" role="status" aria-label="El asistente está escribiendo"><i></i><i></i><i></i></div>` : ""}
    </div>
    <form class="drawer-form" data-chat-form>
      <label for="chat-input" class="sr-only">Mensaje para el asistente</label>
      <textarea id="chat-input" rows="2" maxlength="2000" placeholder="Ej.: quiero probar 3 híbridos con la sembradora de 8,4 m"></textarea>
      <button type="submit" class="btn btn-primary" ${thinking ? "disabled" : ""}>Enviar</button>
    </form>`;
  d.querySelector("[data-close-chat]").onclick = closeDrawer;
  const form = d.querySelector("[data-chat-form]");
  const ta = form.querySelector("textarea");
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", (e) => { e.preventDefault(); sendChat(ctx, ta.value.trim()); });
  const box = d.querySelector("[data-msgs]");
  box.scrollTop = box.scrollHeight;
}

const FIELD_NAMES = {
  nombre: "nombre", objetivo: "qué querés averiguar", cultivo: "cultivo", tratamientos: "tratamientos", testigo: "testigo",
  repeticiones: "repeticiones", maquinas_tratamiento: "máquinas", ancho_cabezal_m: "cabezal", ancho_aplicacion_m: "ancho de aplicación",
  monitor_rinde: "monitor de rinde", orientacion_grados: "dirección", semilla: "semilla",
};

function bubble(rol, texto, campos = null, note = "") {
  const fields = campos?.length ? `<small class="msg-fields">Completé: ${campos.map((c) => escapeHTML(FIELD_NAMES[c] ?? c)).join(", ")}. Revisalo en el formulario.</small>` : "";
  return `<div class="msg ${rol === "user" ? "user" : "assistant"}"><p>${escapeHTML(texto)}</p>${fields}${note ? `<small class="msg-note">${note}</small>` : ""}</div>`;
}

async function sendChat(ctx, texto) {
  if (!texto) return;
  const { state } = ctx;
  renderDrawer(ctx, { pending: { texto }, thinking: true });
  try {
    const r = await ctx.api.chat(state.trial.id, texto);
    state.chatUnavailable = null;
    await ctx.refreshTrial();
    const y = ctx.panel.scrollTop; renderForm(ctx); ctx.panel.scrollTop = y;
    updateGenerate(ctx);
    renderDrawer(ctx);
    // Campo escrito por el asistente: late y queda "Sugerido, revisar" (SPEC)
    for (const k of r.campos_actualizados ?? []) {
      ctx.panel.querySelectorAll(".field").forEach((f) => { if (f.dataset.wrap.split(",").includes(k)) { f.classList.remove("pulse"); void f.offsetWidth; f.classList.add("pulse"); } });
    }
  } catch (err) {
    // Sin red o sin asistente: banda gris y se sigue con el formulario (SPEC). El mensaje queda marcado.
    state.chatUnavailable = err;
    renderDrawer(ctx, { pending: { texto, failed: true } });
  }
}

const fmt = (n, d = 1) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: d }));
