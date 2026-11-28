// Piezas de interfaz compartidas entre pantallas.
import { escapeHTML } from "./map.js";

// Nombres de campos del escenario como los ve el productor (el motor los nombra como en escenario.json).
const FIELD_LABELS = {
  ancho_cabezal_m: "ancho del cabezal", ancho_aplicacion_m: "ancho de la máquina que aplica", maquinas_tratamiento: "máquinas",
  nombre: "nombre del ensayo", objetivo: "qué querés averiguar", tratamientos: "tratamientos", testigo: "testigo",
  repeticiones: "repeticiones", cultivo: "cultivo", orientacion_grados: "dirección de las franjas", semilla: "semilla",
  monitor_rinde: "monitor de rinde", plan_cosecha_alternativo: "plan de cosecha",
};
// Las claves con guion bajo se traducen siempre; las palabras sueltas, solo en la lista "…estos campos: a, b, c."
const humanize = (text) => String(text)
  .replace(/(campos: )([^.]+)/, (_, pre, list) => pre + list.split(/,\s*/).map((k) => FIELD_LABELS[k.trim()] ?? k).join(", "))
  .replace(/\b[a-z]+(?:_[a-z]+)+\b/g, (k) => FIELD_LABELS[k] ?? k);

// Error de la API (RFC 9457) como aviso rojo: qué pasó y, si viene, cómo arreglarlo.
export function errorAlert(err) {
  const fix = err?.fix ? `<br><span class="muted">${escapeHTML(humanize(err.fix))}</span>` : "";
  return `<li class="alert err" role="alert"><b>Error</b><span>${escapeHTML(humanize(err?.message || "Algo falló."))}${fix}</span></li>`;
}
