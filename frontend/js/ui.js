// Piezas de interfaz compartidas entre pantallas.
import { escapeHTML } from "./map.js";

// Error de la API (RFC 9457) como aviso rojo: qué pasó y, si viene, cómo arreglarlo.
export function errorAlert(err) {
  const fix = err?.fix ? `<br><span class="muted">${escapeHTML(err.fix)}</span>` : "";
  return `<li class="alert err" role="alert"><b>Error</b><span>${escapeHTML(err?.message || "Algo falló.")}${fix}</span></li>`;
}
