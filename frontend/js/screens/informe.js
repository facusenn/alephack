// Paso 3 · Informe: cuánto rinde más, cuánto gana y qué tan seguro es (SPEC › Pantallas › Informe).
// Todo sale de POST /analyze (contrato en docs/SPEC.md); acá solo se eligen textos, colores y formato.
// Cambiar el semáforo, la regla de valores raros o los precios vuelve a llamar a la API ("Recalculando…").
/* global L */
import { showField, showStrips, colorStrips, escapeHTML } from "../map.js";
import { treatmentColors } from "../colors.js";
import { errorAlert } from "../ui.js";

// titular.estado del motor → sello. El texto del titular viene armado del motor (titular.texto).
const STATUS = {
  conviene: { label: "Conviene", stamp: "good" },
  no_paga: { label: "No paga", stamp: "amber" },
  poca_seguridad: { label: "Poca seguridad", stamp: "amber" },
  sin_evidencia: { label: "Sin evidencia", stamp: "bad" },
  sin_diferencia: { label: "Sin diferencia", stamp: "grey" },
  bloqueado: { label: "Bloqueado", stamp: "blocked" },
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

// Textos de backend/clean.py (RULES), en lenguaje de productor.
const RULES = {
  iqr: { label: "IQR 1,5 por franja", text: "No se deja arrastrar por ceros y picos extremos. No es la regla que cita la guía OFN." },
  sd2: { label: "±2 desvíos por franja", text: "La de la guía OFN, fácil de explicar. Los ceros extremos inflan el desvío y puede sacar de más o de menos." },
};

const CLEAN_LABELS = {
  no_numerico: "Datos no numéricos",
  cabecera: "Cabeceras",
  primeros_15m: "Primeros 15 m de cada pasada (el monitor tarda en marcar)",
  velocidad: "Cosechadora a menos de 3 km/h",
  zona_excluida: "Zonas excluidas",
  outlier_iqr: "Valores raros dentro de la franja",
  outlier_sd2: "Valores raros dentro de la franja",
};

let mapToggle = null;

// ---------- pedido a /analyze ----------
// Con ensayo guardado se analiza en el servidor (queda en el ensayo); si no, con el pedido sin estado.
function runAnalyze(api, state) {
  const req = analyzeRequest(state);
  return state.trial ? api.analyzeTrial(state.trial.id, req) : api.analyze(req);
}

function analyzeRequest(state) {
  const precios = { costo_extra_usd_ha: state.prices.costo_extra_usd_ha };
  if (state.prices.grano_usd_t) precios.grano_usd_t = state.prices.grano_usd_t;
  return { escenario: state.scenario, franjas: state.design.strips, precios,
    modoSemaforo: state.reportMode, reglaOutliers: state.outlierRule };
}

function initPrices(state) {
  if (state.prices) return;
  const control = state.colorInfo.control;
  state.prices = { grano_usd_t: null, costo_extra_usd_ha: Object.fromEntries(state.scenario.tratamientos.filter((t) => t !== control).map((t) => [t, 0])) };
}

export async function enter(ctx) {
  const { state, api } = ctx;
  state.colorInfo ??= treatmentColors(state.scenario.tratamientos, state.scenario.testigo);
  const params = new URLSearchParams(location.search); // ?semaforo=A y ?color=rinde: para revisar y grabar la demo
  if (params.get("semaforo") === "A" && !state.report) state.reportMode = "A";
  state.mapColoring ??= params.get("color") === "rinde" ? "yield" : "treatment";
  initPrices(state);
  if (!state.report) {
    const report = await ctx.withLoading("Simulando la cosecha y analizando…", () => runAnalyze(api, state), () => enter(ctx));
    if (!report) return; // el error ya se muestra con "Reintentar"
    acceptReport(state, report);
  }
  showMap(ctx);
  draw(ctx);
}

export function leave() {
  mapToggle?.remove();
  mapToggle = null;
}

function acceptReport(state, report) {
  state.report = report;
  state.prices.grano_usd_t = report.precio_grano_usd_t ?? state.prices.grano_usd_t;
}

async function recalc(ctx) {
  const { state, panel, api } = ctx;
  const snapshot = new Map([...panel.querySelectorAll("[data-k]")].map((el) => [el.dataset.k, el.textContent.trim()]));
  const status = panel.querySelector("[data-recalc]");
  const errBox = panel.querySelector("[data-recalc-error]");
  status.hidden = false;
  errBox.innerHTML = "";
  panel.querySelectorAll(".recalc-input").forEach((i) => (i.disabled = true));
  try {
    acceptReport(state, await runAnalyze(api, state));
  } catch (err) {
    status.hidden = true;
    panel.querySelectorAll(".recalc-input").forEach((i) => (i.disabled = false));
    errBox.innerHTML = `<ul class="alerts">${errorAlert(err)}</ul><button type="button" class="btn btn-secondary" style="margin-top:8px">Reintentar</button>`;
    errBox.querySelector("button").onclick = () => recalc(ctx);
    return;
  }
  const scroll = panel.scrollTop;
  applyColoring(ctx);
  draw(ctx, snapshot);
  panel.scrollTop = scroll;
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
  const feats = state.report.franjas?.features ?? [];
  const yieldByStrip = new Map(feats.filter((f) => f.properties.rinde_kg_ha != null).map((f) => [f.properties.franja, f.properties.rinde_kg_ha]));
  const flagged = new Set([
    ...(state.report.advertencias ?? []).map((w) => w.franja).filter((x) => x != null),
    ...feats.filter((f) => f.properties.problema).map((f) => f.properties.franja),
  ]);
  colorStrips(state, state.mapColoring, { yieldByStrip, flagged });
  mapToggle?.getContainer().querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.c === state.mapColoring)));
}

