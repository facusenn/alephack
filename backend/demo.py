"""Demo del motor en la terminal: el método encuentra el efecto real; una franja suelta no.

Usa un ensayo diseñado por el motor de Lucas sobre el lote demo (Córdoba, 92 ha) y le simula
la cosecha con efectos conocidos. Uso: .venv/Scripts/python -m backend.demo [ensayo]
"""
import json
import sys
from pathlib import Path

from backend.analyze import contrasts, single_strip_pairs, strip_means
from backend.clean import clean
from backend.design import local_from_franjas
from backend.simulate import crop_of, demo_effects, simulate
from backend.validate import control_of

EXAMPLES = Path(__file__).parents[1] / "data/sample/ensayos_ejemplo"
SEED = 1


def kg(v):
    """+1.033 al estilo argentino (punto de miles)."""
    return f"{v:+,.0f}".replace(",", ".")


def main(case="maiz_hibridos"):
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows rompe los acentos si no
    folder = EXAMPLES / case
    esc = json.loads((folder / "escenario.json").read_text(encoding="utf-8"))
    franjas = json.loads((folder / "franjas.geojson").read_text(encoding="utf-8"))
    control = control_of(esc)
    others = [t for t in esc["tratamientos"] if t != control]
    crop = crop_of(esc)
    effects = demo_effects(esc["tratamientos"], control, crop, esc.get("efectos_demo"))

    design = local_from_franjas(franjas, esc["tratamientos"])
    kept, counts = clean(simulate(design, effects, seed=SEED, crop=crop), design)
    means = strip_means(kept)
    print(f"{esc['nombre']} en el lote demo: {len(design['strips'])} franjas de "
          f"{design['strip_width_m']:.1f} m en {design['reps']} bloques.")
    print(f"Cosecha simulada: {counts['total']} puntos de monitor, "
          f"{counts['total'] - counts['limpios']} eliminados en la limpieza.\n")
    print(f"{'Tratamiento':22} {'Efecto real':>11}   Estimado (IC 95%)")
    for trt, c in contrasts(means, control).items():
        print(f"{trt:22} {kg(effects[trt]):>11}   {kg(c['estimate'])} "
              f"(de {kg(c['ci_low'])} a {kg(c['ci_high'])})")
    best = others[-1]
    pairs = single_strip_pairs(means, control, best)
    print(f"\nSin bloques, comparando una franja de {best} contra una de {control}: "
          f"de {len(pairs)} comparaciones posibles, el resultado va de "
          f"{kg(pairs.min())} a {kg(pairs.max())} kg/ha (real: {kg(effects[best])}).")


if __name__ == "__main__":
    main(*sys.argv[1:2])
