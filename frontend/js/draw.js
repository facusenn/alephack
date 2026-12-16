// Dibujo guiado del lote sobre el mapa: buscar el lugar, marcar las esquinas (tocando el mapa o con la mira
// del centro, que sirve también con teclado), deshacer, terminar y después ajustar esquinas.
// Usa los handlers de Leaflet.draw, sin su barra de íconos.
/* global L */

const AMBER = "#F2B233";
const NOMINATIM = "https://nominatim.openstreetmap.org/search";

let ui = null;          // elementos de la barra (index.html › #draw-ui)
let session = null;     // { mode: "draw"|"edit", handler|poly, onDone, onCancel, count }
let lastSearch = 0;

spanishLabels();

export function initDrawUI() {
  const root = document.getElementById("draw-ui");
  ui = {
    root,
    status: root.querySelector("[data-status]"),
    add: root.querySelector("[data-add]"),
    undo: root.querySelector("[data-undo]"),
    finish: root.querySelector("[data-finish]"),
    cancel: root.querySelector("[data-cancel]"),
    search: root.querySelector("[data-search]"),
    place: root.querySelector("#place-input"),
    results: root.querySelector("[data-results]"),
    locate: root.querySelector("[data-locate]"),
    cross: document.getElementById("draw-crosshair"),
  };
  [ui.root, ui.cross].forEach((el) => L.DomEvent.disableClickPropagation(el));
  L.DomEvent.disableScrollPropagation(ui.root);
  ui.add.onclick = () => session?.handler?.addVertex(session.map.getCenter());
  ui.undo.onclick = () => session?.handler?.deleteLastVertex();
  ui.finish.onclick = finish;
  ui.cancel.onclick = () => stop(true);
  ui.search.onsubmit = (e) => { e.preventDefault(); searchPlace(ui.place.value); };
  ui.locate.onclick = locateMe;
  document.addEventListener("keydown", onKey);
}

export const isDrawing = () => Boolean(session);

// Dibujar un lote nuevo. onDone recibe un FeatureCollection con un polígono.
export function startDrawing(map, { onDone, onCancel }) {
  stop(false);
  const handler = new L.Draw.Polygon(map, {
    allowIntersection: false,
    showArea: true, metric: true,
    icon: vertexIcon(), touchIcon: vertexIcon(true),
    shapeOptions: { color: AMBER, weight: 3, fillColor: AMBER, fillOpacity: 0.15 },
    drawError: { color: "#B42318", message: "Los lados no se pueden cruzar" },
  });
  session = { mode: "draw", map, handler, onDone, onCancel, count: 0 };
  map.on(L.Draw.Event.DRAWVERTEX, onVertex);
  map.on(L.Draw.Event.CREATED, onCreated);
  handler.enable();
  show("draw");
  update();
  ui.place.focus();
}

// Ajustar las esquinas de un lote ya dibujado o subido.
export function editField(map, fc, { onDone, onCancel }) {
  stop(false);
  const geom = fc.features[0].geometry;
  const ring = (geom.type === "Polygon" ? geom.coordinates : geom.coordinates[0])[0];
  const poly = L.polygon(ring.slice(0, -1).map(([x, y]) => [y, x]), { color: AMBER, weight: 3, fillOpacity: 0.12 }).addTo(map);
  poly.editing.enable();
  session = { mode: "edit", map, poly, onDone, onCancel };
  poly.on("edit", update);
  show("edit");
  update();
  ui.finish.focus();
}

export function stopDrawing() { stop(true); }

function stop(cancelled) {
  if (!session) return;
  const s = session;
  session = null;
  s.map.off(L.Draw.Event.DRAWVERTEX, onVertex);
  s.map.off(L.Draw.Event.CREATED, onCreated);
  s.handler?.disable();
  if (s.poly) { s.poly.editing.disable(); s.poly.remove(); }
  ui.root.hidden = true;
  ui.cross.hidden = true;
  ui.root.parentElement.classList.remove("is-drawing");
  ui.results.hidden = true;
  if (cancelled) s.onCancel?.();
}

function finish() {
  if (!session) return;
  if (session.mode === "edit") {
    const fc = { type: "FeatureCollection", features: [session.poly.toGeoJSON()] };
    const done = session.onDone;
    stop(false);
    done(fc);
  } else if (session.count >= 3) {
    session.handler.completeShape();
  }
}

function onVertex(e) {
  if (!session) return;
  session.count = e.layers.getLayers().length;
  session.latlngs = e.layers.getLayers().map((m) => m.getLatLng());
  update();
}

function onCreated(e) {
  if (!session) return;
  const fc = { type: "FeatureCollection", features: [e.layer.toGeoJSON()] };
  const done = session.onDone;
  stop(false);
  done(fc);
}

function show(mode) {
  ui.root.hidden = false;
  ui.root.dataset.mode = mode;
  ui.root.parentElement.classList.add("is-drawing");
  ui.cross.hidden = mode !== "draw";
  ui.search.hidden = mode !== "draw";
  ui.add.hidden = mode !== "draw";
  ui.undo.hidden = mode !== "draw";
  ui.finish.textContent = mode === "draw" ? "Terminar lote" : "Guardar cambios";
}

