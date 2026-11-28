"""Limpieza de rindes con conteo por motivo. Ambas reglas de outliers se aplican por franja (OV3)."""
import numpy as np
import shapely

from backend import config as C
from backend.design import absolute_xy

RULES = {
    "iqr": "IQR 1,5 por franja: no se deja arrastrar por ceros y picos extremos. "
           "Contra: no es la regla que cita la guía OFN.",
    "sd2": "±2 desvíos por franja (guía OFN): fácil de explicar. "
           "Contra: los ceros extremos inflan el desvío y puede dejar pasar o sacar de más.",
}


def _outlier_mask(values, rule):
    if rule == "iqr":
        q1, q3 = np.percentile(values, [25, 75])
        k = C.IQR_K * (q3 - q1)
        return (values < q1 - k) | (values > q3 + k)
    if rule == "sd2":
        m, sd = values.mean(), values.std(ddof=1)
        return np.abs(values - m) > C.SD_K * sd
    raise ValueError(f"regla desconocida: {rule}")


def clean(points, design, rule="iqr", excluded=None):
    """Devuelve (puntos limpios, conteos por motivo). total = suma(eliminados) + limpios.

    excluded: zona post-cosecha en el marco rotado (design.zone_to_local); sus puntos salen de
    todos los tratamientos (guía OFN p.35).
    """
    p = points
    counts = {"total": len(p)}
    lengths = {s["strip_id"]: s.get("length_m", design["length_m"]) for s in design["strips"]}

    def in_zone(q):
        if excluded is None or q.empty:
            return np.zeros(len(q), dtype=bool)
        return shapely.contains_xy(excluded, *absolute_xy(design, q))

    # cada filtro mira solo lo que dejó el anterior: un punto se cuenta en un único motivo
    steps = [
        ("no_numerico", lambda q: ~np.isfinite(q["yield_kg_ha"])),
        ("zona_excluida", in_zone),
        ("cabecera", lambda q: (q["y"] < 0) | (q["y"] > q["strip_id"].map(lengths))),
        ("primeros_15m", lambda q: q["dist_in_pass"] < C.FLOW_DELAY_M),
        ("velocidad", lambda q: q["speed_kmh"] < C.MIN_SPEED_KMH),
    ]
    for reason, mask_fn in steps:
        mask = mask_fn(p)
        counts[reason] = int(mask.sum())
        p = p[~mask]
    out = p.groupby("strip_id")["yield_kg_ha"].transform(lambda v: _outlier_mask(v.to_numpy(), rule))
    counts[f"outlier_{rule}"] = int(out.sum())
    p = p[~out.astype(bool)]
    counts["limpios"] = len(p)
    return p, counts
