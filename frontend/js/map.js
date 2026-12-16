// Mapa del lote: imagen satelital por defecto (Esri World Imagery) y, sin internet o a elección,
// el plano de mensura (perímetro en tinta sobre fondo claro). Norte y escala en metros siempre.
/* global L */

const INK = "#15241B";
const MIN_LABEL_PX = 22; // ancho mínimo de franja en pantalla para escribirle "T1" adentro
const MIN_SEPARATOR_PX = 14; // por debajo, las franjas van sin borde blanco para que se vea el color
const SATELLITE_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const SATELLITE_ATTRIBUTION = "Imagen © Esri, Maxar, Earthstar Geographics";
const TILE_ERRORS_BEFORE_FALLBACK = 4;

// Un solo mapa por página: el fondo elegido y lo que hay que redibujar al cambiarlo viven acá.
const base = { map: null, satellite: null, mode: "satelite", restylers: new Set(), control: null, offline: false };

const fieldStyle = () => (base.mode === "satelite"
  ? { color: "#FFFFFF", weight: 2.5, fill: false }
  : { color: INK, weight: 2, fillColor: "#FFFFFF", fillOpacity: 0.9 });
const blockStyle = () => ({ color: base.mode === "satelite" ? "#FFFFFF" : INK, weight: base.mode === "satelite" ? 2 : 1.5, fill: false, interactive: false });

export function createMap(el) {
  const map = L.map(el, { zoomSnap: 0.25, zoomDelta: 0.5, minZoom: 10, maxZoom: 21 });
  map.attributionControl.setPrefix(false);
  map.setView([-32.70, -62.14], 14);
  L.control.scale({ imperial: false, position: "bottomright", maxWidth: 160 }).addTo(map);
  addNorthArrow(map);
  base.map = map;
  base.satellite = L.tileLayer(SATELLITE_URL, { maxZoom: 21, maxNativeZoom: 19, attribution: SATELLITE_ATTRIBUTION });
  // Sin internet las imágenes fallan: después de unos errores sin ninguna imagen cargada, se pasa al plano.
  let loaded = 0, failed = 0;
  base.satellite.on("tileload", () => { loaded += 1; });
  base.satellite.on("tileerror", () => {
    failed += 1;
    if (!loaded && failed >= TILE_ERRORS_BEFORE_FALLBACK && base.mode === "satelite") {
      base.offline = true;
      setBasemap("plano");
    }
  });
  addBasemapToggle(map);
  setBasemap("satelite");
  // Rayado del testigo: un <pattern> dentro del SVG donde Leaflet dibuja los polígonos.
  map.on("layeradd", () => ensurePatterns(map));
  return map;
}

export function setBasemap(mode) {
  base.mode = mode;
  const { map, satellite } = base;
  if (mode === "satelite") satellite.addTo(map); else satellite.remove();
  map.getContainer().classList.toggle("is-satellite", mode === "satelite");
  base.restylers.forEach((fn) => fn());
  base.control?.update();
}

function addBasemapToggle(map) {
  const Toggle = L.Control.extend({
    options: { position: "topleft" },
    onAdd() {
      const div = L.DomUtil.create("div", "map-toggle");
      div.setAttribute("role", "group");
      div.setAttribute("aria-label", "Fondo del mapa");
      div.innerHTML = `<button type="button" data-mode="satelite">Satélite</button><button type="button" data-mode="plano">Plano</button>
        <p class="map-toggle-note" hidden>Sin conexión: se muestra el plano</p>`;
      div.querySelectorAll("button").forEach((b) => (b.onclick = () => { base.offline = false; setBasemap(b.dataset.mode); }));
      L.DomEvent.disableClickPropagation(div);
      return div;
    },
  });
  base.control = new Toggle().addTo(map);
  base.control.update = () => {
    const div = base.control.getContainer();
    div.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === base.mode)));
    div.querySelector(".map-toggle-note").hidden = !base.offline;
  };
}

function addNorthArrow(map) {
  const North = L.Control.extend({
    options: { position: "bottomleft" },
    onAdd() {
      const div = L.DomUtil.create("div", "map-north");
      div.setAttribute("aria-hidden", "true");
      div.innerHTML = `<svg width="36" height="52" viewBox="-18 -32 36 52"><rect x="-18" y="-32" width="36" height="52" rx="6" fill="#FFFFFF" fill-opacity=".9"/>
        <path d="M0,-26 L9,6 L0,0 L-9,6 Z" fill="${INK}"/>
        <text y="17" text-anchor="middle" font-family="Archivo" font-weight="700" font-size="14" fill="${INK}">N</text></svg>`;
      return div;
    },
  });
  new North().addTo(map);
}