// ---------- panel ----------
function draw(ctx, previous) {
  const { state, panel } = ctx;
  const r = state.report;
  const mode = state.reportMode;
  const st = STATUS[r.titular?.estado] ?? STATUS.sin_evidencia;
  const head = r.contrastes?.find((c) => c.tratamiento === r.titular?.tratamiento) ?? r.contrastes?.[0];
  const warnings = r.advertencias ?? [];
  const lim = r.limpieza ?? { total: 0, limpios: 0, motivos: {} };
  const nBlocks = state.design.proposal?.bloques?.length ?? new Set(state.design.strips.features.map((f) => f.properties.bloque)).size;
  const control = state.colorInfo.control ?? state.scenario.testigo;

  panel.innerHTML = `
    <div class="verdict-row">
      <p class="meta">${escapeHTML(state.scenario.nombre ?? "")} · ${escapeHTML(cap(state.scenario.cultivo ?? ""))} · ${nBlocks} bloques
        ${warnings.length ? `· <button type="button" class="warncount" data-goto-warn>${warnings.length} ${warnings.length === 1 ? "advertencia" : "advertencias"}</button>` : ""}</p>
      <div class="stamp ${st.stamp}" data-k="stamp">${st.label}</div>
    </div>

    <div>
      <h1 class="headline num" data-k="headline">${escapeHTML(r.titular?.texto ?? "").replace(/US\$ /g, "US$ ")}</h1>
      ${head ? `<p class="ci-words num">${escapeHTML(head.tratamiento)} contra ${escapeHTML(control ?? "el testigo")} (testigo). Con 95% de seguridad, la diferencia real
        está entre <b>${kg(head.ic95_kg_ha[0])}</b> y <b>${kg(head.ic95_kg_ha[1])} kg/ha</b>.</p>` : ""}
    </div>

    ${head ? ciBar(head, BAR_COLOR[st.stamp], Math.max(300, Math.min(640, panel.clientWidth - 48))) : ""}

    ${head ? `<div class="kpis num">
      <div><strong data-k="margin">${usd(head.margen_usd_ha)}/ha</strong><span>de margen, descontado el costo extra (<span class="nowrap">${usd(state.prices.costo_extra_usd_ha[head.tratamiento] ?? 0, false)}/ha</span>)</span></div>
      <div><strong data-k="prob">${pct(mode === "A" ? head.p_supera_break_even : head.p_supera_testigo)}</strong>
        <span>${mode === "A" ? "de probabilidad de que pague el costo extra" : "de probabilidad de superar al testigo"}</span></div>
    </div>` : ""}

    ${r.franja_unica && head ? `<div class="ticket num">
      <h2 class="ticket-title">Por qué importan los bloques</h2>
      <div class="row struck"><span>Una franja contra otra (${r.franja_unica.n_comparaciones} formas de compararlas)</span><span class="lead"></span>
        <span class="v">de ${kg(r.franja_unica.min_kg_ha)} a ${kg(r.franja_unica.max_kg_ha)}</span></div>
      <div class="row net"><span>Con bloques y repeticiones</span><span class="lead"></span><span class="v">${kg(head.estimado_kg_ha)} ±${fmt((head.ic95_kg_ha[1] - head.ic95_kg_ha[0]) / 2)}</span></div>
      ${r.franja_unica.efecto_real_kg_ha != null ? `<div class="row truth"><span>Efecto real (simulado)</span><span class="lead"></span><span class="v">${kg(r.franja_unica.efecto_real_kg_ha)}</span></div>` : ""}
    </div>` : ""}

    <p class="state-msg" data-recalc role="status" hidden>Recalculando…</p>
    <div data-recalc-error></div>

    <section aria-labelledby="h-prices" class="prices">
      <h2 class="section-label" id="h-prices">Precios para el margen</h2>
      ${Object.values(state.prices.costo_extra_usd_ha).every((v) => !v) ? `<p class="muted" style="margin:0">Todavía no cargaste cuánto cuesta cada tratamiento de más: el margen no descuenta nada. Cargalo y recalculá.</p>` : ""}
      <div class="price-grid">
        <label>Precio del grano (US$/t)<input class="recalc-input" type="number" min="1" step="1" inputmode="decimal" data-price-grain value="${state.prices.grano_usd_t ?? ""}"></label>
        ${Object.entries(state.prices.costo_extra_usd_ha).map(([t, v]) => `
          <label>Costo extra de ${escapeHTML(t)} contra el testigo (US$/ha)<input class="recalc-input" type="number" min="0" step="1" inputmode="decimal" data-price-cost="${escapeHTML(t)}" value="${v}"></label>`).join("")}
      </div>
      <button type="button" class="btn btn-secondary recalc-input" data-recalc-prices>Recalcular con estos precios</button>
    </section>

    <fieldset class="mode-picker">
      <legend class="section-label">Cómo se decide el semáforo</legend>
      ${Object.entries(MODES).map(([k, m]) => `
        <label class="choice"><input class="recalc-input" type="radio" name="tl-mode" value="${k}" ${k === mode ? "checked" : ""}>
          <strong>${m.name}${m.recommended ? ' <span class="chip user">Recomendado</span>' : ""}</strong>
          <span>A favor: ${m.pro}<br>En contra: ${m.con}</span></label>`).join("")}
    </fieldset>

    ${r.contrastes?.length ? `<section aria-labelledby="h-all">
      <h2 class="section-label" id="h-all">Todos los tratamientos contra el testigo</h2>
      <div class="table-wrap"><table class="table">
        <thead><tr><th scope="col">Tratamiento</th><th scope="col" class="r">Diferencia</th><th scope="col" class="r">IC 95%</th>
          <th scope="col" class="r">${mode === "A" ? "Prob. de pagar" : "Prob. de superar"}</th><th scope="col" class="r">Margen</th><th scope="col">Semáforo</th></tr></thead>
        <tbody>${r.contrastes.map((x) => {
          const s = STATUS[x.estado] ?? STATUS.sin_evidencia;
          return `<tr><td>${escapeHTML(x.tratamiento)}</td><td class="r">${kg(x.estimado_kg_ha)}</td><td class="r">${kg(x.ic95_kg_ha[0])} a ${kg(x.ic95_kg_ha[1])}</td>
            <td class="r" data-k="p-${escapeHTML(x.tratamiento)}">${pct(mode === "A" ? x.p_supera_break_even : x.p_supera_testigo)}</td><td class="r" data-k="m-${escapeHTML(x.tratamiento)}">${usd(x.margen_usd_ha)}</td>
            <td data-k="s-${escapeHTML(x.tratamiento)}"><span class="tl-dot ${s.stamp}"></span>${s.label}</td></tr>`;
        }).join("")}</tbody>
      </table></div>
    </section>` : ""}

    ${warnings.length ? `<section aria-labelledby="h-warn">
      <h2 class="section-label" id="h-warn">Advertencias <span class="muted">(${warnings.length})</span></h2>
      <ul class="alerts compact">${warnings.map((w) => `<li class="alert warn"><span>${escapeHTML(w.mensaje)}${w.franja != null ? ` <span class="muted">(franja ${w.franja}, marcada en ámbar en el mapa)</span>` : ""}</span></li>`).join("")}</ul>
    </section>` : ""}

    <div>
      <details><summary>Limpieza: ${fmt(lim.total)} puntos, ${fmt(lim.total - lim.limpios)} eliminados <span class="muted">(regla ${escapeHTML(RULES[lim.regla]?.label ?? lim.regla ?? "")})</span></summary>
        <dl class="facts" style="margin-top:8px">${Object.entries(lim.motivos ?? {}).map(([k, v]) =>
          `<div><dt>${escapeHTML(CLEAN_LABELS[k] ?? k)}</dt><span class="lead"></span><dd>${fmt(v)}</dd></div>`).join("")}
          <div><dt><b>Quedan para el análisis</b></dt><span class="lead"></span><dd>${fmt(lim.limpios)}</dd></div></dl>
      </details>
      <details><summary>Detalle técnico para el asesor</summary>
        ${technicalHTML(state, r)}
      </details>
    </div>

    <div class="btnrow"><button type="button" class="btn btn-secondary" data-back>Volver a Diseño</button></div>`;

  panel.querySelector("[data-back]").onclick = () => ctx.go("diseno");
  panel.querySelector("[data-goto-warn]")?.addEventListener("click", () => panel.querySelector("#h-warn")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  panel.querySelectorAll("input[name=tl-mode]").forEach((i) => (i.onchange = () => { state.reportMode = i.value; recalc(ctx); }));
  panel.querySelectorAll("input[name=outlier-rule]").forEach((i) => (i.onchange = () => { state.outlierRule = i.value; recalc(ctx); }));
  panel.querySelector("[data-recalc-prices]").onclick = () => {
    const grain = Number(panel.querySelector("[data-price-grain]").value);
    if (grain > 0) state.prices.grano_usd_t = grain;
    panel.querySelectorAll("[data-price-cost]").forEach((i) => {
      const v = Number(i.value);
      state.prices.costo_extra_usd_ha[i.dataset.priceCost] = Number.isFinite(v) && v >= 0 ? v : 0;
    });
    recalc(ctx);
  };

  // Al recalcular se resaltan los valores que cambiaron (decisión 1B).
  if (previous) {
    panel.querySelectorAll("[data-k]").forEach((el) => {
      if (previous.has(el.dataset.k) && previous.get(el.dataset.k) !== el.textContent.trim()) el.classList.add("changed");
    });
  }
}

function technicalHTML(state, r) {
  const t = r.detalle_tecnico ?? {};
  const f = r.prueba_f ?? {};
  const strips = (r.franjas?.features ?? []).map((x) => x.properties).sort((a, b) => a.bloque - b.bloque || a.franja - b.franja);
  return `
    <fieldset class="mode-picker" style="margin-top:12px">
      <legend class="section-label">Regla para sacar valores raros</legend>
      ${Object.entries(RULES).map(([k, rule]) => `
        <label class="choice"><input class="recalc-input" type="radio" name="outlier-rule" value="${k}" ${k === state.outlierRule ? "checked" : ""}>
          <strong>${rule.label}${k === "iqr" ? ' <span class="chip user">Por defecto</span>' : ""}</strong><span>${rule.text}</span></label>`).join("")}
    </fieldset>
    <dl class="facts" style="margin-top:12px">
      <div><dt>Modelo</dt><span class="lead"></span><dd class="mono" style="font-weight:400">rinde ~ tratamiento + bloque (OLS, promedios por franja)</dd></div>
      <div><dt>Prueba F de tratamientos</dt><span class="lead"></span><dd>p ${pval(f.p_valor)} · ${f.significativa ? "significativa" : "no significativa"}</dd></div>
      <div><dt>Lectura (guía OFN)</dt><span class="lead"></span><dd style="font-family:var(--body);font-weight:400">${ofnText(f.p_valor)}</dd></div>
      <div><dt>Grados de libertad del error</dt><span class="lead"></span><dd>${t.gl_residuales ?? "—"}</dd></div>
      ${Object.entries(t.se_kg_ha ?? {}).map(([k, v]) => `<div><dt>Error estándar · ${escapeHTML(k)}</dt><span class="lead"></span><dd>${fmt(v)} kg/ha</dd></div>`).join("")}
      ${Object.entries(t.p_valor_bilateral ?? {}).map(([k, v]) => `<div><dt>p-valor · ${escapeHTML(k)}</dt><span class="lead"></span><dd>${pval(v)}</dd></div>`).join("")}
      <div><dt>Semilla del sorteo</dt><span class="lead"></span><dd class="mono" style="font-weight:400">${escapeHTML(state.design.proposal?.semilla_aleatorizacion ?? state.scenario.semilla ?? "—")}</dd></div>
    </dl>
    ${(t.anova ?? []).length ? `<div class="table-wrap" style="margin-top:12px"><table class="table">
      <thead><tr><th scope="col">Fuente</th><th scope="col" class="r">gl</th><th scope="col" class="r">Suma de cuadrados</th><th scope="col" class="r">F</th><th scope="col" class="r">p</th></tr></thead>
      <tbody>${t.anova.map((a) => `<tr><td>${escapeHTML(a.fuente)}</td><td class="r">${fmt(a.gl)}</td><td class="r">${fmt(a.suma_cuadrados)}</td><td class="r">${a.F == null ? "—" : fmt(a.F, 2)}</td><td class="r">${a.p == null ? "—" : pval(a.p)}</td></tr>`).join("")}</tbody>
    </table></div>` : ""}
    ${strips.length ? `<div class="table-wrap" style="margin-top:12px"><table class="table">
      <thead><tr><th scope="col">Franja</th><th scope="col">Bloque</th><th scope="col">Tratamiento</th><th scope="col" class="r">Rinde</th><th scope="col" class="r">Puntos</th></tr></thead>
      <tbody>${strips.map((s) => `<tr><td class="num">${s.franja}</td><td class="num">${s.bloque}</td><td>${escapeHTML(s.tratamiento)}${s.problema ? ` <span class="warncount">${escapeHTML(s.problema)}</span>` : ""}</td>
        <td class="r">${s.rinde_kg_ha == null ? "—" : fmt(s.rinde_kg_ha)}</td><td class="r">${fmt(s.puntos_limpios)}</td></tr>`).join("")}</tbody>
    </table></div>` : ""}`;
}

// Recta de la diferencia: 0 = testigo, marca de "paga el insumo" y barra del IC con el estimado.
function ciBar(c, color, W = 600) { // W = ancho real en px: el texto queda siempre en 14 px
  const [ciLo, ciHi] = c.ic95_kg_ha;
  const est = c.estimado_kg_ha, be = c.break_even_kg_ha ?? 0;
  const vals = [0, ciLo, ciHi, be];
  const span = Math.max(...vals) - Math.min(...vals) || 1;
  const lo = Math.min(...vals) - span * 0.12, hi = Math.max(...vals) + span * 0.12;
  const x = (v) => 44 + ((v - lo) / (hi - lo)) * (W - 88); // margen para que "0 = testigo" no se corte
  // Sin costo extra no hay "paga el insumo": coincidiría con el 0 del testigo.
  const showBe = be > 0;
  // Etiquetas: abajo en orden; si una choca con la anterior, sube arriba (si arriba está libre).
  const placedTop = showBe ? [{ x: x(be), w: 150 }] : [];
  let lastBottom = null;
  const label = (v, txt, bold, width) => {
    const px = x(v);
    let y = 74;
    if (lastBottom != null && px - lastBottom < width) {
      if (!placedTop.some((p) => Math.abs(p.x - px) < (p.w + width) / 2)) { y = 18; placedTop.push({ x: px, w: width }); }
    }
    if (y === 74) lastBottom = px;
    return `<text x="${px}" y="${y}" text-anchor="middle" font-family="Archivo" font-size="14" font-weight="${bold ? 800 : 600}" fill="#15241B">${txt}</text>`;
  };
  const beClose = Math.abs(x(be) - x(0)) < 70;
  const zeroLabel = label(0, "0 = testigo", false, 0);
  lastBottom = x(0) + 30; // "0 = testigo" ocupa ~80 px centrados en el 0
  return `<div class="ci" aria-hidden="true"><svg viewBox="0 0 ${W} 84" width="${W}" height="84">
    <line x1="20" y1="40" x2="${W - 20}" y2="40" stroke="#C9D1C8" stroke-width="2"/>
    <line x1="${x(0)}" y1="26" x2="${x(0)}" y2="54" stroke="#15241B" stroke-width="2"/>
    ${zeroLabel}
    ${showBe ? `<line x1="${x(be)}" y1="28" x2="${x(be)}" y2="52" stroke="#4C5A51" stroke-width="2" stroke-dasharray="3 3"/>
    <text x="${x(be)}" y="18" text-anchor="${beClose ? "start" : "middle"}" font-family="Archivo" font-size="14" fill="#4C5A51">paga el insumo: ${kg(be)}</text>` : ""}
    <line class="bar" x1="${x(ciLo)}" y1="40" x2="${x(ciHi)}" y2="40" stroke="${color}" stroke-width="14"/>
    <circle cx="${x(est)}" cy="40" r="8" fill="#FFFFFF" stroke="#15241B" stroke-width="3"/>
    ${label(ciLo, kg(ciLo), false, 56)}${label(est, kg(est), true, 56)}${label(ciHi, kg(ciHi), false, 56)}
  </svg></div>`;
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
function pct(p) { if (p == null) return "—"; if (p >= 0.995) return "más de 99%"; if (p < 0.005) return "menos de 1%"; return `${Math.round(p * 100)}%`; }
function pval(p) { if (p == null) return "—"; return p < 0.001 ? "< 0,001" : p.toLocaleString("es-AR", { maximumFractionDigits: 3 }); }
function ofnText(p) {
  if (p == null) return "—";
  if (p > 0.10) return "Sin evidencia de diferencias entre tratamientos. Puede ser por pocas repeticiones.";
  if (p >= 0.05) return "Alguna evidencia de diferencias entre tratamientos.";
  return "Evidencia fuerte de diferencias entre tratamientos.";
}
const fmt = (n, d = 0) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: d }));
const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
