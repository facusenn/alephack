"""Download bare-earth DEM (FABDEM) and SoilGrids layers for a KMZ field via Earth Engine."""
import sys
from pathlib import Path

import ee
import numpy as np
import rasterio
import requests
from rasterio.mask import mask
from shapely.geometry import mapping

sys.path.insert(0, str(Path(__file__).parent))
from field_io import gee_init, gee_project, read_kmz_polygon  # noqa: E402



def download(image, region, scale, path):
    url = image.getDownloadURL({"region": region, "scale": scale, "format": "GEO_TIFF", "crs": "EPSG:4326"})
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    path.write_bytes(r.content)


def stats_inside(path, field, band=1):
    with rasterio.open(path) as s:
        arr, _ = mask(s, [mapping(field)], crop=True, filled=False, indexes=band)
    return arr.compressed().astype("float64")


def main():
    kmz, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    gee_init()
    field = read_kmz_polygon(kmz)
    region = ee.Geometry(mapping(field.buffer(0.003)))

    fabdem = ee.ImageCollection("projects/sat-io/open-datasets/FABDEM").filterBounds(region).mosaic().rename("elev")
    slope = ee.Terrain.slope(fabdem.setDefaultProjection("EPSG:4326", None, 30))
    slope_pct = slope.multiply(np.pi / 180).tan().multiply(100).rename("slope_pct")
    download(fabdem.addBands(slope_pct).toFloat(), region, 30, out / "fabdem_y_pendiente.tif")
    elev = stats_inside(out / "fabdem_y_pendiente.tif", field, 1)
    sl = stats_inside(out / "fabdem_y_pendiente.tif", field, 2)
    if elev.size and sl.size:
        print(f"FABDEM: altura {elev.min():.1f}-{elev.max():.1f} m (rango {np.ptp(elev):.1f} m); "
              f"pendiente media {sl.mean():.2f}%, p95 {np.percentile(sl, 95):.2f}%")

    soil_layers = {
        "soc": ("projects/soilgrids-isric/soc_mean", "soc_0-5cm_mean", 0.1, "g/kg"),
        "clay": ("projects/soilgrids-isric/clay_mean", "clay_0-5cm_mean", 0.1, "%"),
        "sand": ("projects/soilgrids-isric/sand_mean", "sand_0-5cm_mean", 0.1, "%"),
        "phh2o": ("projects/soilgrids-isric/phh2o_mean", "phh2o_0-5cm_mean", 0.1, "pH"),
    }
    imgs = [ee.Image(asset).select(band).rename(name) for name, (asset, band, _, _) in soil_layers.items()]
    # SoilGrids es solo de referencia (el diseño no lo usa): si falla o el lote es más chico que un píxel, se sigue
    try:
        download(ee.Image.cat(imgs).toFloat(), region, 250, out / "soilgrids_0-5cm.tif")
        for i, (name, (_, _, factor, unit)) in enumerate(soil_layers.items(), start=1):
            v = stats_inside(out / "soilgrids_0-5cm.tif", field, i) * factor
            if v.size == 0:
                print(f"SoilGrids {name}: sin píxeles de 250 m dentro del lote")
                continue
            print(f"SoilGrids {name}: {v.min():.1f}-{v.max():.1f} {unit} ({v.size} píxeles de 250 m)")
    except Exception as err:  # noqa: BLE001
        print(f"SoilGrids: no disponible ({err})")


if __name__ == "__main__":
    main()
