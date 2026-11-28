// Paso 3 · Informe: cuánto rinde más, cuánto gana y qué tan seguro es (SPEC › Pantallas › Informe).
// Todos los números salen del JSON del informe; acá solo se eligen textos y colores.
/* global L */
import { showField, showStrips, colorStrips, escapeHTML } from "../map.js";
import { treatmentColors } from "../colors.js";

const STATUS = {
  conviene: { label: "Conviene", stamp: "good", headline: (c) => `Conviene: ${kg(c.estimate)} kg/ha y ${usd(c.margin_usd_ha)}/ha` },
  no_paga: { label: "No paga", stamp: "amber", headline: () => "Rinde más, pero no paga el insumo" },
  poca_seguridad: { label: "Poca seguridad", stamp: "amber", headline: () => "Puede ser, con poca seguridad" },
  sin_evidencia: { label: "Sin evidencia", stamp: "bad", headline: () => "No hay evidencia de que rinda más" },
  f_no_significativa: { label: "Sin diferencia", stamp: "grey", headline: () => "No hay diferencia demostrable (puede ser por pocas repeticiones)" },
  bloqueado: { label: "Bloqueado", stamp: "blocked", headline: (c, r) => `No se puede analizar: ${r.blocked.treatment} quedó con ${r.blocked.blocks} bloques` },
};
const BAR_COLOR = { good: "#1E7A3C", amber: "#C98A06", bad: "#B42318", grey: "#5E6B63", blocked: "#2B2B2B" };

const MODES = {
  B: { name: "Seguridad y margen", recommended: true,
    pro: "Fácil de explicar: qué tan seguro es que rinda más que el testigo, y si el margen da positivo.",
    con: "No exige que pague con seguridad: con margen chico puede dar verde igual." },
  A: { name: "Seguridad de que pague el insumo", recommended: false,
    pro: "Más exigente: mira la probabilidad de cubrir el costo extra y pide antes una diferencia general (prueba F).",
    con: "Con pocas repeticiones casi nunca da verde, aunque el producto funcione." },
};

const CLEAN_LABELS = {
  no_numerico: "Datos no numéricos",
  cabecera: "Cabeceras",
  primeros_15m: "Primeros 15 m de cada pasada (el monitor tarda en marcar)",
  velocidad: "Cosechadora a menos de 3 km/h",
  outlier_iqr: "Valores raros dentro de la franja",
  outlier_sd2: "Valores raros dentro de la franja",
};

let mapToggle = null;

export async function enter(ctx) {
  const { state, api } = ctx;
  if (state.report?.trial !== state.trialKey) {
    const report = await ctx.withLoading("Simulando la cosecha y analizando…", () => api.analyze(state.trialKey), () => enter(ctx));
    if (report === undefined) return; // error: ya se muestra con "Reintentar"
    state.report = report;
  }
  if (!state.report) return drawNoSample(ctx);
  state.colorInfo ??= treatmentColors(state.scenario.tratamientos, state.scenario.testigo);
  const params = new URLSearchParams(location.search); // ?semaforo=A y ?color=rinde: para revisar y grabar la demo
  state.reportMode ??= ["A", "B"].includes(params.get("semaforo")) ? params.get("semaforo") : state.report.traffic_light?.default_mode ?? "B";
  state.mapColoring ??= params.get("color") === "rinde" ? "yield" : "treatment";
  showMap(ctx);
  draw(ctx);
}

export function leave(ctx) {
  mapToggle?.remove();
  mapToggle = null;
}

// ---------- mapa ----------
function showMap(ctx) {
  const { state } = ctx;
  if (state.field) showField(state.map, state.field, state);
  showStrips(state.map, state.design.strips, state.colorInfo, state);
  if (!mapToggle) {
    const Toggle = L.Control.extend({
      options: { position: "topleft" },
      onAdd() {
        const div = L.DomUtil.create("div", "map-toggle");
        div.setAttribute("role", "group");
        div.setAttribute("aria-label", "Color de las franjas");
        div.innerHTML = `<button type="button" data-c="treatment">Por tratamiento</button><button type="button" data-c="yield">Por rinde</button>`;
        div.querySelectorAll("button").forEach((b) => (b.onclick = () => { state.mapColoring = b.dataset.c; applyColoring(ctx); }));
        L.DomEvent.disableClickPropagation(div);
        return div;
      },
    });
    mapToggle = new Toggle().addTo(state.map);
  }
  applyColoring(ctx);
}

function applyColoring(ctx) {
  const { state } = ctx;
  const r = state.report;
  const yieldByStrip = new Map(r.strip_means.map((s) => [s.strip, s.yield_kg_ha]));
  const flagged = new Set((r.warnings ?? []).flatMap((w) => w.strips ?? []));
  colorStrips(state, state.mapColoring, { yieldByStrip, flagged });
  mapToggle?.getContainer().querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.c === state.mapColoring)));
}

