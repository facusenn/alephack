"""Diseño DBCA. Por ahora solo la disposición de franjas en coordenadas locales (metros);
ubicación en el lote, ancho común de máquinas y validaciones llegan en T3."""
import numpy as np


def strip_layout(treatments, reps, strip_width_m, length_m, seed):
    """Bloques = grupos de franjas vecinas; orden aleatorio dentro de cada bloque.

    Devuelve dict con franjas en coordenadas locales: x crece a lo ancho (entre franjas),
    y a lo largo (dirección de trabajo), de 0 a length_m.
    """
    rng = np.random.default_rng(seed)
    strips = []
    for b in range(reps):
        for t in rng.permutation(treatments):
            i = len(strips)
            strips.append({"strip_id": i, "block": b + 1, "treatment": str(t),
                           "x0": i * strip_width_m, "x1": (i + 1) * strip_width_m})
    return {"strips": strips, "length_m": length_m, "strip_width_m": strip_width_m,
            "treatments": list(treatments), "reps": reps, "seed": seed}