function ensurePatterns(map) {
  const svg = map.getPanes().overlayPane.querySelector("svg");
  if (!svg || svg.querySelector("#ctrl-hatch")) return;
  const ns = "http://www.w3.org/2000/svg";
  const defs = document.createElementNS(ns, "defs");
  defs.innerHTML = `<pattern id="ctrl-hatch" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="9" height="9" fill="#F1EFE6"/><line x1="0" y1="0" x2="0" y2="9" stroke="#CFCBB9" stroke-width="2.5"/></pattern>`;
  svg.prepend(defs);
}

export function showField(map, geojson, state) {
  state.fieldLayer?.remove();
  state.fieldLayer = L.geoJSON(geojson, { style: fieldStyle, interactive: false }).addTo(map);
  const layer = state.fieldLayer;
  base.restylers.add(function restyleField() {
    if (!map.hasLayer(layer)) { base.restylers.delete(restyleField); return; }
    layer.setStyle(fieldStyle());
  });
  map.fitBounds(state.fieldLayer.getBounds(), { padding: [40, 40], animate: false });
}

// Franjas coloreadas por tratamiento, contorno grueso por bloque y etiquetas que aparecen al acercarse.
export function showStrips(map, stripsFC, colorInfo, state) {
  clearStrips(state);
  const { colors } = colorInfo;
  const byBlock = new Map();

  state.stripLayer = L.geoJSON(stripsFC, {
    style: (f) => {
      const c = colors.get(f.properties.tratamiento);
      return { color: "#FFFFFF", weight: 1, fillColor: c?.fill ?? "#999", fillOpacity: 1 };
    },
    onEachFeature: (f, layer) => {
      const p = f.properties;
      layer.bindTooltip(`Bloque ${p.bloque} · Franja ${p.franja}<br><b>${escapeHTML(p.tratamiento)}</b>`, { className: "strip-tip", sticky: true });
      const ring = f.geometry.coordinates[0];
      if (!byBlock.has(p.bloque)) byBlock.set(p.bloque, { pts: [], centers: [] });
      byBlock.get(p.bloque).pts.push(...ring);
      byBlock.get(p.bloque).centers.push(centroid(ring.slice(0, -1).map(([x, y]) => [y, x])));
    },
  }).addTo(map);

  // Contorno de cada bloque: casco convexo de sus franjas (son rectángulos paralelos y vecinos).
  // El centro es el promedio de los centros de sus franjas (el de los vértices del casco queda corrido).
  state.blockLayer = L.layerGroup().addTo(map);
  state.blockCenters = new Map();
  for (const [block, { pts, centers }] of byBlock) {
    const hull = convexHull(pts).map(([x, y]) => [y, x]);
    L.polygon(hull, blockStyle()).addTo(state.blockLayer);
    state.blockCenters.set(block, centroid(centers));
  }

  const blocks = state.blockLayer;
  base.restylers.add(function restyleBlocks() {
    if (!map.hasLayer(blocks)) { base.restylers.delete(restyleBlocks); return; }
    blocks.eachLayer((l) => l.setStyle?.(blockStyle()));
  });

  state.labelLayer = L.layerGroup().addTo(map);
  const indexOf = new Map(colorInfo.order.map((t, i) => [t, i + 1]));
  state.colorInfo = colorInfo;
  state.labelFor = (props) => ({ text: `T${indexOf.get(props.tratamiento)}`, ink: colors.get(props.tratamiento)?.ink ?? INK });
  const drawLabels = () => {
    state.labelLayer.clearLayers();
    // "Bloque N" debajo del centro (las "T1" van arriba); se saltea si choca con una etiqueta ya puesta.
    const placed = [];
    for (const [block, c] of [...state.blockCenters].sort((x, y) => x[0] - y[0])) {
      const p = map.latLngToContainerPoint(c);
      if (placed.some((q) => Math.abs(q.x - p.x) < 84 && Math.abs(q.y - p.y) < 28)) continue;
      placed.push(p);
      L.marker(c, { interactive: false, keyboard: false,
        icon: L.divIcon({ className: "", html: `<div class="block-label">Bloque ${block}</div>`, iconSize: [80, 24], iconAnchor: [40, -14] }) })
        .addTo(state.labelLayer);
    }
    state.stripLayer.eachLayer((layer) => {
      const ring = layer.feature.geometry.coordinates[0];
      const a = map.latLngToContainerPoint([ring[0][1], ring[0][0]]);
      const b = map.latLngToContainerPoint([ring[1][1], ring[1][0]]);
      // Franjas finas en pantalla: el borde blanco se come el color, así que el borde va del mismo color.
      if (!layer.flagged) {
        const wide = a.distanceTo(b) >= MIN_SEPARATOR_PX;
        const fill = layer.options.fillColor;
        layer.setStyle({ color: wide ? "#FFFFFF" : fill.startsWith("url(") ? "#CFCBB9" : fill, weight: 1 });
      }
      if (a.distanceTo(b) < MIN_LABEL_PX) return;
      const { text, ink } = state.labelFor(layer.feature.properties);
      const pos = centroid(ring.slice(0, -1).map(([x, y]) => [y, x]));
      L.marker(pos, { interactive: false, keyboard: false,
        icon: L.divIcon({ className: "", html: `<div class="strip-label" style="color:${ink}">${escapeHTML(text)}</div>`,
          iconSize: [72, 18], iconAnchor: [36, 30] }) }).addTo(state.labelLayer);
    });
  };
  state.onZoom = drawLabels;
  map.on("zoomend", drawLabels);
  drawLabels();

  state.legend = legendControl(colorInfo).addTo(map);
}