// ---------- panel ----------
function draw(ctx, previous) {
  const { state, panel } = ctx;
  const r = state.report;
  const mode = state.reportMode;
  const head = r.headline_treatment;
  const c = r.contrasts[head];
  const statusKey = r.blocked ? "bloqueado" : c.status[mode];
  const st = STATUS[statusKey];
  const warnings = (r.warnings ?? []).filter((w) => w.level !== "info");
  const half = (c.ci_high - c.ci_low) / 2;
  const removed = r.cleaning.counts.total - r.cleaning.counts.limpios;
  const nBlocks = new Set(r.strip_means.map((s) => s.block)).size;

  panel.innerHTML = `
    <div class="verdict-row">
      <p class="meta">${escapeHTML(r.title)} · ${escapeHTML(cap(r.crop ?? ""))} · ${nBlocks} bloques
        ${warnings.length ? `· <span class="warncount">${warnings.length} ${warnings.length === 1 ? "advertencia" : "advertencias"}</span>` : ""}</p>
      <div class="stamp ${st.stamp}" data-k="stamp">${st.label}</div>
    </div>

    <div>
      <h1 class="headline num" data-k="headline">${escapeHTML(st.headline(c, r))}</h1>
      <p class="ci-words num">${escapeHTML(head)} contra ${escapeHTML(r.control)} (testigo). Con 95% de seguridad, la diferencia real
        está entre <b>${kg(c.ci_low)}</b> y <b>${kg(c.ci_high)} kg/ha</b>.</p>
    </div>

    ${ciBar(c, BAR_COLOR[st.stamp], Math.max(300, Math.min(640, panel.clientWidth - 48)))}

    <div class="kpis num">
      <div><strong data-k="margin">${usd(c.margin_usd_ha)}/ha</strong><span>de margen, descontado el costo extra (<span class="nowrap">${usd(c.extra_cost_usd_ha, false)}/ha</span>)</span></div>
      <div><strong data-k="prob">${pct(mode === "A" ? c.p_beats_break_even : c.p_beats_control)}</strong>
        <span>${mode === "A" ? "de probabilidad de que pague el costo extra" : "de probabilidad de superar al testigo"}</span></div>
    </div>

    <div class="ticket num">
      <h2 class="ticket-title">Por qué importan los bloques</h2>
      <div class="row struck"><span>Una franja contra otra (${r.single_strip.comparisons} formas de compararlas)</span><span class="lead"></span>
        <span class="v">de ${kg(r.single_strip.min)} a ${kg(r.single_strip.max)}</span></div>
      <div class="row net"><span>Con bloques y repeticiones</span><span class="lead"></span><span class="v">${kg(c.estimate)} ±${fmt(half)}</span></div>
      ${r.true_effects?.[head] != null ? `<div class="row truth"><span>Efecto real (simulado)</span><span class="lead"></span><span class="v">${kg(r.true_effects[head])}</span></div>` : ""}
    </div>

    ${warnings.length ? `<ul class="alerts">${warnings.map((w) => `<li class="alert warn"><b>Advierte</b><span>${escapeHTML(w.message)}</span></li>`).join("")}</ul>` : ""}

    <fieldset class="mode-picker">
      <legend class="section-label">Cómo se decide el semáforo</legend>
      ${Object.entries(MODES).map(([k, m]) => `
        <label class="choice"><input type="radio" name="tl-mode" value="${k}" ${k === mode ? "checked" : ""}>
          <strong>${m.name}${m.recommended ? ' <span class="chip user">Recomendado</span>' : ""}</strong>
          <span>A favor: ${m.pro}<br>En contra: ${m.con}</span></label>`).join("")}
      <p class="state-msg" data-recalc role="status" hidden>Recalculando…</p>
    </fieldset>

    <section aria-labelledby="h-all">
      <h2 class="section-label" id="h-all">Todos los tratamientos contra el testigo</h2>
      <div class="table-wrap"><table class="table">
        <thead><tr><th scope="col">Tratamiento</th><th scope="col" class="r">Diferencia</th><th scope="col" class="r">IC 95%</th>
          <th scope="col" class="r">${mode === "A" ? "Prob. de pagar" : "Prob. de superar"}</th><th scope="col" class="r">Margen</th><th scope="col">Semáforo</th></tr></thead>
        <tbody>${Object.entries(r.contrasts).map(([t, x]) => {
          const s = STATUS[r.blocked ? "bloqueado" : x.status[mode]];
          return `<tr><td>${escapeHTML(t)}</td><td class="r">${kg(x.estimate)}</td><td class="r">${kg(x.ci_low)} a ${kg(x.ci_high)}</td>
            <td class="r" data-k="p-${escapeHTML(t)}">${pct(mode === "A" ? x.p_beats_break_even : x.p_beats_control)}</td><td class="r">${usd(x.margin_usd_ha)}</td>
            <td data-k="s-${escapeHTML(t)}"><span class="tl-dot ${s.stamp}"></span>${s.label}</td></tr>`;
        }).join("")}</tbody>
      </table></div>
      <p class="muted" style="margin:8px 0 0">Precio del grano: ${usd(r.grain_price_usd_t, false)}/t. Diferencias en kg/ha.</p>
    </section>

    <div>
      <details><summary>Limpieza: ${fmt(r.cleaning.counts.total)} puntos, ${fmt(removed)} eliminados <span class="muted">(regla ${escapeHTML(r.cleaning.rule_label)})</span></summary>
        <dl class="facts" style="margin-top:8px">${Object.entries(r.cleaning.counts).filter(([k]) => CLEAN_LABELS[k]).map(([k, v]) =>
          `<div><dt>${CLEAN_LABELS[k]}</dt><span class="lead"></span><dd>${fmt(v)}</dd></div>`).join("")}
          <div><dt><b>Quedan para el análisis</b></dt><span class="lead"></span><dd>${fmt(r.cleaning.counts.limpios)}</dd></div></dl>
      </details>
      <details><summary>Detalle técnico para el asesor</summary>
        <dl class="facts" style="margin-top:8px">
          <div><dt>Modelo</dt><span class="lead"></span><dd class="mono" style="font-weight:400">${escapeHTML(r.model)}</dd></div>
          <div><dt>Prueba F de tratamientos</dt><span class="lead"></span><dd>F = ${fmt(r.f_test.F, 2)} · gl ${r.f_test.df_num} y ${r.f_test.df_den} · p ${pval(r.f_test.p_value)}</dd></div>
          <div><dt>Lectura</dt><span class="lead"></span><dd style="font-family:var(--body);font-weight:400">${ofnText(r.f_test.p_value)}</dd></div>
          <div><dt>Error estándar de la diferencia</dt><span class="lead"></span><dd>${fmt(c.se)} kg/ha</dd></div>
          <div><dt>Semilla del sorteo</dt><span class="lead"></span><dd class="mono" style="font-weight:400">${escapeHTML(r.seed ?? "—")}</dd></div>
        </dl>
        <div class="table-wrap" style="margin-top:12px"><table class="table">
          <thead><tr><th scope="col">Franja</th><th scope="col">Bloque</th><th scope="col">Tratamiento</th><th scope="col" class="r">Rinde</th><th scope="col" class="r">Puntos</th></tr></thead>
          <tbody>${r.strip_means.slice().sort((a, b) => a.block - b.block || a.strip - b.strip).map((s) =>
            `<tr><td class="num">${s.strip}</td><td class="num">${s.block}</td><td>${escapeHTML(s.treatment)}</td><td class="r">${fmt(s.yield_kg_ha)}</td><td class="r">${fmt(s.n_points)}</td></tr>`).join("")}</tbody>
        </table></div>
      </details>
    </div>

    <div class="btnrow"><button type="button" class="btn btn-secondary" data-back>Volver a Diseño</button></div>`;

  panel.querySelector("[data-back]").onclick = () => ctx.go("diseno");
  panel.querySelectorAll("input[name=tl-mode]").forEach((i) => (i.onchange = () => switchMode(ctx, i.value)));

  // Al cambiar el semáforo se resaltan los valores que cambiaron (decisión 1B).
  if (previous) {
    panel.querySelectorAll("[data-k]").forEach((el) => {
      if (previous.get(el.dataset.k) !== el.textContent.trim()) el.classList.add("changed");
    });
  }
}

