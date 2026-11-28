"""Demo del motor en la terminal: el método encuentra el efecto real; una franja suelta no.

Uso: .venv/Scripts/python -m backend.demo
"""
import sys

from backend.analyze import contrasts, single_strip_pairs, strip_means
from backend.clean import clean
from backend.design import strip_layout
from backend.simulate import simulate

TREATMENTS = ["Testigo", "N medio", "N alto"]
EFFECTS = {"Testigo": 0, "N medio": 350, "N alto": 600}
SEED = 1


def kg(v):
    """+1.033 al estilo argentino (punto de miles)."""
    return f"{v:+,.0f}".replace(",", ".")


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows rompe los acentos si no
    design = strip_layout(TREATMENTS, reps=4, strip_width_m=10.5, length_m=400, seed=SEED)
    kept, counts = clean(simulate(design, EFFECTS, seed=SEED), design)
    means = strip_means(kept)
    removed = counts["total"] - counts["limpios"]
    print(f"Lote sintético: 3 tratamientos x 4 bloques, {counts['total']} puntos de monitor, "
          f"{removed} eliminados en la limpieza.\n")
    print(f"{'Tratamiento':12} {'Efecto real':>12} {'Estimado (IC 95%)':>28}")
    for trt, c in contrasts(means, "Testigo").items():
        print(f"{trt:12} {kg(EFFECTS[trt]):>12} "
              f"{kg(c['estimate']):>10} (de {kg(c['ci_low'])} a {kg(c['ci_high'])})")
    pairs = single_strip_pairs(means, "Testigo", "N alto")
    print(f"\nSin bloques, comparando una franja de N alto contra una de testigo: "
          f"de {len(pairs)} comparaciones posibles, el resultado va de "
          f"{kg(pairs.min())} a {kg(pairs.max())} kg/ha (real: +600).")


if __name__ == "__main__":
    main()
