// Paso 2 · Diseño: franjas en el mapa y propuesta del motor (SPEC › Pantallas › Diseño, decisión 1D).
// Validación de POST /design: errores (bloquean), advertencias (con el experto más cercano, 7B) e info.
import { showField, showStrips, clearStrips, fitStrips, zoomToBlock, escapeHTML, treatmentSwatch } from "../map.js";
import { treatmentColors } from "../colors.js";

const LEVEL = {
  errores: { cls: "err", label: "Bloquea" },
  advertencias: { cls: "warn", label: "Advierte" },
  info: { cls: "info", label: "Info" },
};

export function enter(ctx) {
  const { state } = ctx;
  state.colorInfo ??= treatmentColors(state.scenario.tratamientos, state.scenario.testigo);
  if (state.field) showField(state.map, state.field, state);
  const hasStrips = state.design.strips?.features?.length;
  if (hasStrips) showStrips(state.map, state.design.strips, state.colorInfo, state); else clearStrips(state);
  draw(ctx, state.design.proposal ?? {});
}

async function rerandomize(ctx) {
  const seed = Math.floor(10_000_000 + Math.random() * 89_999_999);
  const design = await ctx.withLoading("Sorteando de nuevo (unos segundos)…", () => ctx.runDesign(seed), () => rerandomize(ctx));
  if (design) enter(ctx);
}