function switchMode(ctx, mode) {
  const { state, panel } = ctx;
  const snapshot = new Map([...panel.querySelectorAll("[data-k]")].map((el) => [el.dataset.k, el.textContent.trim()]));
  panel.querySelector("[data-recalc]").hidden = false;
  panel.querySelectorAll("input[name=tl-mode]").forEach((i) => (i.disabled = true));
  setTimeout(() => {
    const scroll = panel.scrollTop;
    state.reportMode = mode;
    draw(ctx, snapshot);
    panel.scrollTop = scroll;
  }, 450);
}

// Recta de la diferencia: 0 = testigo, marca de "paga el insumo" y barra del IC con el estimado.
function ciBar(c, color, W = 600) { // W = ancho real en px: el texto queda siempre en 14 px
  const vals = [0, c.ci_low, c.ci_high, c.break_even_kg_ha];
  const span = Math.max(...vals) - Math.min(...vals) || 1;
  const lo = Math.min(...vals) - span * 0.12, hi = Math.max(...vals) + span * 0.12;
  const x = (v) => 44 + ((v - lo) / (hi - lo)) * (W - 88); // margen para que "0 = testigo" no se corte
  const label = (v, txt, y, bold, anchor = "middle") =>
    `<text x="${x(v)}" y="${y}" text-anchor="${anchor}" font-family="Archivo" font-size="14" font-weight="${bold ? 800 : 600}" fill="#15241B">${txt}</text>`;
  const beClose = Math.abs(x(c.break_even_kg_ha) - x(0)) < 70;
  return `<div class="ci" aria-hidden="true"><svg viewBox="0 0 ${W} 84" width="${W}" height="84">
    <line x1="20" y1="40" x2="${W - 20}" y2="40" stroke="#C9D1C8" stroke-width="2"/>
    <line x1="${x(0)}" y1="26" x2="${x(0)}" y2="54" stroke="#15241B" stroke-width="2"/>
    ${label(0, "0 = testigo", 74, false)}
    <line x1="${x(c.break_even_kg_ha)}" y1="28" x2="${x(c.break_even_kg_ha)}" y2="52" stroke="#4C5A51" stroke-width="2" stroke-dasharray="3 3"/>
    <text x="${x(c.break_even_kg_ha)}" y="18" text-anchor="${beClose ? "start" : "middle"}" font-family="Archivo" font-size="14" fill="#4C5A51">paga el insumo: ${kg(c.break_even_kg_ha)}</text>
    <line class="bar" x1="${x(c.ci_low)}" y1="40" x2="${x(c.ci_high)}" y2="40" stroke="${color}" stroke-width="14"/>
    <circle cx="${x(c.estimate)}" cy="40" r="8" fill="#FFFFFF" stroke="#15241B" stroke-width="3"/>
    ${label(c.ci_low, kg(c.ci_low), 74, false)}${label(c.estimate, kg(c.estimate), 74, true)}${label(c.ci_high, kg(c.ci_high), 74, false)}
  </svg></div>`;
}