function update() {
  if (!session) return;
  if (session.mode === "edit") {
    const ha = hectares(session.poly.getLatLngs()[0]);
    ui.status.innerHTML = `<b>Ajustá las esquinas.</b> Arrastrá cada punto. Para sumar una esquina, arrastrá el punto chico del medio de un lado. <span class="num">${fmtHa(ha)}</span>`;
    return;
  }
  const n = session.count;
  ui.undo.disabled = n === 0;
  ui.finish.disabled = n < 3;
  if (n === 0) {
    ui.status.innerHTML = `<b>Paso 1:</b> buscá tu campo o mové el mapa hasta verlo. <b>Paso 2:</b> tocá cada esquina del lote, en orden.`;
  } else if (n < 3) {
    ui.status.innerHTML = `<b>${n} ${n === 1 ? "esquina" : "esquinas"}.</b> Seguí marcando: hacen falta al menos 3.`;
  } else {
    ui.status.innerHTML = `<b>${n} esquinas · <span class="num">${fmtHa(hectares(session.latlngs))}</span>.</b> Tocá el primer punto o “Terminar lote” para cerrarlo.`;
  }
}

function onKey(e) {
  if (!session) return;
  const typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
  if (e.key === "Escape") { e.preventDefault(); stop(true); return; }
  if (typing) return;
  if (e.key === "Enter" && e.target.tagName !== "BUTTON") { e.preventDefault(); finish(); }
  if (session?.mode === "draw" && (e.key === "Backspace" || (e.key === "z" && (e.ctrlKey || e.metaKey)))) {
    e.preventDefault(); session.handler.deleteLastVertex();
  }
  if (session?.mode === "draw" && (e.key === " " || e.key === "+") && e.target === session.map.getContainer()) {
    e.preventDefault(); session.handler.addVertex(session.map.getCenter());
  }
}

// ---------- buscar el lugar ----------
async function searchPlace(q) {
  q = q.trim();
  if (!q || !session) return;
  const coords = q.match(/^\s*(-?\d+(?:[.,]\d+)?)\s*[,; ]\s*(-?\d+(?:[.,]\d+)?)\s*$/);
  if (coords) {
    const [lat, lon] = [coords[1], coords[2]].map((v) => Number(v.replace(",", ".")));
    if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180) { session.map.setView([lat, lon], 16); results([]); say(`Mapa centrado en ${lat}, ${lon}.`); return; }
  }
  // Nominatim pide como máximo 1 búsqueda por segundo
  const wait = 1100 - (Date.now() - lastSearch);
  if (wait > 0) await new Promise((r) => setTimeout(r, wait));
  lastSearch = Date.now();
  ui.results.hidden = false;
  ui.results.innerHTML = `<li class="muted" role="status">Buscando…</li>`;
  try {
    const url = `${NOMINATIM}?format=jsonv2&limit=5&accept-language=es&countrycodes=ar,uy,py,br,bo,cl&q=${encodeURIComponent(q)}`;
    const r = await fetch(url, { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error(String(r.status));
    results(await r.json());
  } catch {
    ui.results.innerHTML = `<li class="muted" role="status">No se pudo buscar (¿sin conexión?). Mové el mapa a mano o escribí coordenadas: -32.70, -62.14</li>`;
  }
}

function results(list) {
  if (!list.length) {
    ui.results.hidden = !ui.place.value.trim();
    ui.results.innerHTML = `<li class="muted" role="status">No encontramos ese lugar. Probá con la localidad y la provincia, o con coordenadas.</li>`;
    return;
  }
  ui.results.hidden = false;
  ui.results.innerHTML = list.map((p, i) => `<li><button type="button" data-i="${i}">${escapeText(p.display_name)}</button></li>`).join("")
    + `<li class="osm">Búsqueda: © OpenStreetMap</li>`;
  ui.results.querySelectorAll("button").forEach((b) => (b.onclick = () => {
    const p = list[Number(b.dataset.i)];
    const [s, n, w, e] = p.boundingbox.map(Number);
    session?.map.fitBounds([[s, w], [n, e]], { maxZoom: 16 });
    ui.results.hidden = true;
    say(`Mapa en ${p.display_name.split(",")[0]}. Ahora marcá las esquinas del lote.`);
    session?.map.getContainer().focus();
  }));
  ui.results.querySelector("button").focus();
}

function locateMe() {
  if (!navigator.geolocation || !session) { say("Tu navegador no permite usar la ubicación."); return; }
  say("Buscando tu ubicación…");
  navigator.geolocation.getCurrentPosition(
    (pos) => { session?.map.setView([pos.coords.latitude, pos.coords.longitude], 16); say("Mapa en tu ubicación. Marcá las esquinas del lote."); },
    () => say("No pudimos obtener tu ubicación. Buscá el lugar por nombre o mové el mapa."),
    { enableHighAccuracy: true, timeout: 10000 },
  );
}

function say(text) { ui.status.textContent = text; }

// ---------- utilidades ----------
function hectares(latlngs) {
  return latlngs.length >= 3 ? L.GeometryUtil.geodesicArea(latlngs) / 10000 : 0;
}
const fmtHa = (ha) => `${ha.toLocaleString("es-AR", { maximumFractionDigits: 1 })} ha`;
const escapeText = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function vertexIcon(touch) {
  const size = touch ? 22 : 16;
  return new L.DivIcon({ iconSize: new L.Point(size, size), className: "leaflet-div-icon leaflet-editing-icon draw-vertex" });
}

function spanishLabels() {
  if (!L.drawLocal) return;
  const h = L.drawLocal.draw.handlers;
  h.polygon.tooltip = {
    start: "Tocá para marcar la primera esquina",
    cont: "Tocá para marcar la siguiente esquina",
    end: "Tocá el primer punto para cerrar el lote",
  };
  h.polyline.error = "<strong>Error:</strong> los lados no se pueden cruzar";
  L.drawLocal.edit.handlers.edit.tooltip = { text: "Arrastrá las esquinas para ajustarlas", subtext: "" };
}
