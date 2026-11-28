"""Terrain from GEM-15 bare-earth DTM: slope, depression depth (priority-flood fill), D8 flow accumulation,
and vertical check against GEDI spaceborne lidar footprints and FABDEM."""
import heapq
import json
import sys
from pathlib import Path

import ee
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import requests
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject, transform_geom
from shapely.geometry import mapping

sys.path.insert(0, str(Path(__file__).parent))
from field_io import gee_project, read_kmz_polygon  # noqa: E402

GEM15 = "projects/climate-and-sustainability/assets/gem-15_v1"
SCALE = 15
PONDING_MIN_DEPTH_M = 0.10


def download(image, region, path, scale=SCALE):
    url = image.getDownloadURL({"region": region, "scale": scale, "format": "GEO_TIFF", "crs": "EPSG:32720"})
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    path.write_bytes(r.content)


def priority_flood(dem):
    """Fill depressions so every cell can drain to the grid edge (Barnes et al. 2014)."""
    h, w = dem.shape
    filled = dem.copy()
    seen = np.zeros_like(dem, dtype=bool)
    heap = []
    for r in range(h):
        for c in (0, w - 1):
            heapq.heappush(heap, (filled[r, c], r, c))
            seen[r, c] = True
    for c in range(w):
        for r in (0, h - 1):
            if not seen[r, c]:
                heapq.heappush(heap, (filled[r, c], r, c))
                seen[r, c] = True
    while heap:
        z, r, c = heapq.heappop(heap)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                rr, cc = r + dr, c + dc
                if (dr or dc) and 0 <= rr < h and 0 <= cc < w and not seen[rr, cc]:
                    seen[rr, cc] = True
                    filled[rr, cc] = max(filled[rr, cc], z)
                    heapq.heappush(heap, (filled[rr, cc], rr, cc))
    return filled


def d8_accumulation(filled, cell_m):
    """Each cell drains to its steepest lower neighbour; flats get a tiny gradient from the fill order."""
    h, w = filled.shape
    z = filled + np.random.default_rng(0).uniform(0, 1e-4, filled.shape)
    acc = np.ones_like(z)
    order = np.argsort(z, axis=None)[::-1]
    for idx in order:
        r, c = divmod(idx, w)
        best, target = 0.0, None
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                rr, cc = r + dr, c + dc
                if (dr or dc) and 0 <= rr < h and 0 <= cc < w:
                    slope = (z[r, c] - z[rr, cc]) / (cell_m * (1.414 if dr and dc else 1))
                    if slope > best:
                        best, target = slope, (rr, cc)
        if target:
            acc[target] += acc[r, c]
    return acc * cell_m * cell_m / 1e4


