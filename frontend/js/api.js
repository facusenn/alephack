// Cliente de la API (contrato en docs/SPEC.md › "Contrato de la API").
// Servido por FastAPI (uvicorn backend.app:app), la API está en el mismo origen. Abierto desde otro
// servidor de desarrollo, se usa ?api=<url> o, por defecto, http://127.0.0.1:8000 (CORS abierto en local).

function apiBase() {
  const param = new URLSearchParams(location.search).get("api");
  if (param) return param.replace(/\/$/, "");
  const sameOrigin = ["/", "/app", "/index.html"].includes(location.pathname);  // servido por FastAPI
  return location.port === "8000" || sameOrigin ? "" : "http://127.0.0.1:8000";
}
const BASE = apiBase();

// Error de la API con el formato RFC 9457 del backend: title, detail, fix, retry.
export class ApiError extends Error {
  constructor(problem, status) {
    super(problem?.detail || problem?.title || `Error ${status}`);
    this.problem = problem ?? {};
    this.status = status;
    this.fix = problem?.fix ?? "";
    this.retry = problem?.retry ?? status >= 500;
  }
}

async function call(method, path, body) {
  let res;
  try {
    res = await fetch(BASE + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError({ detail: "No se pudo conectar con el motor.", fix: "Revisá que el servidor esté corriendo (uvicorn backend.app:app).", retry: true }, 0);
  }
  if (!res.ok) {
    let problem = null;
    try { problem = await res.json(); } catch { /* respuesta sin JSON */ }
    throw new ApiError(problem, res.status);
  }
  return res.json();
}

// Descripciones cortas para la lista de ensayos de ejemplo (el nombre viene de la API).
export const EXAMPLE_BLURBS = {
  maiz_hibridos: "Caso simple con sembradora. Buen primer ejemplo.",
  soja_fungicida: "La pulverizadora es más ancha que el cabezal: se cosechan las pasadas centrales.",
  maiz_nutreo_n: "Producto que dice reemplazar urea. Dos máquinas y franja de 36 m.",
  maiz_densidad: "60k, 75k y 90k plantas: la respuesta depende del ambiente.",
  fertilizacion_p: "Advierte que los tratamientos no aportan el mismo P.",
};

export const api = {
  // [{lote_id, nombre, ha, contorno: Feature, zonas: FeatureCollection}]
  lots: () => call("GET", "/lotes"),

  // [{id, nombre, escenario}]
  examples: () => call("GET", "/ensayos-ejemplo"),

  // Ambientación satelital de un lote marcado: {id, estado: no_disponible|pendiente|calculando|listo|error, paso, pasos_total, mensaje, zonas?, resumen?}
  ownLot: (contorno) => call("POST", "/lotes/propio", { contorno }),
  ownLotStatus: (id) => call("GET", `/lotes/propio/${encodeURIComponent(id)}`),

  // {bloqueado, validacion: {errores, advertencias, info}, propuesta, franjas}
  // Lote marcado por el productor: loteId null y el contorno (diseño a ciegas).
  design: (loteId, escenario, contorno = null) => call("POST", "/design", { lote_id: loteId, escenario, contorno }),

  // {titular, contrastes, prueba_f, franja_unica, limpieza, advertencias, franjas, puntos, detalle_tecnico, precio_grano_usd_t}
  analyze: ({ escenario, franjas, precios, modoSemaforo = "B", reglaOutliers = "iqr", semillaCosecha = 1, zonasExcluidas = null }) =>
    call("POST", "/analyze", {
      escenario,
      franjas,
      cosecha: { tipo: "simulada", semilla: semillaCosecha },
      precios,
      regla_outliers: reglaOutliers,
      modo_semaforo: modoSemaforo,
      zonas_excluidas: zonasExcluidas,
    }),
};
