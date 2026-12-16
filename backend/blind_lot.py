"""Lote marcado por el productor sin capas precalculadas: arma capas parejas para que el motor
pueda diseñar "a ciegas" (doc §6.3: sin ambientación es una advertencia, no un bloqueo).

Todas las celdas del lote valen lo mismo (sin variabilidad conocida, sin exclusiones, relieve plano),
así que el motor ubica los bloques solo por geometría: cabeceras, largo de franja y ancho de máquina.
Las capas se cachean por forma del lote en una carpeta temporal.
"""
import hashlib
import json
import math
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Geod, Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry import mapping, shape  # noqa: F401 (mapping lo usa lot_layers)
from shapely.ops import transform as shp_transform

CACHE = Path(tempfile.gettempdir()) / "demeter_lotes_propios"
PIXEL_M = 10.0
MARGIN_M = 60.0
MIN_HA = 2.0
MAX_HA = 3000.0
MAX_VERTICES = 2000
BANDS = ["z_medio", "z_desvio", "z_secos", "altura", "exclusion", "manejo", "zona", "dentro"]
# Valores parejos: desvío bajo y zona "media" (ZONE_NAMES[1]) en todo el lote
FLAT = {"z_medio": 0.0, "z_desvio": 0.3, "z_secos": 0.0, "altura": 100.0,
        "exclusion": 0.0, "manejo": 0.0, "zona": 1.0, "dentro": 1.0}

BLIND_WARNING = {
    "nivel": "advierte", "codigo": "diseno-a-ciegas",
    "mensaje": "Diseño a ciegas: todavía no tenemos imágenes satelitales ni relieve calculados para tu lote, "
               "así que los bloques se ubicaron sin saber dónde es más parejo. Si conocés lomas, bajos o "
               "manchones, ubicá cada bloque dentro de un mismo ambiente.",
}


class LotError(ValueError):
    """Contorno inválido; el mensaje se muestra al productor."""


def polygon_from_geojson(gj):
    """Primer Polygon/MultiPolygon de un GeoJSON (FeatureCollection, Feature o geometría)."""
    if not isinstance(gj, dict):
        raise LotError("El contorno del lote tiene que ser un GeoJSON.")
    if gj.get("type") == "FeatureCollection":
        feats = gj.get("features") or []
        geoms = [f.get("geometry") for f in feats if isinstance(f, dict)]
    elif gj.get("type") == "Feature":
        geoms = [gj.get("geometry")]
    else:
        geoms = [gj]
    geoms = [g for g in geoms if isinstance(g, dict) and g.get("type") in ("Polygon", "MultiPolygon")]
    if not geoms:
        raise LotError("El contorno del lote no tiene ningún polígono.")
    try:
        geom = shape(geoms[0])
    except Exception as err:  # noqa: BLE001 - shapely da errores variados con GeoJSON roto
        raise LotError("El contorno del lote no es un polígono válido.") from err
    if geom.geom_type == "MultiPolygon":
        geom = max(geom.geoms, key=lambda p: p.area)
    if len(geom.exterior.coords) > MAX_VERTICES:
        raise LotError(f"El contorno tiene demasiados puntos (máximo {MAX_VERTICES}).")
    minx, miny, maxx, maxy = geom.bounds
    if not (-180 <= minx <= maxx <= 180 and -90 <= miny <= maxy <= 90):
        raise LotError("Las coordenadas del lote no son latitud/longitud (EPSG:4326).")
    if not geom.is_valid:
        geom = geom.buffer(0)
        if geom.geom_type == "MultiPolygon":
            geom = max(geom.geoms, key=lambda p: p.area)
    ha = abs(Geod(ellps="WGS84").geometry_area_perimeter(geom)[0]) / 1e4
    if ha < MIN_HA:
        raise LotError(f"El lote mide {ha:.1f} ha: es muy chico para un ensayo en franjas (mínimo {MIN_HA:.0f} ha).")
    if ha > MAX_HA:
        raise LotError(f"El lote mide {ha:,.0f} ha; el máximo es {MAX_HA:,.0f} ha. Marcá un solo lote.".replace(",", "."))
    return geom


