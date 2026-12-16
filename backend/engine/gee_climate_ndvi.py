"""Monthly climate series and per-campaign peak NDVI for a KMZ field via Earth Engine."""
import csv
import sys
from pathlib import Path

import ee
import requests
from shapely.geometry import mapping

sys.path.insert(0, str(Path(__file__).parent))
from field_io import gee_init, gee_project, read_kmz_polygon  # noqa: E402

import datetime as _dt  # noqa: E402
from field_io import last_campaign  # noqa: E402

LAST_CAMPAIGN = last_campaign()
CLIMATE_START, CLIMATE_END = "1991-01-01", _dt.date.today().replace(day=1).isoformat()
FIRST_CAMPAIGN = max(2019, LAST_CAMPAIGN - 6)  # campaign 2019 = sown spring 2019, peak Dec 2019-Mar 2020
HEAT_C, FROST_C = 35.0, 0.0


def monthly_climate(point):
    months = ee.List.sequence(0, ee.Date(CLIMATE_END).difference(ee.Date(CLIMATE_START), "month").subtract(1))
    era = ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_AGGR")
    chirps = ee.ImageCollection("UCSB-CHG/CHIRPS/PENTAD")
    terra = ee.ImageCollection("IDAHO_EPSCOR/TERRACLIMATE")

    def per_month(m):
        start = ee.Date(CLIMATE_START).advance(m, "month")
        end = start.advance(1, "month")
        e = era.filterDate(start, end)
        tmax = e.select("temperature_2m_max").map(lambda i: i.subtract(273.15))
        tmin = e.select("temperature_2m_min").map(lambda i: i.subtract(273.15))
        img = ee.Image.cat([
            chirps.filterDate(start, end).sum().rename("pp_chirps_mm"),
            e.select("total_precipitation_sum").sum().multiply(1000).rename("pp_era5_mm"),
            # ERA5 evaporation is negative when water leaves the surface
            e.select("total_evaporation_sum").sum().multiply(-1000).rename("evap_real_mm"),
            e.select("potential_evaporation_sum").sum().multiply(-1000).rename("evap_pot_mm"),
            tmax.mean().rename("tmax_media_c"),
            tmin.mean().rename("tmin_media_c"),
            tmax.map(lambda i: i.gt(HEAT_C)).sum().rename("dias_calor"),
            tmin.map(lambda i: i.lt(FROST_C)).sum().rename("dias_helada"),
            # TerraClimate lags about a year behind: emit a masked band when missing
            ee.Image(ee.Algorithms.If(
                terra.filterDate(start, end).size().gt(0),
                terra.filterDate(start, end).first().select("pdsi").multiply(0.01),
                ee.Image.constant(0).updateMask(0),
            )).rename("pdsi"),
        ])
        vals = img.reduceRegion(ee.Reducer.mean(), point, 1000)
        return ee.Feature(None, vals).set("mes", start.format("YYYY-MM"))

    return ee.FeatureCollection(months.map(per_month)).getInfo()["features"]


def s2_ndvi_collection(region):
    def prep(img):
        scl = img.select("SCL")
        clear = scl.eq(4).Or(scl.eq(5))
        ndvi = img.normalizedDifference(["B8", "B4"]).rename("ndvi").updateMask(clear)
        return ndvi.copyProperties(img, ["system:time_start"])
    return ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(region).map(prep)


def download(image, region, scale, path):
    url = image.getDownloadURL({"region": region, "scale": scale, "format": "GEO_TIFF", "crs": "EPSG:32720"})
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    path.write_bytes(r.content)


def main():
    kmz, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    gee_init()
    field = read_kmz_polygon(kmz)
    region = ee.Geometry(mapping(field))
    point = ee.Geometry.Point([field.centroid.x, field.centroid.y])

    rows = monthly_climate(point)
    cols = ["mes", "pp_chirps_mm", "pp_era5_mm", "evap_real_mm", "evap_pot_mm",
            "tmax_media_c", "tmin_media_c", "dias_calor", "dias_helada", "pdsi"]
    with open(out / "clima_mensual.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r["properties"].get(c) for c in cols})
    print(f"Clima: {len(rows)} meses -> clima_mensual.csv")

    s2 = s2_ndvi_collection(region)
    camp_dir = out / "ndvi_campanias"
    camp_dir.mkdir(exist_ok=True)
    for y in range(FIRST_CAMPAIGN, LAST_CAMPAIGN + 1):
        window = s2.filterDate(f"{y}-12-01", f"{y + 1}-03-31")
        n = window.size().getInfo()
        if n == 0:
            print(f"Campaña {y}/{y + 1}: sin escenas, se omite")
            continue
        # 90th percentile approximates the canopy peak while ignoring residual cloud/shadow
        peak = window.reduce(ee.Reducer.percentile([90])).rename("ndvi_p90").clip(region.buffer(20))
        download(peak.toFloat(), region.buffer(20), 10, camp_dir / f"ndvi_pico_{y}-{y + 1}.tif")
        print(f"Campaña {y}/{y + 1}: {n} escenas Dic-Mar")


if __name__ == "__main__":
    main()
