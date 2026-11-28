"""Classify campaigns by rainfall, summarise NDVI by year type and build management zones."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask, shapes
from rasterio.warp import Resampling, reproject, transform_geom
from scipy import ndimage
from shapely.geometry import mapping, shape
from sklearn.cluster import KMeans

sys.path.insert(0, str(Path(__file__).parent))
from field_io import read_kmz_polygon, relative_position  # noqa: E402

# Growing season for summer crops (Oct-Mar); campaign y spans Oct y .. Mar y+1
SEASON_MONTHS = [10, 11, 12, 1, 2, 3]
CLIMATOLOGY = (1991, 2020)
EXCLUSION_MIN_R = 0.6
EXCLUSION_MIN_HA = 0.5
N_ZONES = 3
BORDER_PIXELS = 2
PIXEL_HA = 0.01


def campaign_of(month_str):
    y, m = map(int, month_str.split("-"))
    return y if m >= 7 else y - 1


def climate_by_campaign(csv_path):
    df = pd.read_csv(csv_path)
    df["campania"] = df["mes"].map(campaign_of)
    df["m"] = df["mes"].str[5:7].astype(int)
    s = df[df["m"].isin(SEASON_MONTHS)]
    g = s.groupby("campania").agg(
        meses=("m", "size"),
        pp_mm=("pp_chirps_mm", "sum"),
        evap_real_mm=("evap_real_mm", "sum"),
        evap_pot_mm=("evap_pot_mm", "sum"),
        dias_calor=("dias_calor", "sum"),
        dias_helada=("dias_helada", "sum"),
        pdsi=("pdsi", "mean"),
    )
    g = g[g["meses"] == len(SEASON_MONTHS)].drop(columns="meses")
    g["balance_mm"] = g["pp_mm"] - g["evap_pot_mm"]
    ref = g.loc[CLIMATOLOGY[0]:CLIMATOLOGY[1] - 1, "pp_mm"]
    lo, hi = ref.quantile([1 / 3, 2 / 3])
    g["tipo"] = np.where(g["pp_mm"] < lo, "seco", np.where(g["pp_mm"] > hi, "humedo", "normal"))
    return g, lo, hi


def read_on_grid(path, ref_profile, band=1, resampling=Resampling.bilinear):
    dst = np.full((ref_profile["height"], ref_profile["width"]), np.nan, dtype="float32")
    with rasterio.open(path) as src:
        reproject(rasterio.band(src, band), dst, dst_transform=ref_profile["transform"], dst_crs=ref_profile["crs"],
                  dst_nodata=np.nan, resampling=resampling)
    return dst


def polygonize(labels, inside, profile, names):
    feats = []
    for geom, val in shapes(labels.astype("int16"), mask=inside & (labels >= 0), transform=profile["transform"]):
        g = shape(transform_geom(profile["crs"], "EPSG:4326", geom))
        feats.append({"type": "Feature", "geometry": mapping(g), "properties": {"zona": names[int(val)]}})
    return {"type": "FeatureCollection", "features": feats}


def main():
    kmz, d = Path(sys.argv[1]), Path(sys.argv[2])
    field = read_kmz_polygon(kmz)

    clima, lo, hi = climate_by_campaign(d / "clima_mensual.csv")
    print(f"Lluvia Oct-Mar (CHIRPS), terciles campañas {CLIMATOLOGY[0]}/{CLIMATOLOGY[0] + 1}-{CLIMATOLOGY[1] - 1}/{CLIMATOLOGY[1]}: seco < {lo:.0f} mm, húmedo > {hi:.0f} mm")
    print(clima.loc[2015:].round(1).to_string())

    camp_files = sorted((d / "ndvi_campanias").glob("ndvi_pico_*.tif"))
    with rasterio.open(camp_files[0]) as s:
        prof = s.profile.copy()
    inside = ~geometry_mask([transform_geom("EPSG:4326", prof["crs"], mapping(field))],
                            (prof["height"], prof["width"]), prof["transform"])

    camps, stack = [], []
    for f in camp_files:
        y = int(f.stem.split("_")[-1].split("-")[0])
        a = read_on_grid(f, prof)
        a[~inside] = np.nan
        camps.append(y)
        stack.append(a)
    stack = np.array(stack)
    # z-score within field per campaign removes crop/year level effects (rotation, overall rainfall)
    z = (stack - np.nanmean(stack, axis=(1, 2), keepdims=True)) / np.nanstd(stack, axis=(1, 2), keepdims=True)

    print("\nNDVI pico por campaña (dentro del lote):")
    # Yield maps replace NDVI for their campaign; yield-only campaigns are appended
    z_camps, z = list(camps), list(z)
    fuente = {c: "NDVI" for c in camps}
    ydir = d / "rindes_z"
    for f in sorted(ydir.glob("rinde_z_*.tif")) if ydir.exists() else []:
        y = int(f.stem.split("_")[-1].split("-")[0])
        a = read_on_grid(f, prof, resampling=Resampling.nearest)
        a[~inside] = np.nan
        if y in z_camps:
            z[z_camps.index(y)] = a
        else:
            z_camps.append(y)
            z.append(a)
        fuente[y] = "mapa de rinde"
    z = np.array(z)
    tipos = {c: clima.loc[c, "tipo"] if c in clima.index else "sin dato" for c in z_camps}
    print("Fuente de productividad por campaña: " + ", ".join(f"{c}/{(c + 1) % 100:02d}={fuente[c]}" for c in sorted(z_camps)))
    for c, a in zip(camps, stack):
        print(f"  {c}/{c + 1} [{tipos[c]:7}] media {np.nanmean(a):.3f}  sd {np.nanstd(a):.3f}  CV {np.nanstd(a) / np.nanmean(a):.1%}")

    maps = {
        "NDVI pico medio (todas)": (np.nanmean(stack, 0), "RdYlGn", 0.3, 0.9),
        "Varianza NDVI entre campañas": (np.nanvar(stack, 0), "magma", None, None),
        "Desvío del z entre campañas\n(inestabilidad)": (np.nanstd(z, 0), "magma", 0, 1.5),
    }
    for t in ["humedo", "normal", "seco"]:
        idx = [i for i, c in enumerate(z_camps) if tipos[c] == t]
        if idx:
            label = ", ".join(f"{z_camps[i] % 100:02d}/{(z_camps[i] + 1) % 100:02d}" for i in idx)
            maps[f"z NDVI años {t}s\n({label})"] = (np.nanmean(z[idx], 0), "RdYlGn", -2, 2)
            print(f"  Años {t}s: {label}")

    # Exclusions: pixels whose current-season NDVI curve does not follow the field's curve
    season = sorted(d.glob("ndvi_20*.tif"))
    series = np.array([read_on_grid(f, prof) for f in season])
    series[:, ~inside] = np.nan
    med = np.nanmedian(series, axis=(1, 2))
    sc = series - np.nanmean(series, 0)
    mc = (med - med.mean())[:, None, None]
    r = np.nansum(sc * mc, 0) / np.sqrt(np.nansum(sc ** 2, 0) * np.nansum(mc ** 2, 0))
    excl = ndimage.binary_opening(inside & (r < EXCLUSION_MIN_R), iterations=1)
    lab, n = ndimage.label(excl)
    sizes = ndimage.sum(excl, lab, range(1, n + 1)) * PIXEL_HA
    excl = np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s >= EXCLUSION_MIN_HA])
    print(f"\nExclusiones propuestas (curva distinta al lote, r < {EXCLUSION_MIN_R}): {excl.sum() * PIXEL_HA:.1f} ha "
          f"en {sum(s >= EXCLUSION_MIN_HA for s in sizes)} manchas")

    # Management split in the current season: cluster pixel curves into 2 groups
    ok = inside & ~excl & np.all(np.isfinite(series), 0)
    X = series[:, ok].T
    km2 = KMeans(2, n_init=10, random_state=0).fit(X)
    manejo = np.full(inside.shape, -1)
    manejo[ok] = km2.labels_
    dates = [f.stem[5:] for f in season]
    peak_dates = [dates[int(np.argmax(c))] for c in km2.cluster_centers_]
    for k in range(2):
        print(f"  Grupo de manejo {k}: {np.sum(manejo == k) * PIXEL_HA:.1f} ha, pico de NDVI {peak_dates[k]}")

    # Productivity/stability zones over usable area; border pixels are mixed with fences/roads
    elev = read_on_grid(d / "fabdem_y_pendiente.tif", prof)
    feats = np.stack([np.clip(np.nanmean(z, 0), -2.5, 2.5), np.clip(np.nanstd(z, 0), 0, 2), elev])
    core = ndimage.binary_erosion(inside, iterations=BORDER_PIXELS)
    usable = core & ~excl & np.all(np.isfinite(feats), 0)
    F = feats[:, usable].T
    F = (F - F.mean(0)) / F.std(0)
    F[:, 0] *= 2  # productivity weighs double vs stability and elevation
    km = KMeans(N_ZONES, n_init=10, random_state=0).fit(F)
    order = np.argsort([np.mean(np.nanmean(z, 0)[usable][km.labels_ == k]) for k in range(N_ZONES)])
    zonas = np.full(inside.shape, -1)
    zonas[usable] = np.argsort(order)[km.labels_]
    zonas = ndimage.generic_filter(zonas, lambda v: np.bincount(v[v >= 0].astype(int), minlength=N_ZONES).argmax()
                                   if (v >= 0).any() else -1, size=5)
    zonas[~usable] = -1
    names = ["baja", "media", "alta"]
    print("\nZonas (productividad relativa multi-campaña + estabilidad + altura):")
    zm, zs = np.nanmean(z, 0), np.nanstd(z, 0)
    for k, nme in enumerate(names):
        m = zonas == k
        print(f"  {nme:5}: {m.sum() * PIXEL_HA:5.1f} ha  z medio {zm[m].mean():+.2f}  inestabilidad {zs[m].mean():.2f}  altura {np.nanmean(elev[m]):.2f} m")

    dry_idx = [i for i, c in enumerate(z_camps) if tipos[c] == "seco"]
    z_dry = np.nanmean(z[dry_idx], 0) if dry_idx else np.nanmean(z, 0)
    layers = {"z_medio": zm, "z_desvio": zs, "z_secos": z_dry, "altura": elev, "exclusion": excl.astype("float32"),
              "manejo": np.where(manejo >= 0, manejo, np.nan), "zona": np.where(zonas >= 0, zonas, np.nan),
              "dentro": inside.astype("float32")}
    lp = prof.copy()
    lp.update(count=len(layers), dtype="float32", nodata=np.nan, compress="deflate")
    with rasterio.open(d / "capas_zonificacion.tif", "w", **lp) as dst:
        for i, (k, a) in enumerate(layers.items(), start=1):
            dst.write(np.where(inside, a, np.nan).astype("float32"), i)
            dst.set_band_description(i, k)

    field_u = shape(transform_geom("EPSG:4326", prof["crs"], mapping(field)))
    patches = []
    lab_e, n_e = ndimage.label(excl)
    for i in range(1, n_e + 1):
        rr, cc = np.nonzero(lab_e == i)
        x, y = rasterio.transform.xy(prof["transform"], rr.mean(), cc.mean())
        patches.append({"ha": round(len(rr) * PIXEL_HA, 1),
                        "posicion": relative_position(shape({"type": "Point", "coordinates": (x, y)}), field_u.bounds)})
    peak_gap = abs((pd.Timestamp(peak_dates[0]) - pd.Timestamp(peak_dates[1])).days)
    groups, cents = [], []
    for k in range(2):
        rr, cc = np.nonzero(manejo == k)
        cents.append(rasterio.transform.xy(prof["transform"], rr.mean(), cc.mean()))
        groups.append({"grupo": k, "ha": round(float(len(rr) * PIXEL_HA), 1), "pico_ndvi": peak_dates[k]})
    # Describe each group relative to the other along the axis where their centroids differ most
    dx, dy = cents[0][0] - cents[1][0], cents[0][1] - cents[1][1]
    if abs(dy) >= abs(dx):
        labels = ("norte", "sur") if dy > 0 else ("sur", "norte")
    else:
        labels = ("este", "oeste") if dx > 0 else ("oeste", "este")
    for g, lbl in zip(groups, labels):
        g["posicion"] = lbl
    summary = {
        "campanias": [{"campania": f"{c}/{(c + 1) % 100:02d}", "tipo": tipos[c], "fuente": fuente[c],
                       "ndvi_pico_medio": round(float(np.nanmean(stack[camps.index(c)])), 3) if c in camps else None,
                       "cv_dentro_lote": round(float(np.nanstd(stack[camps.index(c)]) / np.nanmean(stack[camps.index(c)])), 3)
                       if c in camps else None}
                      for c in sorted(z_camps)],
        "exclusiones": patches,
        "grupos_manejo": groups,
        "diferencia_pico_dias": int(peak_gap),
        "zonas_ha": {nme: round(float((zonas == k).sum() * PIXEL_HA), 1) for k, nme in enumerate(names)},
    }
    (d / "zonificacion_resumen.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    geo = polygonize(zonas, inside, prof, names)
    geo["features"] += polygonize(np.where(excl, 0, -1), inside, prof, ["exclusion"])["features"]
    (d / "zonas.geojson").write_text(json.dumps(geo), encoding="utf-8")

    maps["Correlación con curva del lote\n(baja = exclusión)"] = (np.where(inside, r, np.nan), "viridis", 0, 1)
    maps["Grupos de manejo última campaña"] = (np.where(manejo >= 0, manejo, np.nan), "Set2", None, None)
    maps["Zonas + exclusiones"] = (np.where(excl, 3, np.where(zonas >= 0, zonas, np.nan)), "RdYlGn", 0, 3)
    n = len(maps)
    cols = 4
    fig, axes = plt.subplots(-(-n // cols), cols, figsize=(4 * cols, 4.6 * -(-n // cols)))
    for ax, (t, (a, cmap, vmin, vmax)) in zip(axes.flat, maps.items()):
        im = ax.imshow(a, cmap=cmap, vmin=vmin, vmax=vmax)
        ax.set_title(t, fontsize=9)
        ax.axis("off")
        fig.colorbar(im, ax=ax, shrink=0.6)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(d / "zonificacion.png", dpi=100)

    fig, ax = plt.subplots(figsize=(11, 4))
    c = clima.loc[2000:]
    colors = c["tipo"].map({"seco": "#d7301f", "normal": "#bdbdbd", "humedo": "#2b8cbe"})
    ax.bar(c.index, c["pp_mm"], color=colors)
    ax.plot(c.index, c["evap_pot_mm"], "k--", label="Evaporación potencial Oct-Mar")
    ax.axhline(lo, color="#d7301f", lw=0.8)
    ax.axhline(hi, color="#2b8cbe", lw=0.8)
    ax.set_ylabel("mm Oct-Mar")
    ax.set_title("Lluvia por campaña (rojo seco, gris normal, azul húmedo)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(d / "clima_campanias.png", dpi=100)
    clima.round(2).to_csv(d / "clima_por_campania.csv")


if __name__ == "__main__":
    main()
