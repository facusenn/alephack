// Demeter — arranque, estado y navegación entre los 3 pasos (Ensayo → Diseño → Informe).
/* global L */
import { api } from "./api.js";
import { createMap, escapeHTML } from "./map.js";
import { errorAlert } from "./ui.js";
import { treatmentColors } from "./colors.js";
import * as ensayo from "./screens/ensayo.js";
import * as diseno from "./screens/diseno.js";
import * as informe from "./screens/informe.js";

const SCREENS = { ensayo, diseno, informe };
const ORDER = ["ensayo", "diseno", "informe"];
const DEMO_LOT = "lote_demo";

const panel = document.getElementById("panel");
const state = {
  map: null,
  lotId: null,          // lote con capas en el motor (hoy solo "lote_demo"); null si se dibujó o subió
  field: null,          // GeoJSON FeatureCollection del lote
  fieldSource: null,    // "file" | "user" (DESIGN.md: chips de origen)
  examples: null,       // [{id, nombre, escenario}] de GET /ensayos-ejemplo
  trialKey: null,
  trialMode: "ejemplo",  // "ejemplo" (solo con el lote demo) | "propio" (formulario)
  form: null,           // formulario de "Mi propio ensayo" (trial-form.js)
  scenario: null,       // escenario (contrato de /design)
  design: null,         // { blocked, validation, proposal, strips }
  colorInfo: null,
  report: null,         // respuesta de /analyze
  prices: null,         // { grano_usd_t, costo_extra_usd_ha: {tratamiento: US$/ha} }
  reportMode: "B",
  outlierRule: "iqr",
  screen: null,
};

const ctx = {
  state, api, panel,
  go(screen) { location.hash = `#${screen}`; },
  rerender() { render(); },

  // Cargando: esqueleto + "Calculando…". Error: mensaje + "Reintentar" sin perder lo cargado.
  async withLoading(label, task, retry) {
    const previous = [...panel.childNodes];
    panel.replaceChildren(skeleton(label));
    try {
      return await task();
    } catch (err) {
      panel.replaceChildren(errorBox(err, () => (retry ?? (() => ctx.withLoading(label, task)))(), previous));
      return undefined;
    }
  },

  async loadDemoLot() {
    const lots = await api.lots();
    const lot = lots.find((l) => l.lote_id === DEMO_LOT) ?? lots[0];
    if (!lot) throw new Error("El motor no tiene ningún lote cargado.");
    Object.assign(state, {
      lotId: lot.lote_id, field: asFeatureCollection(lot.contorno), fieldSource: "file",
      design: null, report: null,
    });
    return lot;
  },

  async loadExamples() {
    state.examples ??= await api.examples();
    return state.examples;
  },

  pickExample(id) {
    const ex = state.examples?.find((e) => e.id === id);
    if (!ex) throw new Error(`No existe el ensayo de ejemplo "${id}".`);
    Object.assign(state, { trialKey: id, scenario: structuredClone(ex.escenario), design: null, report: null, prices: null });
    state.colorInfo = treatmentColors(state.scenario.tratamientos, state.scenario.testigo);
  },

  // POST /design. Con `seed` se pide otro sorteo (Volver a aleatorizar).
  async runDesign(seed) {
    if (seed != null) state.scenario.semilla = seed;
    const r = await api.design(state.lotId, state.scenario, state.lotId ? null : state.field);
    state.design = { blocked: r.bloqueado, validation: r.validacion ?? {}, proposal: r.propuesta ?? {}, strips: r.franjas };
    state.report = null;
    return state.design;
  },
};

// El SPEC dice que /lotes devuelve `contorno` como Feature; hoy llega como FeatureCollection. Se aceptan ambos.
function asFeatureCollection(gj) {
  if (gj?.type === "FeatureCollection") return gj;
  if (gj?.type === "Feature") return { type: "FeatureCollection", features: [gj] };
  return { type: "FeatureCollection", features: [{ type: "Feature", geometry: gj, properties: {} }] };
}

function skeleton(label) {
  const div = document.createElement("div");
  div.className = "skeleton";
  div.setAttribute("role", "status");
  div.innerHTML = `<i></i><i></i><i></i><i></i><p class="state-msg">${escapeHTML(label)}</p>`;
  return div;
}


function errorBox(err, onRetry, previous) {
  const div = document.createElement("div");
  const canRetry = err?.retry !== false;
  div.innerHTML = `<ul class="alerts">${errorAlert(err)}</ul>
    <div class="btnrow" style="margin-top:16px">
      ${canRetry ? `<button type="button" class="btn btn-primary" data-retry>Reintentar</button>` : ""}
      <button type="button" class="btn ${canRetry ? "btn-ghost" : "btn-secondary"}" data-back>Volver</button></div>`;
  div.querySelector("[data-retry]")?.addEventListener("click", onRetry);
  div.querySelector("[data-back]").onclick = () => panel.replaceChildren(...previous);
  return div;
}

function allowed(screen) {
  if (screen === "diseno") return Boolean(state.design);
  if (screen === "informe") return Boolean(state.design && !state.design.blocked);
  return true;
}

function updateStepper(current) {
  const idx = ORDER.indexOf(current);
  document.querySelectorAll(".stepper a").forEach((a) => {
    const step = a.dataset.step;
    const i = ORDER.indexOf(step);
    a.classList.toggle("done", i < idx);
    if (step === current) a.setAttribute("aria-current", "step"); else a.removeAttribute("aria-current");
    if (allowed(step)) a.removeAttribute("aria-disabled"); else a.setAttribute("aria-disabled", "true");
  });
}

function render() {
  let screen = location.hash.replace("#", "") || "ensayo";
  if (!SCREENS[screen]) screen = "ensayo";
  if (!allowed(screen)) { history.replaceState(null, "", "#ensayo"); screen = "ensayo"; }
  if (state.screen && state.screen !== screen) SCREENS[state.screen].leave?.(ctx);
  state.screen = screen;
  updateStepper(screen);
  panel.scrollTop = 0;
  SCREENS[screen].enter(ctx);
}

// ?ejemplo=<id>#diseno: lote demo + ensayo de ejemplo + diseño del motor (para revisar pantallas y grabar la demo).
async function preload(id) {
  const ok = await ctx.withLoading("Cargando el ejemplo y calculando el diseño…", async () => {
    await Promise.all([ctx.loadDemoLot(), ctx.loadExamples()]);
    ctx.pickExample(id);
    await ctx.runDesign();
    return true;
  }, () => preload(id).then((done) => done && render()));
  return Boolean(ok);
}

async function boot() {
  if (typeof L === "undefined") {
    panel.textContent = "No se pudo cargar el mapa (falta frontend/vendor/leaflet).";
    return;
  }
  state.map = createMap(document.getElementById("map"));
  const preset = new URLSearchParams(location.search).get("ejemplo");
  if (preset && !(await preload(preset))) return;
  window.addEventListener("hashchange", render);
  render();
}

boot();