function draw(ctx, p) {
  const { state, panel } = ctx;
  const info = state.colorInfo;
  const v = state.design.validation ?? {};
  const errors = v.errores ?? [];
  const blocked = state.design.blocked || errors.length > 0;
  const strips = state.design.strips?.features?.length ? state.design.strips : null;
  const tag = (t) => {
    const i = info.order.indexOf(t);
    const c = info.colors.get(t);
    return `<span class="trt" title="${escapeHTML(t)}">${c ? treatmentSwatch(c) : ""}T${i + 1}</span>`;
  };
  // Una franja del esquema de bloques: columna con el color del tratamiento y su etiqueta.
  const cell = (t) => {
    const c = info.colors.get(t);
    const bg = c?.isControl ? "" : `background:${c?.fill ?? "#999"};`;
    return `<span class="strip-cell ${c?.isControl ? "hatch-ctrl" : ""}" style="${bg}color:${c?.ink ?? "#15241B"}" title="${escapeHTML(t)}">T${info.order.indexOf(t) + 1}</span>`;
  };
  const infoItems = v.info ?? [];
  const nBlocks = p.bloques?.length ?? 0;
  const nTrt = info.order.length;

  panel.innerHTML = `
    <div>
      <h1 class="screen-title">${escapeHTML(p.ensayo ?? state.scenario.nombre ?? "Diseño del ensayo")}</h1>
      <p class="lede">${blocked ? "El motor no pudo armar un diseño válido con estos datos." : `${nBlocks} bloques de ${nTrt} franjas vecinas. Cada bloque tiene todos los tratamientos, en un orden sorteado:
        así la loma y el bajo afectan a todos por igual.`}</p>
    </div>

    ${alertList(errors, "errores", "Errores del diseño")}

    ${strips ? `<section aria-labelledby="h-blq">
      <h2 class="section-label" id="h-blq">Bloques</h2>
      <p class="muted" style="margin:0 0 8px">${escapeHTML(readingHint(strips))}</p>
      <ol class="blocks">${(p.bloques ?? []).map((b) => {
        const seq = onScreenOrder(strips, b.bloque) ?? b.tratamientos_en_orden;
        return `<li class="block-row">
        <span class="block-name">Bloque ${b.bloque}</span>
        <span class="block-strips" role="img" aria-label="Orden: ${escapeHTML(seq.join(", "))}">${seq.map((t) => cell(t)).join("")}</span>
        <span class="block-meta num">${fmt(b.largo_neto_m)} m útiles · ambiente ${escapeHTML(b.zona_dominante ?? "—")}</span>
        <button type="button" class="btn btn-ghost" data-block="${b.bloque}">Ver en el mapa</button>
      </li>`;
      }).join("")}</ol>
    </section>` : ""}

    ${(v.advertencias ?? []).length ? `<section aria-labelledby="h-warn">
      <h2 class="section-label" id="h-warn">Advertencias <span class="muted">(${v.advertencias.length})</span></h2>
      ${alertList(v.advertencias, "advertencias", "Advertencias del diseño", true)}
    </section>` : ""}

    ${infoItems.length ? `<details>
      <summary>Notas del motor <span class="muted">(${infoItems.length})</span></summary>
      ${alertList(infoItems, "info", "Notas del motor")}
    </details>` : ""}

    ${blocked ? "" : `<section aria-labelledby="h-res">
      <h2 class="section-label" id="h-res">Resumen</h2>
      <dl class="facts">
        <div><dt>Ancho de franja</dt><span class="lead"></span><dd class="num">${fmt(p.ancho_franja_m)} m</dd></div>
        <div><dt>Pasadas de cosecha por franja</dt><span class="lead"></span><dd class="num">${p.pasadas_cosecha_por_franja ?? "—"}</dd></div>
        <div><dt>Repeticiones (bloques)</dt><span class="lead"></span><dd class="num">${nBlocks}</dd></div>
        <div><dt>Superficie del ensayo</dt><span class="lead"></span><dd class="num">${fmt(p.area_ensayo_ha)} ha</dd></div>
        <div><dt>Dirección de las franjas</dt><span class="lead"></span><dd class="num">${fmt(p.orientacion_grados)}°</dd></div>
        <div><dt>Semilla del sorteo</dt><span class="lead"></span><dd class="mono">${escapeHTML(p.semilla_aleatorizacion ?? "—")}</dd></div>
      </dl>
      <div class="btnrow" style="margin-top:8px"><button type="button" class="btn btn-ghost" data-zoom>Acercar el mapa a las franjas</button></div>
    </section>`}

    ${blocked ? "" : positionsTable(p.balance_posiciones, info, tag)}

    ${p.como_aplica_cada_maquina ? `<section aria-labelledby="h-maq">
      <h2 class="section-label" id="h-maq">Cómo trabaja cada máquina</h2>
      <dl class="facts">${Object.entries(p.como_aplica_cada_maquina).map(([m, v]) =>
        `<div><dt>${escapeHTML(cap(m))}</dt><span class="lead"></span><dd style="font-family:var(--body);font-weight:400">${escapeHTML(v)}</dd></div>`).join("")}</dl>
    </section>` : ""}

    ${p.fuentes_de_datos ? `<section aria-labelledby="h-src">
      <h2 class="section-label" id="h-src">Con qué datos se armó</h2>
      <dl class="facts">${Object.entries(p.fuentes_de_datos).map(([k, v]) =>
        `<div><dt>${escapeHTML(cap(k))}</dt><span class="lead"></span><dd style="font-family:var(--body);font-weight:400">${escapeHTML(v)}</dd></div>`).join("")}</dl>
    </section>` : ""}

    ${(p.preguntas_para_el_productor ?? []).length ? `<details>
      <summary>Preguntas para vos <span class="muted">(${p.preguntas_para_el_productor.length})</span></summary>
      <ol class="questions">${p.preguntas_para_el_productor.map((q) => `<li>${escapeHTML(q)}</li>`).join("")}</ol>
    </details>` : ""}

    <div class="actions btnrow">
      <button type="button" class="btn btn-primary" data-continue ${blocked ? "disabled" : ""}>
        ${blocked ? `Continuar (hay ${errors.length || 1} ${errors.length === 1 ? "error" : "errores"})` : "Simular cosecha y ver informe"}</button>
      ${blocked ? "" : `<button type="button" class="btn btn-secondary" data-rerandomize>Volver a aleatorizar</button>`}
      <button type="button" class="btn btn-ghost" data-back>Volver a Ensayo</button>
    </div>`;

  panel.querySelector("[data-zoom]")?.addEventListener("click", () => fitStrips(state.map, state));
  panel.querySelector("[data-rerandomize]")?.addEventListener("click", () => rerandomize(ctx));
  panel.querySelectorAll("[data-block]").forEach((b) => (b.onclick = () => zoomToBlock(state.map, state, Number(b.dataset.block))));
  const pre = Number(new URLSearchParams(location.search).get("bloque"));
  if (pre && strips) zoomToBlock(state.map, state, pre);
  panel.querySelector("[data-back]").onclick = () => ctx.go("ensayo");
  panel.querySelector("[data-continue]").onclick = () => ctx.go("informe");
}