def main():
    kmz, d = Path(sys.argv[1]), Path(sys.argv[2])
    ee.Initialize(project=gee_project())
    field = read_kmz_polygon(kmz)
    region = ee.Geometry(mapping(field.buffer(0.004)))
    gem = ee.ImageCollection(GEM15).filterBounds(region).mosaic()
    print("Bandas GEM-15:", gem.bandNames().getInfo())
    download(gem.select(["dtm", "dsm"]).toFloat(), region, d / "gem15_dtm_dsm.tif")

    with rasterio.open(d / "gem15_dtm_dsm.tif") as s:
        dtm, dsm = s.read(1).astype("float64"), s.read(2).astype("float64")
        prof = s.profile.copy()
        cell = s.res[0]
    inside = ~geometry_mask([transform_geom("EPSG:4326", prof["crs"], mapping(field))], dtm.shape, prof["transform"])

    gy, gx = np.gradient(dtm, cell, cell)
    slope = np.hypot(gx, gy) * 100
    filled = priority_flood(dtm)
    depth = filled - dtm
    acc = d8_accumulation(filled, cell)

    with rasterio.open(d / "fabdem_y_pendiente.tif") as s:
        fab = np.full(dtm.shape, np.nan, dtype="float32")
        reproject(rasterio.band(s, 1), fab, dst_transform=prof["transform"], dst_crs=prof["crs"], resampling=Resampling.bilinear)

    print(f"GEM-15 dtm en el lote: {np.nanmin(dtm[inside]):.2f}-{np.nanmax(dtm[inside]):.2f} m "
          f"(rango {np.ptp(dtm[inside]):.2f} m); pendiente media {slope[inside].mean():.2f}%, p95 {np.percentile(slope[inside], 95):.2f}%")
    print(f"dsm - dtm (vegetación/estructuras) p99 en el lote: {np.percentile((dsm - dtm)[inside], 99):.1f} m")
    ponding = inside & (depth >= PONDING_MIN_DEPTH_M)
    print(f"Bajos sin salida (>= {PONDING_MIN_DEPTH_M * 100:.0f} cm de profundidad de encharcamiento): {ponding.sum() * cell * cell / 1e4:.1f} ha, "
          f"profundidad máx {depth[inside].max():.2f} m")
    print(f"Área que escurre hacia el punto más cargado del lote: {acc[inside].max():.0f} ha")

    gedi = (ee.ImageCollection("LARSE/GEDI/GEDI02_A_002_MONTHLY").filterBounds(region)
            .map(lambda i: i.select("elev_lowestmode").updateMask(i.select("quality_flag").eq(1).And(i.select("degrade_flag").eq(0))))
            .mosaic())
    pts = gedi.sample(region=ee.Geometry(mapping(field)), scale=25, geometries=True).getInfo()["features"]
    rows, cols = [], []
    gz = []
    for f in pts:
        lon, lat = f["geometry"]["coordinates"]
        x, y = rasterio.warp.transform("EPSG:4326", prof["crs"], [lon], [lat])
        r, c = rasterio.transform.rowcol(prof["transform"], x[0], y[0])
        if 0 <= r < dtm.shape[0] and 0 <= c < dtm.shape[1]:
            rows.append(r)
            cols.append(c)
            gz.append(f["properties"]["elev_lowestmode"])
    gz = np.array(gz)
    for name, dem in [("GEM-15", dtm), ("FABDEM", fab)]:
        dz = gz - dem[rows, cols]
        # GEDI is ellipsoidal (WGS84); the geoid offset is constant over a field, so compare after removing the median
        rel = dz - np.median(dz)
        print(f"{name} vs GEDI ({len(gz)} huellas): desvío relativo {np.std(rel):.2f} m, correlación {np.corrcoef(gz, dem[rows, cols])[0, 1]:.2f}")

    out = {"pendiente_pct": slope, "prof_encharcamiento_m": depth, "acumulacion_ha": acc}
    p = prof.copy()
    p.update(count=3, dtype="float32", nodata=np.nan, compress="deflate")
    with rasterio.open(d / "relieve_gem15.tif", "w", **p) as dst:
        for i, (k, a) in enumerate(out.items(), start=1):
            dst.write(np.where(inside, a, np.nan).astype("float32"), i)
            dst.set_band_description(i, k)

    fig, ax = plt.subplots(1, 4, figsize=(18, 6))
    panels = [(dtm, "GEM-15 altura sin vegetación (m)", "terrain", None, None),
              (slope, "Pendiente (%)", "magma", 0, 0.6),
              (depth, "Profundidad de bajos sin salida (m)", "Blues", 0, 0.3),
              (np.log10(acc), "Escurrimiento acumulado (log10 ha)", "viridis", None, None)]
    for a, (arr, t, cm, vmin, vmax) in zip(ax, panels):
        im = a.imshow(np.where(inside, arr, np.nan), cmap=cm, vmin=vmin, vmax=vmax)
        a.set_title(t, fontsize=10)
        a.axis("off")
        fig.colorbar(im, ax=a, shrink=0.6)
    fig.tight_layout()
    fig.savefig(d / "relieve_gem15.png", dpi=100)


if __name__ == "__main__":
    main()