def utm_epsg(lon, lat):
    zone = int(math.floor((lon + 180) / 6)) + 1
    return (32700 if lat < 0 else 32600) + zone


def lot_key(geom):
    """Id estable de un lote por su forma (redondeada a ~1 cm, para que no cambie por decimales)."""
    rounded = [[round(x, 7), round(y, 7)] for x, y in geom.exterior.coords]
    return hashlib.sha1(json.dumps(rounded).encode()).hexdigest()[:16]


def prepare(contorno):
    """Devuelve (carpeta, archivo_del_contorno, polígono) con capas parejas para el lote."""
    geom = polygon_from_geojson(contorno)
    key = lot_key(geom)
    folder = CACHE / key
    outline = folder / "lote.geojson"
    if (folder / "capas_zonificacion.tif").exists() and (folder / "fabdem_y_pendiente.tif").exists():
        return folder, outline, geom
    folder.mkdir(parents=True, exist_ok=True)
    outline.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": mapping(geom)}]}), encoding="utf-8")

    c = geom.centroid
    crs = f"EPSG:{utm_epsg(c.x, c.y)}"
    to_utm = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    geom_u = shp_transform(to_utm, geom)
    minx, miny, maxx, maxy = geom_u.bounds
    x0 = math.floor((minx - MARGIN_M) / PIXEL_M) * PIXEL_M
    y1 = math.ceil((maxy + MARGIN_M) / PIXEL_M) * PIXEL_M
    w = int(math.ceil((maxx + MARGIN_M - x0) / PIXEL_M))
    h = int(math.ceil((y1 - (miny - MARGIN_M)) / PIXEL_M))
    tr = from_origin(x0, y1, PIXEL_M, PIXEL_M)
    inside = rasterize([(geom_u, 1)], out_shape=(h, w), transform=tr, fill=0, all_touched=True).astype(bool)
    profile = {"driver": "GTiff", "dtype": "float32", "nodata": np.nan, "width": w, "height": h,
               "count": len(BANDS), "crs": crs, "transform": tr, "compress": "deflate"}
    with rasterio.open(folder / "capas_zonificacion.tif", "w", **profile) as dst:
        for i, band in enumerate(BANDS, 1):
            dst.write(np.where(inside, FLAT[band], np.nan).astype("float32"), i)
            dst.set_band_description(i, band)

    # Relieve plano (mismo formato que FABDEM: EPSG:4326, ~30 m) para que no aparezcan bajos
    lon0, lat0, lon1, lat1 = geom.buffer(0.003).bounds
    step = 0.00027
    dw, dh = int(math.ceil((lon1 - lon0) / step)), int(math.ceil((lat1 - lat0) / step))
    dem_profile = {"driver": "GTiff", "dtype": "float32", "nodata": -np.inf, "width": dw, "height": dh,
                   "count": 2, "crs": "EPSG:4326", "transform": from_origin(lon0, lat1, step, step)}
    with rasterio.open(folder / "fabdem_y_pendiente.tif", "w", **dem_profile) as dst:
        dst.write(np.full((dh, dw), 100.0, "float32"), 1)
        dst.write(np.zeros((dh, dw), "float32"), 2)
    return folder, outline, geom


def adjust_limitations(propuesta):
    """Saca los avisos que solo tienen sentido con datos reales y suma el de diseño a ciegas."""
    if not isinstance(propuesta, dict):
        return propuesta
    drop = {"sin-mapas-rinde"}
    lims = [it for it in propuesta.get("limitaciones", []) if it.get("codigo") not in drop]
    propuesta["limitaciones"] = [BLIND_WARNING, *lims]
    propuesta["fuentes_de_datos"] = {"productividad": "sin datos: diseño a ciegas",
                                     "suelo": (propuesta.get("fuentes_de_datos") or {}).get("suelo", "sin análisis cargado")}
    return propuesta
