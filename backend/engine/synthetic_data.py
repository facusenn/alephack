"""SYNTHETIC test data only: a yield monitor CSV and a filled soil template with deliberate errors."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from openpyxl import load_workbook
from pyproj import Transformer
from shapely.geometry import Point
from shapely.ops import transform

sys.path.insert(0, str(Path(__file__).parent))
from field_io import read_kmz_polygon  # noqa: E402
from soil_analysis import make_template  # noqa: E402

rng = np.random.default_rng(7)
kmz, d = Path(sys.argv[1]), Path(sys.argv[2])
with rasterio.open(d / "capas_zonificacion.tif") as s:
    names = list(s.descriptions)
    z_dry = s.read(names.index("z_secos") + 1)
    prof = s.profile.copy()
to_utm = Transformer.from_crs("EPSG:4326", prof["crs"], always_xy=True).transform
to_wgs = Transformer.from_crs(prof["crs"], "EPSG:4326", always_xy=True).transform
field_u = transform(to_utm, read_kmz_polygon(kmz))
minx, miny, maxx, maxy = field_u.bounds


def z_at(x, y):
    r, c = rasterio.transform.rowcol(prof["transform"], x, y)
    r, c = np.clip(r, 0, prof["height"] - 1), np.clip(c, 0, prof["width"] - 1)
    return np.nan_to_num(z_dry[r, c])


# Yield: N-S passes every 9.1 m, one point every 3 m, soybean 2022/23 dry year
xs, ys = np.meshgrid(np.arange(minx, maxx, 9.1), np.arange(miny, maxy, 3.0))
xs, ys = xs.ravel(), ys.ravel()
inside = np.array([field_u.contains(Point(a, b)) for a, b in zip(xs, ys)])
xs, ys = xs[inside], ys[inside]
n = len(xs)
yld = 1800 + 600 * z_at(xs, ys) + rng.normal(0, 250, n)
speed = rng.normal(6.5, 0.3, n)
moist = rng.normal(13.0, 0.4, n)
spikes = rng.choice(n, n // 200, replace=False)
yld[spikes] *= 4
zeros = rng.choice(n, n // 150, replace=False)
yld[zeros] = 0
slow = rng.choice(n, n // 100, replace=False)
speed[slow] = 2.0
wet = rng.choice(n, n // 120, replace=False)
moist[wet] += 4
lon, lat = to_wgs(xs, ys)
ydir = d / "rindes_csv_SINTETICO"
ydir.mkdir(exist_ok=True)
pd.DataFrame({"latitud": lat, "longitud": lon, "rinde_kg_ha": yld.round(0), "humedad_pct": moist.round(1),
              "velocidad_kmh": speed.round(2), "campania": 2022}).to_csv(ydir / "soja_2022_SINTETICO.csv", index=False)
print(f"Rinde sintético: {n} puntos")

# Soil: 12 samples on a coarse grid, P Bray lower where historic NDVI is lower
tpl = d / "analisis_suelo_SINTETICO.xlsx"
make_template(tpl)
wb = load_workbook(tpl)
ws = wb["Muestras"]
gx, gy = np.meshgrid(np.linspace(minx + 120, maxx - 120, 3), np.linspace(miny + 150, maxy - 150, 4))
row = 3
for i, (x, y) in enumerate(zip(gx.ravel(), gy.ravel()), start=1):
    if not field_u.contains(Point(x, y)):
        continue
    lo, la = to_wgs(x, y)
    zz = float(z_at(np.array([x]), np.array([y]))[0])
    vals = [f"M{i:02d}", round(la, 6), round(lo, 6), 0, 20, "2026-05-10", "Lab Demo",
            round(2.6 + 0.3 * zz + rng.normal(0, 0.15), 2), round(max(4, 14 + 5 * zz + rng.normal(0, 2)), 1),
            round(6.4 + rng.normal(0, 0.2), 2), round(12 + rng.normal(0, 3), 1), round(7 + rng.normal(0, 1.5), 1),
            round(0.9 + rng.normal(0, 0.2), 2)]
    for j, v in enumerate(vals, start=1):
        ws.cell(row, j, v)
    row += 1
errors = [["M90", None, None, 0, 20, "2026-05-10", "Lab Demo", 2.5, 12],
          ["M91", -32.60, -62.30, 0, 20, "2026-05-10", "Lab Demo", 2.5, 12],
          ["M92", -62.1390, -32.6990, 0, 20, "2026-05-10", "Lab Demo", 2.7, 15, 14.5]]
for e in errors:
    for j, v in enumerate(e, start=1):
        ws.cell(row, j, v)
    row += 1
wb.save(tpl)
print(f"Suelo sintético: {row - 3} filas (3 con errores a propósito) -> {tpl.name}")