// Experto más cercano junto a la advertencia (decisión 7B). Los de la demo son ficticios y lo dicen.
function expertHTML(e) {
  if (!e) return "";
  const km = Number(e.distancia_km).toLocaleString("es-AR", { maximumFractionDigits: 1 });
  return `<span class="expert">Cerca tuyo: <b>${escapeHTML(e.nombre)}</b> · a ${km} km${e.tarifa_orientativa ? ` · ${escapeHTML(e.tarifa_orientativa)}` : ""}${e.contacto ? ` · ${escapeHTML(e.contacto)}` : ""}</span>`;
}

// Cuántas veces cae cada tratamiento en cada posición del bloque (aleatorización balanceada, CLAUDE.md).
function positionsTable(balance, info, tag) {
  if (!balance) return "";
  const n = Object.values(balance)[0]?.length ?? 0;
  const names = n === 2 ? ["Izquierda", "Derecha"] : n === 3 ? ["Izquierda", "Centro", "Derecha"] : Array.from({ length: n }, (_, i) => `Posición ${i + 1}`);
  const rows = info.order.filter((t) => balance[t]);
  return `<section aria-labelledby="h-bal">
    <h2 class="section-label" id="h-bal">Sorteo balanceado</h2>
    <p class="muted" style="margin:0 0 8px">Cuántas veces queda cada tratamiento en cada lugar del bloque. Parejo = ningún tratamiento se lleva siempre el mismo costado del lote.</p>
    <table class="table">
      <thead><tr><th scope="col">Tratamiento</th>${names.map((x) => `<th scope="col" class="r">${x}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((t) => `<tr><td>${tag(t)} ${escapeHTML(t)}</td>${balance[t].map((v) => `<td class="r num">${v}</td>`).join("")}</tr>`).join("")}</tbody>
    </table>
  </section>`;
}

// El esquema tiene que leerse igual que el mapa (norte arriba). Si las franjas corren norte-sur,
// se leen de oeste a este; si corren este-oeste, de norte a sur.
function stripsRunNorthSouth(fc) {
  const r = fc.features[0]?.geometry.coordinates[0];
  if (!r) return true;
  // lado largo de la franja: el más largo entre r0→r1 y r1→r2 (en grados, alcanza para comparar ejes)
  const s1 = [r[1][0] - r[0][0], r[1][1] - r[0][1]];
  const s2 = [r[2][0] - r[1][0], r[2][1] - r[1][1]];
  const long = Math.hypot(...s1) > Math.hypot(...s2) ? s1 : s2;
  return Math.abs(long[1]) > Math.abs(long[0] * Math.cos((r[0][1] * Math.PI) / 180));
}

function onScreenOrder(fc, block) {
  const feats = fc.features.filter((f) => f.properties.bloque === block);
  if (!feats.length) return null;
  const ns = stripsRunNorthSouth(fc);
  const center = (f) => {
    const ring = f.geometry.coordinates[0].slice(0, -1);
    return [ring.reduce((s, p) => s + p[0], 0) / ring.length, ring.reduce((s, p) => s + p[1], 0) / ring.length];
  };
  return feats
    .map((f) => ({ t: f.properties.tratamiento, c: center(f) }))
    .sort((a, b) => (ns ? a.c[0] - b.c[0] : b.c[1] - a.c[1]))
    .map((x) => x.t);
}

function readingHint(fc) {
  return stripsRunNorthSouth(fc)
    ? "Cada fila es un bloque, leído de oeste a este como en el mapa."
    : "Cada fila es un bloque, leído de norte a sur como en el mapa.";
}

// compact: avisos que no bloquean, más chicos y sin etiqueta (el título de la sección ya dice qué son).
function alertList(items, level, label, compact = false) {
  if (!items.length) return "";
  const lv = LEVEL[level];
  return `<ul class="alerts${compact ? " compact" : ""}" aria-label="${label}">${items.map((l) =>
    `<li class="alert ${lv.cls}" ${level === "errores" ? 'role="alert"' : ""}>${compact ? "" : `<b>${lv.label}</b>`}
      <span>${escapeHTML(l.mensaje)}${expertHTML(l.experto)}</span></li>`).join("")}</ul>`;
}

const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1).replaceAll("_", " ");
const fmt = (n) => (n == null ? "—" : Number(n).toLocaleString("es-AR", { maximumFractionDigits: 1 }));
