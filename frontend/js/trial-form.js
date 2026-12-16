// Formulario "Mi propio ensayo": el productor carga qué quiere probar y con qué máquinas.
// Arma el escenario del contrato de /design (docs/SPEC.md) y lo valida con las mismas reglas que
// bloquean en el motor (CLAUDE.md › Reglas de dominio), antes de mandarlo.
import { escapeHTML } from "./map.js";

export const TIPOS = {
  hibridos: { label: "Híbridos o variedades", objetivo: "general", maquina: "sembradora",
    ej: ["Mi híbrido de siempre", "Híbrido nuevo"], que: "el híbrido o la variedad" },
  densidad: { label: "Densidad de siembra", objetivo: "general", maquina: "sembradora",
    ej: ["75.000 pl/ha (la de siempre)", "90.000 pl/ha"], que: "la densidad" },
  nitrogeno: { label: "Fertilización con nitrógeno", objetivo: "fertilizacion_n", maquina: "fertilizadora",
    ej: ["Urea 150 kg/ha (lo de siempre)", "Urea 100 kg/ha"], que: "la dosis o el producto" },
  fosforo: { label: "Fertilización con fósforo", objetivo: "fertilizacion_p", maquina: "fertilizadora",
    ej: ["MAP 100 kg/ha (lo de siempre)", "MAP 150 kg/ha"], que: "la dosis o el producto" },
  producto: { label: "Fungicida, bioestimulante u otro producto", objetivo: "general", maquina: "pulverizadora",
    ej: ["Sin aplicar (testigo)", "Producto X"], que: "el producto" },
};
const CULTIVOS = ["maíz", "soja", "trigo", "girasol", "sorgo", "cebada"];
const MAQUINAS = ["sembradora", "fertilizadora", "pulverizadora", "otra"];
const MAX_TRT = 6, MAX_MACH = 3, MIN_REPS = 3, MAX_REPS = 10;

export function defaultForm() {
  return {
    nombre: "", tipo: "hibridos", cultivo: "maíz",
    tratamientos: ["", ""], testigo: 0, repeticiones: 4,
    maquinas: [{ nombre: "sembradora", ancho: "", voleo: false }],
    cabezal: "", cosecha: "monitor", touched: {}, showAll: false,
  };
}

const num = (v) => {
  const n = Number(String(v).replace(",", "."));
  return String(v).trim() === "" || !Number.isFinite(n) ? null : n;
};

// Errores por campo: { "trt-0": "...", reps: "...", ... }
export function validateForm(f) {
  const e = {};
  const names = f.tratamientos.map((t) => t.trim());
  names.forEach((n, i) => { if (!n) e[`trt-${i}`] = "Poné un nombre a este tratamiento."; });
  const seen = new Map();
  names.forEach((n, i) => {
    const k = n.toLowerCase();
    if (!n) return;
    if (seen.has(k)) e[`trt-${i}`] = "Este nombre ya está: cada tratamiento tiene que ser distinto.";
    else seen.set(k, i);
  });
  if (names.length < 2) e.trts = "Hacen falta al menos 2 tratamientos para comparar.";
  if (f.testigo == null || f.testigo >= names.length) e.testigo = "Elegí cuál es el testigo (lo que hacés siempre).";
  const reps = num(f.repeticiones);
  if (reps == null || !Number.isInteger(reps) || reps < MIN_REPS || reps > MAX_REPS)
    e.reps = `Entre ${MIN_REPS} y ${MAX_REPS}. Con menos de ${MIN_REPS} no se puede separar el tratamiento del ambiente.`;
  f.maquinas.forEach((m, i) => {
    const w = num(m.ancho);
    if (w == null) e[`maq-${i}`] = "Poné el ancho de trabajo en metros (ej. 8,4).";
    else if (w < 1 || w > 60) e[`maq-${i}`] = "El ancho tiene que estar entre 1 y 60 m.";
  });
  const cab = num(f.cabezal);
  if (cab == null) e.cabezal = "Poné el ancho del cabezal en metros (ej. 9,1).";
  else if (cab < 1 || cab > 20) e.cabezal = "El ancho del cabezal tiene que estar entre 1 y 20 m.";
  if (f.cosecha === "no") e.cosecha = "Sin monitor de rinde ni balanza no se puede medir cuánto rindió cada franja.";
  return e;
}