// Rinde por franja: 5 clases de igual amplitud, de arena a marrón (no se confunde con los verdes de tratamiento).
const YIELD_RAMP = [
  { fill: "#F6E8B1", ink: INK }, { fill: "#E9C46A", ink: INK }, { fill: "#D49A3A", ink: INK },
  { fill: "#A8642A", ink: "#FFFFFF" }, { fill: "#6E3B1C", ink: "#FFFFFF" },
];
const AMBER = "#F2B233";

// mode: "treatment" | "yield". yieldByStrip: Map(franja -> kg/ha). flagged: Set de franjas con advertencia (borde ámbar).
export function colorStrips(state, mode, { yieldByStrip = new Map(), flagged = new Set() } = {}) {
  if (!state.stripLayer) return;
  const { colors } = state.colorInfo;
  const ys = [...yieldByStrip.values()];
  const lo = Math.min(...ys), hi = Math.max(...ys), step = (hi - lo) / YIELD_RAMP.length || 1;
  const classOf = (y) => YIELD_RAMP[Math.min(YIELD_RAMP.length - 1, Math.floor((y - lo) / step))];
  const kg = (v) => Math.round(v).toLocaleString("es-AR");

  state.stripLayer.eachLayer((layer) => {
    const p = layer.feature.properties;
    const isFlagged = flagged.has(p.franja);
    const fill = mode === "yield" && yieldByStrip.has(p.franja) ? classOf(yieldByStrip.get(p.franja)).fill : colors.get(p.tratamiento)?.fill ?? "#999";
    layer.flagged = isFlagged;
    layer.setStyle({ fillColor: fill, color: isFlagged ? AMBER : "#FFFFFF", weight: isFlagged ? 4 : 1 });
    if (isFlagged) layer.bringToFront();
    const y = yieldByStrip.get(p.franja);
    layer.setTooltipContent(`Bloque ${p.bloque} · Franja ${p.franja}<br><b>${escapeHTML(p.tratamiento)}</b>` +
      (y != null ? `<br>${kg(y)} kg/ha` : "") + (isFlagged ? `<br>Tiene una advertencia` : ""));
  });

  const indexOf = new Map(state.colorInfo.order.map((t, i) => [t, i + 1]));
  state.labelFor = (p) => {
    const y = yieldByStrip.get(p.franja);
    if (mode === "yield" && y != null) return { text: `T${indexOf.get(p.tratamiento)} · ${kg(y)}`, ink: classOf(y).ink };
    return { text: `T${indexOf.get(p.tratamiento)}`, ink: colors.get(p.tratamiento)?.ink ?? INK };
  };
  state.onZoom?.();

  state.legend?.remove();
  state.legend = (mode === "yield" && ys.length ? yieldLegend(lo, step, kg) : legendControl(state.colorInfo)).addTo(state.map);
}