// Si el ensayo elegido no tiene informe de ejemplo, se ofrece el que sí tiene.
function drawNoSample(ctx) {
  const { state, api, panel } = ctx;
  const key = api.sampleReports[0];
  panel.innerHTML = `
    <div><h1 class="screen-title">Informe</h1>
      <p class="lede">Acá va a estar cuánto rinde más, cuánto gana y qué tan seguro es.</p></div>
    <ul class="alerts"><li class="alert info"><b>Info</b><span>Simular la cosecha de este ensayo necesita el motor (API).
      En modo ejemplo hay un informe armado para el ensayo de híbridos de maíz.</span></li></ul>
    <div class="btnrow"><button type="button" class="btn btn-primary" data-load>Ver el informe de ejemplo</button>
      <button type="button" class="btn btn-secondary" data-back>Volver a Diseño</button></div>`;
  panel.querySelector("[data-back]").onclick = () => ctx.go("diseno");
  panel.querySelector("[data-load]").onclick = async () => {
    const ok = await ctx.withLoading("Cargando el ejemplo…", async () => {
      const [scenario, design] = await Promise.all([api.loadScenario(key), api.design(key)]);
      Object.assign(state, { trialKey: key, scenario, design, report: null, colorInfo: treatmentColors(scenario.tratamientos, scenario.testigo) });
      return true;
    });
    if (ok) enter(ctx);
  };
}

// ---------- formato ----------
const MINUS = "−";
function kg(v) { const n = Math.round(v); return (n > 0 ? "+" : n < 0 ? MINUS : "") + Math.abs(n).toLocaleString("es-AR"); }
function usd(v, signed = true) {
  const n = Math.round(v);
  const s = Math.abs(n).toLocaleString("es-AR");
  const NBSP = " "; // sin corte de línea dentro del monto
  return signed ? `${n < 0 ? MINUS : "+"}US$${NBSP}${s}` : `US$${NBSP}${s}`;
}
function pct(p) { if (p >= 0.995) return "más de 99%"; if (p < 0.005) return "menos de 1%"; return `${Math.round(p * 100)}%`; }
function pval(p) { return p < 0.001 ? "< 0,001" : p.toLocaleString("es-AR", { maximumFractionDigits: 3 }); }
function ofnText(p) {
  if (p > 0.10) return "Sin evidencia de diferencias entre tratamientos. Puede ser por pocas repeticiones.";
  if (p >= 0.05) return "Alguna evidencia de diferencias entre tratamientos.";
  return "Evidencia fuerte de diferencias entre tratamientos.";
}
const fmt = (n, d = 0) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: d }));
const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