export function scenarioFrom(f) {
  const tipo = TIPOS[f.tipo];
  const trts = f.tratamientos.map((t) => t.trim());
  return {
    nombre: f.nombre.trim() || `${tipo.label} en ${f.cultivo}`,
    objetivo: tipo.objetivo,
    cultivo: f.cultivo,
    tratamientos: trts,
    testigo: trts[f.testigo] ?? null,
    repeticiones: num(f.repeticiones) ?? 0,
    maquinas_tratamiento: f.maquinas.map((m) => ({ nombre: m.nombre, ancho_m: num(m.ancho) ?? 0, voleo: Boolean(m.voleo) })),
    ancho_cabezal_m: num(f.cabezal) ?? 0,
    monitor_rinde: f.cosecha === "monitor",
    plan_cosecha_alternativo: f.cosecha === "balanza",
    orientacion_grados: null,
  };
}

// Pinta el formulario en `box`. onChange(form, errors) se llama en cada cambio.
export function renderForm(box, form, onChange) {
  const errors = validateForm(form);
  const show = (k) => form.showAll || form.touched[k];
  const err = (k) => {
    const on = errors[k] && show(k);
    return `<p class="field-err" id="err-${k}" data-err="${k}" ${on ? "" : "hidden"}>${on ? escapeHTML(errors[k]) : ""}</p>`;
  };
  const inv = (k) => `data-inv="${k}" ${errors[k] && show(k) ? `aria-invalid="true" aria-describedby="err-${k}"` : ""}`;
  const tipo = TIPOS[form.tipo];

  box.innerHTML = `
  <div class="tf">
    <div class="tf-field">
      <label for="tf-tipo">¿Qué querés comparar?</label>
      <select id="tf-tipo" data-k="tipo">${Object.entries(TIPOS).map(([k, t]) =>
        `<option value="${k}" ${k === form.tipo ? "selected" : ""}>${t.label}</option>`).join("")}</select>
    </div>
    <div class="tf-field">
      <label for="tf-cultivo">Cultivo</label>
      <select id="tf-cultivo" data-k="cultivo">${CULTIVOS.map((c) =>
        `<option value="${c}" ${c === form.cultivo ? "selected" : ""}>${c[0].toUpperCase() + c.slice(1)}</option>`).join("")}</select>
    </div>

    <fieldset class="tf-group">
      <legend>Tratamientos</legend>
      <p class="tf-help" id="help-trt">Escribí cada opción que querés comparar y marcá cuál es el <b>testigo</b>: lo que hacés siempre.</p>
      <ol class="tf-trts">
        ${form.tratamientos.map((t, i) => `
        <li>
          <span class="tf-trt-n" aria-hidden="true">T${i + 1}</span>
          <div class="tf-trt-main">
            <label class="sr-only" for="tf-trt-${i}">Tratamiento ${i + 1}</label>
            <input id="tf-trt-${i}" data-trt="${i}" type="text" autocomplete="off" maxlength="60"
              placeholder="${escapeHTML(tipo.ej[i] ?? `Opción ${i + 1}`)}" value="${escapeHTML(t)}" ${inv(`trt-${i}`)}>
            ${err(`trt-${i}`)}
          </div>
          <label class="tf-testigo"><input type="radio" name="tf-testigo" value="${i}" ${form.testigo === i ? "checked" : ""}> Testigo</label>
          ${form.tratamientos.length > 2 ? `<button type="button" class="tf-x" data-del-trt="${i}" aria-label="Quitar el tratamiento ${i + 1}">×</button>` : `<span class="tf-x-ph"></span>`}
        </li>`).join("")}
      </ol>
      ${err("testigo")}
      ${form.tratamientos.length < MAX_TRT ? `<button type="button" class="btn btn-ghost tf-add" data-add-trt>+ Agregar otro tratamiento</button>` : ""}
    </fieldset>

    <div class="tf-field">
      <label for="tf-reps">Repeticiones (bloques)</label>
      <div class="tf-stepper">
        <button type="button" class="btn btn-secondary" data-reps="-1" aria-label="Una repetición menos">−</button>
        <input id="tf-reps" data-k="repeticiones" type="number" inputmode="numeric" min="${MIN_REPS}" max="${MAX_REPS}" value="${escapeHTML(form.repeticiones)}" ${inv("reps")}>
        <button type="button" class="btn btn-secondary" data-reps="1" aria-label="Una repetición más">+</button>
      </div>
      <p class="tf-help" id="help-reps">Cuántas veces se repite cada tratamiento en el lote. Con 4 o más, el resultado es más seguro.</p>
      ${err("reps")}
    </div>

    <fieldset class="tf-group">
      <legend>Máquina que aplica los tratamientos</legend>
      <p class="tf-help">El ancho de cada franja se calcula con estas máquinas, para que lo puedas hacer sin inventar nada.</p>
      ${form.maquinas.map((m, i) => `
      <div class="tf-mach">
        <div class="tf-field">
          <label for="tf-mach-${i}">Máquina</label>
          <select id="tf-mach-${i}" data-mach="${i}" data-f="nombre">${MAQUINAS.map((n) =>
            `<option value="${n}" ${n === m.nombre ? "selected" : ""}>${n[0].toUpperCase() + n.slice(1)}</option>`).join("")}</select>
        </div>
        <div class="tf-field tf-w">
          <label for="tf-w-${i}">Ancho de trabajo</label>
          <div class="tf-unit"><input id="tf-w-${i}" data-mach="${i}" data-f="ancho" type="text" inputmode="decimal" placeholder="8,4" value="${escapeHTML(m.ancho)}" ${inv(`maq-${i}`)}><span>m</span></div>
        </div>
        <label class="tf-check"><input type="checkbox" data-mach="${i}" data-f="voleo" ${m.voleo ? "checked" : ""}> Al voleo</label>
        ${form.maquinas.length > 1 ? `<button type="button" class="tf-x" data-del-mach="${i}" aria-label="Quitar la máquina ${i + 1}">×</button>` : ""}
        ${err(`maq-${i}`)}
      </div>`).join("")}
      ${form.maquinas.length < MAX_MACH ? `<button type="button" class="btn btn-ghost tf-add" data-add-mach>+ Otra máquina (si los tratamientos usan más de una)</button>` : ""}
    </fieldset>

    <fieldset class="tf-group">
      <legend>Cosecha</legend>
      <div class="tf-field tf-w">
        <label for="tf-cab">Ancho del cabezal de la cosechadora</label>
        <div class="tf-unit"><input id="tf-cab" data-k="cabezal" type="text" inputmode="decimal" placeholder="9,1" value="${escapeHTML(form.cabezal)}" ${inv("cabezal")}><span>m</span></div>
        ${err("cabezal")}
      </div>
      <div class="tf-radios" role="radiogroup" aria-labelledby="tf-cos-l">
        <p id="tf-cos-l" class="tf-label">¿Cómo vas a medir el rinde?</p>
        <label><input type="radio" name="tf-cosecha" value="monitor" ${form.cosecha === "monitor" ? "checked" : ""}> Monitor de rinde con GPS</label>
        <label><input type="radio" name="tf-cosecha" value="balanza" ${form.cosecha === "balanza" ? "checked" : ""}> Pesando cada franja (tolva o balanza)</label>
        <label><input type="radio" name="tf-cosecha" value="no" ${form.cosecha === "no" ? "checked" : ""}> Todavía no sé</label>
      </div>
      ${err("cosecha")}
    </fieldset>

    <details class="tf-more">
      <summary>Ponerle un nombre al ensayo (opcional)</summary>
      <div class="tf-field">
        <label for="tf-nombre">Nombre</label>
        <input id="tf-nombre" data-k="nombre" type="text" maxlength="80" placeholder="${escapeHTML(`${tipo.label} en ${form.cultivo}`)}" value="${escapeHTML(form.nombre)}">
      </div>
    </details>
  </div>`;

  const rerender = (focusSel) => {
    renderForm(box, form, onChange);
    if (focusSel) box.querySelector(focusSel)?.focus();
    onChange(form, validateForm(form));
  };
  const touch = (k) => { form.touched[k] = true; };
  const refresh = () => { refreshErrors(box, form); onChange(form, validateForm(form)); };

  box.querySelectorAll("[data-k]").forEach((el) => {
    const k = el.dataset.k;
    el.addEventListener("input", () => { form[k] = el.value; refresh(); });
    el.addEventListener("change", () => {
      form[k] = el.value;
      if (k === "tipo") {
        const t = TIPOS[el.value];
        if (form.maquinas.length === 1) form.maquinas[0].nombre = t.maquina;
        return rerender("#tf-tipo");
      }
      if (k === "repeticiones") touch("reps");
      if (k === "cabezal") touch("cabezal");
      if (k === "cultivo") box.querySelector("#tf-nombre")?.setAttribute("placeholder", `${TIPOS[form.tipo].label} en ${form.cultivo}`);
      refresh();
    });
  });
  box.querySelectorAll("[data-trt]").forEach((el) => {
    const i = Number(el.dataset.trt);
    el.addEventListener("input", () => { form.tratamientos[i] = el.value; refresh(); });
    el.addEventListener("change", () => { touch(`trt-${i}`); form.tratamientos.forEach((_, j) => form.tratamientos[j].trim() && touch(`trt-${j}`)); refresh(); });
  });
  box.querySelectorAll("input[name=tf-testigo]").forEach((el) => el.addEventListener("change", () => {
    form.testigo = Number(el.value); touch("testigo"); refresh();
  }));
  box.querySelectorAll("input[name=tf-cosecha]").forEach((el) => el.addEventListener("change", () => {
    form.cosecha = el.value; touch("cosecha"); refresh();
  }));
  box.querySelectorAll("[data-mach]").forEach((el) => {
    const i = Number(el.dataset.mach), f = el.dataset.f;
    const read = () => { form.maquinas[i][f] = el.type === "checkbox" ? el.checked : el.value; };
    el.addEventListener("input", () => { read(); refresh(); });
    el.addEventListener("change", () => { read(); if (f === "ancho") touch(`maq-${i}`); refresh(); });
  });
  box.querySelector("[data-add-trt]")?.addEventListener("click", () => {
    form.tratamientos.push(""); rerender(`#tf-trt-${form.tratamientos.length - 1}`);
  });
  box.querySelectorAll("[data-del-trt]").forEach((b) => b.addEventListener("click", () => {
    const i = Number(b.dataset.delTrt);
    form.tratamientos.splice(i, 1);
    if (form.testigo === i) form.testigo = 0; else if (form.testigo > i) form.testigo -= 1;
    form.touched = {};
    rerender(`#tf-trt-${Math.min(i, form.tratamientos.length - 1)}`);
  }));
  box.querySelector("[data-add-mach]")?.addEventListener("click", () => {
    form.maquinas.push({ nombre: "pulverizadora", ancho: "", voleo: false }); rerender(`#tf-mach-${form.maquinas.length - 1}`);
  });
  box.querySelectorAll("[data-del-mach]").forEach((b) => b.addEventListener("click", () => {
    form.maquinas.splice(Number(b.dataset.delMach), 1); rerender("#tf-mach-0");
  }));
  box.querySelectorAll("[data-reps]").forEach((b) => b.addEventListener("click", () => {
    const n = Math.min(MAX_REPS, Math.max(MIN_REPS, (num(form.repeticiones) ?? 4) + Number(b.dataset.reps)));
    form.repeticiones = String(n); box.querySelector("#tf-reps").value = n; touch("reps"); refresh();
  }));
}

// Actualiza los mensajes de error en su lugar, sin redibujar (así no se pierde el foco ni el clic).
function refreshErrors(box, form) {
  const errors = validateForm(form);
  const on = (k) => Boolean(errors[k] && (form.showAll || form.touched[k]));
  box.querySelectorAll("[data-err]").forEach((p) => {
    const k = p.dataset.err;
    p.hidden = !on(k);
    p.textContent = on(k) ? errors[k] : "";
  });
  box.querySelectorAll("[data-inv]").forEach((el) => {
    const k = el.dataset.inv;
    if (on(k)) { el.setAttribute("aria-invalid", "true"); el.setAttribute("aria-describedby", `err-${k}`); }
    else { el.removeAttribute("aria-invalid"); el.setAttribute("aria-describedby", k === "reps" ? "help-reps" : ""); }
  });
}

// Muestra todos los errores (al tocar "Generar diseño" con algo incompleto) y enfoca el primero.
export function revealErrors(box, form, onChange) {
  form.showAll = true;
  renderForm(box, form, onChange);
  const first = box.querySelector('[aria-invalid="true"], .field-err');
  (first?.matches("input,select") ? first : first?.closest(".tf-field,.tf-group")?.querySelector("input,select"))?.focus();
}