function yieldLegend(lo, step, kg) {
  const Legend = L.Control.extend({
    options: { position: "bottomright" },
    onAdd() {
      const div = L.DomUtil.create("div", "map-legend");
      div.innerHTML = `<strong>Rinde por franja (kg/ha)</strong>` + YIELD_RAMP.slice().reverse().map((c, i) => {
        const k = YIELD_RAMP.length - 1 - i;
        return `<div><span class="sw" style="background:${c.fill}"></span>${kg(lo + k * step)} a ${kg(lo + (k + 1) * step)}</div>`;
      }).join("");
      L.DomEvent.disableClickPropagation(div);
      return div;
    },
  });
  return new Legend();
}

export function clearStrips(state) {
  for (const k of ["stripLayer", "blockLayer", "labelLayer", "legend"]) { state[k]?.remove(); state[k] = null; }
  if (state.onZoom) { state.map?.off("zoomend", state.onZoom); state.onZoom = null; }
}

export function fitStrips(map, state) {
  if (state.stripLayer) map.fitBounds(state.stripLayer.getBounds(), { padding: [48, 48] });
}

// Las franjas miden ~8–36 m por ~800 m: encuadrar el bloque entero las deja finitas.
// Se centra en el bloque con un zoom que dé ~70 px por franja, para ver colores y orden.
export function zoomToBlock(map, state, block) {
  const center = state.blockCenters?.get(block);
  if (!center || !state.stripLayer) return;
  let widthM = null;
  state.stripLayer.eachLayer((l) => {
    if (widthM == null && l.feature.properties.bloque === block) {
      const r = l.feature.geometry.coordinates[0];
      widthM = map.distance([r[0][1], r[0][0]], [r[1][1], r[1][0]]);
    }
  });
  const metersPerPx = (widthM ?? 10) / 70;
  const zoom = Math.log2((156543.03 * Math.cos((center[0] * Math.PI) / 180)) / metersPerPx);
  map.setView(center, Math.min(zoom, map.getMaxZoom()), { animate: false });
}

function legendControl({ colors, order }) {
  const Legend = L.Control.extend({
    options: { position: "bottomright" },
    onAdd() {
      const div = L.DomUtil.create("div", "map-legend");
      div.innerHTML = order.map((t, i) => {
        const c = colors.get(t);
        const sw = c.isControl ? `<span class="sw hatch-ctrl"></span>` : `<span class="sw" style="background:${c.fill}"></span>`;
        return `<div>${sw}T${i + 1} · ${escapeHTML(t)}${c.isControl && !/testigo/i.test(t) ? " (testigo)" : ""}</div>`;
      }).join("");
      L.DomEvent.disableClickPropagation(div);
      return div;
    },
  });
  return new Legend();
}

export function treatmentSwatch(c) {
  return c.isControl ? `<span class="sw hatch-ctrl"></span>` : `<span class="sw" style="background:${c.fill}"></span>`;
}

function convexHull(points) {
  const pts = [...new Map(points.map((p) => [p.join(","), p])).values()].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (pts.length < 3) return pts;
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [], upper = [];
  for (const p of pts) { while (lower.length >= 2 && cross(lower.at(-2), lower.at(-1), p) <= 0) lower.pop(); lower.push(p); }
  for (const p of pts.slice().reverse()) { while (upper.length >= 2 && cross(upper.at(-2), upper.at(-1), p) <= 0) upper.pop(); upper.push(p); }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}

function centroid(latlngs) {
  const n = latlngs.length;
  return [latlngs.reduce((s, p) => s + p[0], 0) / n, latlngs.reduce((s, p) => s + p[1], 0) / n];
}

export function escapeHTML(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Ambientes del lote (zonas de productividad baja/media/alta y exclusiones) sobre el mapa del paso Ensayo.
const ZONE_FILL = { baja: "#C98B2B", media: "#E9D9A6", alta: "#3C7A36", exclusion: "#5E6B63" };
export function showZones(map, zonesFC, state) {
  state.zoneLayer?.remove();
  if (!zonesFC?.features?.length) { state.zoneLayer = null; return; }
  state.zoneLayer = L.geoJSON(zonesFC, {
    interactive: false,
    style: (f) => ({ stroke: false, fillColor: ZONE_FILL[f.properties?.zona] ?? ZONE_FILL.media, fillOpacity: 0.45 }),
  }).addTo(map);
  state.fieldLayer?.bringToFront();
}
export function clearZones(state) { state.zoneLayer?.remove(); state.zoneLayer = null; }
export const ZONE_COLORS = ZONE_FILL;
