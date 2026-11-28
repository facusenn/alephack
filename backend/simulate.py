"""Lote sintético con efecto verdadero conocido (decisión D7: gradiente por posición).

El rinde varía suave con la posición a lo ancho del lote (loma -> bajo) y cada franja tiene
un efecto aleatorio propio; así el gradiente no depende del diseño y los IC salen realistas.
"""
import numpy as np
import pandas as pd

from backend import config as C


def _gradient(x, width_m):
    u = x / width_m
    return C.GRADIENT_KG_HA * u + 150 * np.sin(2 * np.pi * u)


def simulate(design, effects, seed):
    """Puntos crudos de monitor. effects = {tratamiento: kg/ha sobre el testigo}.

    Cada franja se cosecha en una pasada centrada, en serpentina; incluye cabeceras,
    retraso de flujo, puntos lentos y outliers. La columna `injected` marca lo inyectado
    (solo para tests; no la usa la limpieza).
    """
    rng = np.random.default_rng(seed)
    width = max(s["x1"] for s in design["strips"])
    step = C.HARVEST_SPEED_KMH / 3.6 * C.LOG_INTERVAL_S
    rows = []
    for s in design["strips"]:
        L = s.get("length_m", design["length_m"])  # cada bloque puede tener su propio tramo útil
        x = (s["x0"] + s["x1"]) / 2
        base = (C.BASE_YIELD_KG_HA + effects.get(s["treatment"], 0) + _gradient(x, width)
                + rng.normal(0, C.STRIP_EFFECT_SD))
        ys = np.arange(-C.HEADLAND_M, L + C.HEADLAND_M, step)
        if s["strip_id"] % 2:  # serpentina
            ys = ys[::-1]
        for k, y in enumerate(ys):
            d = k * step
            val = base + rng.normal(0, C.POINT_NOISE_SD)
            speed = C.HARVEST_SPEED_KMH + rng.normal(0, 0.2)
            injected = "headland" if (y < 0 or y > L) else "ok"
            if d < C.FLOW_DELAY_M:
                val *= d / C.FLOW_DELAY_M  # el flujo tarda en llenar el sensor
                injected = injected if injected != "ok" else "flow_delay"
            u = rng.random()
            if injected == "ok" and u < C.OUTLIER_SHARE:
                val = 0.0 if rng.random() < 0.5 else val * 3
                injected = "outlier"
            elif injected == "ok" and u < C.OUTLIER_SHARE + C.SLOW_SHARE:
                speed = rng.uniform(0.5, C.MIN_SPEED_KMH - 0.1)
                val *= rng.uniform(0.3, 1.8)
                injected = "slow"
            rows.append((x, y, s["strip_id"], s["block"], s["treatment"], s["strip_id"],
                         d, speed, val, injected))
    return pd.DataFrame(rows, columns=C.POINT_COLUMNS + ["injected"])
