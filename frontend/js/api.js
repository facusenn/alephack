// Fuente de datos del frontend. Hoy solo existe el "modo ejemplo", que lee los archivos de data/sample.
// Cuando esté la API (docs/SPEC.md: POST /design, /simulate, /analyze), se agrega acá el modo "api"
// con la misma interfaz y las pantallas no cambian.

const SAMPLE = "/data/sample";

// Los 5 ensayos de data/sample/ensayos_ejemplo (descripciones del README de esa carpeta).
export const SAMPLE_TRIALS = [
  { key: "maiz_hibridos", title: "Híbridos de maíz", blurb: "Caso simple con sembradora. Buen primer ejemplo." },
  { key: "soja_fungicida", title: "Fungicida en soja", blurb: "La pulverizadora es más ancha que el cabezal: se cosechan las pasadas centrales." },
  { key: "maiz_nutreo_n", title: "Urea vs Nutreo N en maíz", blurb: "Producto que dice reemplazar urea. Dos máquinas y franja de 36 m." },
  { key: "maiz_densidad", title: "Densidad de siembra en maíz", blurb: "60k, 75k y 90k plantas: la respuesta depende del ambiente." },
  { key: "fertilizacion_p", title: "Fertilización con fósforo", blurb: "Advierte que los tratamientos no aportan el mismo P." },
];

async function getJSON(url) {
  let res;
  try {
    res = await fetch(url);
  } catch {
    throw new Error("No se pudo conectar con el servidor.");
  }
  if (!res.ok) throw new Error(`No se pudo leer ${url} (error ${res.status}).`);
  return res.json();
}

export const api = {
  mode: "ejemplo",

  loadDemoField() {
    return getJSON(`${SAMPLE}/lote_demo/lote_demo.geojson`);
  },

  loadScenario(trialKey) {
    return getJSON(`${SAMPLE}/ensayos_ejemplo/${trialKey}/escenario.json`);
  },

  // En modo ejemplo el "diseño" es la propuesta que ya generó el motor para ese ensayo.
  async design(trialKey) {
    const [proposal, strips] = await Promise.all([
      getJSON(`${SAMPLE}/ensayos_ejemplo/${trialKey}/propuesta.json`),
      getJSON(`${SAMPLE}/ensayos_ejemplo/${trialKey}/franjas.geojson`),
    ]);
    return { proposal, strips };
  },

  // En modo ejemplo solo hay informe armado para estos ensayos (data/sample/informe_ejemplo/).
  sampleReports: ["maiz_hibridos"],

  // Simula la cosecha y la analiza. En modo ejemplo devuelve el informe de ejemplo, que tiene la forma
  // propuesta para POST /analyze (contrastes = backend/analyze.contrasts() + economía y semáforo).
  async analyze(trialKey) {
    if (!this.sampleReports.includes(trialKey)) return null;
    return getJSON(`${SAMPLE}/informe_ejemplo/${trialKey}.json`);
  },

  canRerandomize: false,
};
