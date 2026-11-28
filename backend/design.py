"""Disposición de franjas para el simulador y el análisis.

El diseño del ensayo lo hace `backend/engine/trial_design.py` (motor de Lucas: zonas, exclusiones,
bloques con score, aleatorización balanceada). Acá solo se pasan sus franjas a coordenadas locales:
x crece a lo ancho (entre franjas) e y a lo largo (dirección de trabajo), con y = 0 al inicio
del tramo útil de cada franja.
"""
import numpy as np
from pyproj import CRS, Transformer
from pyproj.aoi import AreaOfInterest
from pyproj.database import query_utm_crs_info
from shapely import affinity
from shapely.geometry import shape


def strip_layout(treatments, reps, strip_width_m, length_m, seed):
    """Layout sintético de franjas vecinas (tests y demo sin lote real)."""
    rng = np.random.default_rng(seed)
    strips = []
    for b in range(reps):
        for t in rng.permutation(treatments):
            i = len(strips)
            strips.append({"strip_id": i, "block": b + 1, "treatment": str(t),
                           "x0": i * strip_width_m, "x1": (i + 1) * strip_width_m,
                           "length_m": length_m})
    return {"strips": strips, "length_m": length_m, "strip_width_m": strip_width_m,
            "treatments": list(treatments), "reps": reps, "seed": seed}


def _utm(geom_ll):
    c = geom_ll.centroid
    info = query_utm_crs_info(datum_name="WGS 84", area_of_interest=AreaOfInterest(c.x, c.y, c.x, c.y))[0]
    return Transformer.from_crs(4326, CRS.from_epsg(int(info.code)), always_xy=True)


def _long_axis_deg(poly):
    """Dirección del lado largo de una franja, en grados desde el este."""
    (x0, y0), (x1, y1), (x2, y2) = list(poly.minimum_rotated_rectangle.exterior.coords)[:3]
    a, b = (x1 - x0, y1 - y0), (x2 - x1, y2 - y1)
    v = a if np.hypot(*a) >= np.hypot(*b) else b
    return float(np.degrees(np.arctan2(v[1], v[0])))


def local_from_franjas(franjas, treatments):
    """franjas: FeatureCollection del motor (EPSG:4326, propiedades bloque/franja/tratamiento).
    La dirección sale de la geometría: la orientación de la propuesta viene redondeada a 0,1°,
    y en franjas de 700 m eso ensancha la caja casi un metro."""
    feats = franjas["features"]
    to_utm = _utm(shape(feats[0]["geometry"]))
    utm = []
    for f in feats:
        xs, ys = to_utm.transform(*map(list, zip(*shape(f["geometry"]).exterior.coords)))
        utm.append(shape({"type": "Polygon", "coordinates": [list(zip(xs, ys))]}))
    rot = 90 - _long_axis_deg(utm[0])  # deja las franjas a lo largo del eje y
    polys = [affinity.rotate(p, rot, origin=(0, 0)) for p in utm]
    x_min = min(p.bounds[0] for p in polys)
    strips = []
    for i, (f, p) in enumerate(zip(feats, polys)):
        x0, y0, x1, y1 = p.bounds
        props = f["properties"]
        strips.append({"strip_id": i, "block": props["bloque"], "treatment": props["tratamiento"],
                       "x0": x0 - x_min, "x1": x1 - x_min, "length_m": y1 - y0})
    widths = [s["x1"] - s["x0"] for s in strips]
    return {"strips": strips, "length_m": max(s["length_m"] for s in strips),
            "strip_width_m": float(np.median(widths)), "treatments": list(treatments),
            "reps": len({s["block"] for s in strips}), "seed": None}
