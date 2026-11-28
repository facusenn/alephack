"""Load yield monitor CSVs, clean them reporting removed points by reason, and grid them as per-campaign z-scores.

CSV columns: latitud, longitud, rinde_kg_ha, humedad_pct, velocidad_kmh, campania (e.g. 2022 for 2022/23).
Usage: yield_maps.py <kmz> <csv_dir> <data_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from scipy import ndimage
from shapely.geometry import Point
from shapely.ops import transform
from shapely.prepared import prep

sys.path.insert(0, str(Path(__file__).parent))
from field_io import read_kmz_polygon  # noqa: E402

CLEAN = {
    "headland_m": 20,            # OFN guide p.34: headlands removed
    "speed_rel_range": (0.7, 1.3),  # OFN guide p.36: consistent speed; relative to median
    "moisture_dev_pts": 2.0,     # OFN guide p.36: moisture changes of 2 points or more
    "global_sd": 3.0,            # product doc says 3 SD; OFN glossary says 2 SD. Pending team decision.
    "local_radius_px": 2,        # 5x5 pixels of 10 m
    "local_mad": 4.0,
    "min_points_px": 2,
}


def clean(df, field_u, to_utm):
    report = {"puntos_iniciales": len(df)}
    x, y = to_utm(df["longitud"].values, df["latitud"].values)
    df = df.assign(x=x, y=y)
    core = prep(field_u.buffer(-CLEAN["headland_m"]))
    keep = np.array([core.contains(Point(a, b)) for a, b in zip(df.x, df.y)])
    report["fuera_de_lote_o_cabecera"] = int((~keep).sum())
    df = df[keep]
    bad = df["rinde_kg_ha"] <= 0
    report["rinde_cero_o_negativo"] = int(bad.sum())
    df = df[~bad]
    if "velocidad_kmh" in df:
        med = df["velocidad_kmh"].median()
        lo, hi = CLEAN["speed_rel_range"]
        bad = (df["velocidad_kmh"] < lo * med) | (df["velocidad_kmh"] > hi * med)
        report["velocidad_anomala"] = int(bad.sum())
        df = df[~bad]
    if "humedad_pct" in df:
        bad = (df["humedad_pct"] - df["humedad_pct"].median()).abs() >= CLEAN["moisture_dev_pts"]
        report["humedad_anomala"] = int(bad.sum())
        df = df[~bad]
    m, s = df["rinde_kg_ha"].mean(), df["rinde_kg_ha"].std()
    bad = (df["rinde_kg_ha"] - m).abs() > CLEAN["global_sd"] * s
    report["outlier_global"] = int(bad.sum())
    df = df[~bad]
    return df, report


def to_grid(df, prof):
    rows, cols = rasterio.transform.rowcol(prof["transform"], df.x.values, df.y.values)
    rows, cols = np.asarray(rows), np.asarray(cols)
    ok = (rows >= 0) & (rows < prof["height"]) & (cols >= 0) & (cols < prof["width"])
    sums = np.zeros((prof["height"], prof["width"]))
    cnt = np.zeros_like(sums)
    np.add.at(sums, (rows[ok], cols[ok]), df.rinde_kg_ha.values[ok])
    np.add.at(cnt, (rows[ok], cols[ok]), 1)
    grid = np.where(cnt >= CLEAN["min_points_px"], sums / np.maximum(cnt, 1), np.nan)
    return grid


def local_outliers(grid):
    r = 2 * CLEAN["local_radius_px"] + 1
    med = ndimage.generic_filter(grid, np.nanmedian, size=r, mode="constant", cval=np.nan)
    mad = ndimage.generic_filter(np.abs(grid - med), np.nanmedian, size=r, mode="constant", cval=np.nan)
    bad = np.abs(grid - med) > CLEAN["local_mad"] * 1.4826 * np.maximum(mad, 1)
    return np.where(bad, np.nan, grid), int(np.nansum(bad))


def main():
    kmz, csv_dir, d = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    with rasterio.open(d / "capas_zonificacion.tif") as s:
        prof = s.profile.copy()
        inside = s.read(list(s.descriptions).index("dentro") + 1) == 1
    to_utm = Transformer.from_crs("EPSG:4326", prof["crs"], always_xy=True).transform
    field_u = transform(to_utm, read_kmz_polygon(kmz))
    out = d / "rindes_z"
    out.mkdir(exist_ok=True)
    reports = {}
    for f in sorted(csv_dir.glob("*.csv")):
        raw = pd.read_csv(f)
        for camp, df in raw.groupby("campania"):
            df, rep = clean(df, field_u, to_utm)
            grid = to_grid(df, prof)
            grid, n_local = local_outliers(grid)
            rep["pixeles_outlier_local"] = n_local
            rep["puntos_finales"] = len(df)
            rep["cobertura_lote"] = round(float(np.isfinite(grid[inside]).mean()), 3)
            rep["rinde_medio_kg_ha"] = round(float(np.nanmean(grid[inside])))
            filled = np.where(np.isfinite(grid), grid, ndimage.generic_filter(grid, np.nanmean, size=3, mode="constant", cval=np.nan))
            z = (filled - np.nanmean(filled[inside])) / np.nanstd(filled[inside])
            z[~inside] = np.nan
            p = prof.copy()
            p.update(count=1, dtype="float32", nodata=np.nan)
            with rasterio.open(out / f"rinde_z_{int(camp)}-{int(camp) + 1}.tif", "w", **p) as dst:
                dst.write(z.astype("float32"), 1)
            reports[f"{int(camp)}/{int(camp) + 1}"] = rep
    (d / "rindes_reporte.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(reports, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
