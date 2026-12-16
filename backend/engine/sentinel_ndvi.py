"""Download Sentinel-2 L2A NDVI and Copernicus DEM slope for a KMZ field from Planetary Computer."""
import sys
from pathlib import Path

import numpy as np
import planetary_computer
import pystac_client
import rasterio
from rasterio.mask import mask
from rasterio.warp import transform_geom
from shapely.geometry import mapping

sys.path.insert(0, str(Path(__file__).parent))
from field_io import current_season_range, read_kmz_polygon  # noqa: E402

# SCL classes kept as valid land pixels: vegetation, bare soil
SCL_VALID = {4, 5}


def clip_asset(href, geom_wgs84, buffer_crs_geom=None):
    with rasterio.open(href) as src:
        geom = transform_geom("EPSG:4326", src.crs, mapping(geom_wgs84))
        data, transform = mask(src, [geom], crop=True, filled=False)
        profile = src.profile.copy()
    profile.update(height=data.shape[1], width=data.shape[2], transform=transform, driver="GTiff")
    return data[0], profile


def write(path, arr, profile, dtype="float32", nodata=np.nan):
    p = profile.copy()
    p.update(dtype=dtype, count=1, nodata=nodata, compress="deflate")
    with rasterio.open(path, "w", **p) as dst:
        dst.write(arr.astype(dtype), 1)


def sentinel_ndvi(catalog, field, out_dir, date_range, max_cloud, max_items):
    items = catalog.search(
        collections=["sentinel-2-l2a"],
        intersects=mapping(field),
        datetime=date_range,
        query={"eo:cloud_cover": {"lt": max_cloud}},
    ).item_collection()
    items = sorted(items, key=lambda i: i.datetime)
    print(f"Sentinel-2: {len(items)} escenas con nubes < {max_cloud}% en {date_range}")
    summary = []
    for item in items[:max_items] if max_items else items:
        red, prof = clip_asset(item.assets["B04"].href, field)
        nir, _ = clip_asset(item.assets["B08"].href, field)
        scl, _ = clip_asset(item.assets["SCL"].href, field)
        # SCL is 20 m, bands are 10 m: upsample SCL by repetition
        if scl.shape != red.shape:
            scl = np.kron(scl.filled(0), np.ones((2, 2), dtype=scl.dtype))[: red.shape[0], : red.shape[1]]
        else:
            scl = scl.filled(0)
        inside = ~np.ma.getmaskarray(red)
        valid = inside & np.isin(scl, list(SCL_VALID))
        # Processing baseline >= 04.00 (Jan 2022+) stores reflectance with a +1000 offset
        offset = 1000 if float(item.properties.get("s2:processing_baseline", "0")) >= 4.0 else 0
        r = red.filled(0).astype("float32") - offset
        n = nir.filled(0).astype("float32") - offset
        with np.errstate(divide="ignore", invalid="ignore"):
            ndvi = (n - r) / (n + r)
        ndvi[~valid] = np.nan
        valid_frac = valid.sum() / max(inside.sum(), 1)
        date = item.datetime.strftime("%Y-%m-%d")
        if valid_frac < 0.9:
            print(f"  {date}: descartada, solo {valid_frac:.0%} de píxeles válidos en el lote")
            continue
        write(out_dir / f"ndvi_{date}.tif", ndvi, prof)
        summary.append((date, float(np.nanmean(ndvi)), float(np.nanstd(ndvi)), valid_frac))
        print(f"  {date}: NDVI medio {np.nanmean(ndvi):.3f} sd {np.nanstd(ndvi):.3f} válidos {valid_frac:.0%}")
    return summary


def dem_slope(catalog, field, out_dir):
    items = list(catalog.search(collections=["cop-dem-glo-30"], intersects=mapping(field)).items())
    print(f"Copernicus DEM: {len(items)} teselas")
    src_href = items[0].assets["data"].href
    buffered = field.buffer(0.003)
    dem, prof = clip_asset(src_href, buffered)
    dem = dem.astype("float32").filled(np.nan)
    lat = field.centroid.y
    # DEM is in geographic degrees: convert pixel size to metres
    dx = abs(prof["transform"].a) * 111320 * np.cos(np.radians(lat))
    dy = abs(prof["transform"].e) * 110540
    gy, gx = np.gradient(dem, dy, dx)
    slope_pct = np.hypot(gx, gy) * 100
    write(out_dir / "dem_copernicus30.tif", dem, prof)
    write(out_dir / "pendiente_pct.tif", slope_pct, prof)
    with rasterio.open(out_dir / "pendiente_pct.tif") as s:
        geom = transform_geom("EPSG:4326", s.crs, mapping(field))
        inside, _ = mask(s, [geom], crop=True, filled=False)
    with rasterio.open(out_dir / "dem_copernicus30.tif") as s:
        geom = transform_geom("EPSG:4326", s.crs, mapping(field))
        dem_in, _ = mask(s, [geom], crop=True, filled=False)
    print(f"  Altura en el lote: min {dem_in.min():.1f} m, max {dem_in.max():.1f} m, rango {dem_in.max()-dem_in.min():.1f} m")
    print(f"  Pendiente en el lote: media {inside.mean():.2f}%, p95 {np.percentile(inside.compressed(), 95):.2f}%")


def main():
    kmz, out = Path(sys.argv[1]), Path(sys.argv[2])
    date_range = sys.argv[3] if len(sys.argv) > 3 else current_season_range()
    out.mkdir(parents=True, exist_ok=True)
    field = read_kmz_polygon(kmz)
    print(f"Lote: centroide {field.centroid.y:.5f}, {field.centroid.x:.5f}")
    catalog = pystac_client.Client.open(
        "https://planetarycomputer.microsoft.com/api/stac/v1", modifier=planetary_computer.sign_inplace
    )
    dem_slope(catalog, field, out)
    sentinel_ndvi(catalog, field, out, date_range, max_cloud=20, max_items=None)


if __name__ == "__main__":
    main()
