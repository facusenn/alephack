// Color de cada tratamiento en el mapa (DESIGN.md › Colors › Tratamientos).
// Testigo: rayado suave. Dosis con orden (60k/75k/90k, N 60/120): verdes de claro a oscuro.
// Productos sin orden (híbridos, fungicidas): paleta categórica.

const INK = "#15241B";
const WHITE = "#FFFFFF";

export const CONTROL = { fill: "url(#ctrl-hatch)", swatchClass: "hatch-ctrl", ink: INK, isControl: true };

const DOSE = {
  light: { fill: "#93C46E", ink: INK },
  mid: { fill: "#5E9C48", ink: INK },
  dark: { fill: "#3C7A36", ink: WHITE },
  darkest: { fill: "#2F6630", ink: WHITE },
};
const DOSE_RAMPS = {
  1: ["dark"],
  2: ["light", "dark"],
  3: ["light", "mid", "dark"],
  4: ["light", "mid", "dark", "darkest"],
};
const CATEGORICAL = [
  { fill: "#1F7373", ink: WHITE },
  { fill: "#5B3A7A", ink: WHITE },
  { fill: "#9A6416", ink: WHITE },
];

export function findControl(treatments, declared) {
  if (declared && treatments.includes(declared)) return declared;
  return treatments.find((t) => /^testigo\b/i.test(t.trim())) ?? null;
}

// Devuelve los tratamientos ordenados por dosis si todos son "mismo texto + un número distinto", si no null.
export function ordinalOrder(names) {
  if (names.length < 2) return null;
  const parsed = names.map((n) => n.match(/^(\D*?)(\d+(?:[.,]\d+)?)(\D*)$/));
  if (parsed.some((m) => !m)) return null;
  const [, pre, , post] = parsed[0];
  if (parsed.some((m) => m[1] !== pre || m[3] !== post)) return null;
  const value = (m) => Number(m[2].replace(",", "."));
  return parsed.slice().sort((a, b) => value(a) - value(b)).map((m) => m.input);
}

export function treatmentColors(treatments, declaredControl) {
  const control = findControl(treatments, declaredControl);
  const rest = treatments.filter((t) => t !== control);
  const out = new Map();
  if (control) out.set(control, CONTROL);

  const ordered = rest.length === 1 ? rest : ordinalOrder(rest);
  if (ordered && DOSE_RAMPS[ordered.length]) {
    DOSE_RAMPS[ordered.length].forEach((k, i) => out.set(ordered[i], { ...DOSE[k] }));
  } else {
    rest.forEach((t, i) => out.set(t, { ...CATEGORICAL[i % CATEGORICAL.length] }));
  }
  return { control, colors: out, order: [control, ...(ordered ?? rest)].filter(Boolean) };
}
