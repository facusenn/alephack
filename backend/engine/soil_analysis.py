"""Soil analysis Excel template, loader with validation, per-zone summary and IDW interpolation.

Usage:
  soil_analysis.py template <out.xlsx>
  soil_analysis.py cargar <kmz> <analisis.xlsx> <data_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from pyproj import Transformer
from shapely.geometry import Point

sys.path.insert(0, str(Path(__file__).parent))
from field_io import read_kmz_polygon  # noqa: E402

REQUIRED = {
    "id_muestra": ("texto", "Identificador único de la muestra", None),
    "latitud": ("grados decimales", "Ej: -32.69927 (negativa en Argentina)", (-56, -21)),
    "longitud": ("grados decimales", "Ej: -62.13885 (negativa en Argentina)", (-74, -53)),
    "prof_desde_cm": ("cm", "Profundidad superior del muestreo", (0, 200)),
    "prof_hasta_cm": ("cm", "Profundidad inferior del muestreo", (1, 200)),
    "fecha_muestreo": ("AAAA-MM-DD", "Fecha de extracción", None),
}
VARIABLES = {
    "laboratorio": ("texto", "Nombre del laboratorio", None),
    "MO_pct": ("%", "Materia orgánica", (0, 15)),
    "P_Bray_ppm": ("ppm", "Fósforo extractable Bray-Kurtz I", (0, 300)),
    "pH": ("unidades", "pH en agua 1:2,5", (3, 11)),
    "N_nitratos_ppm": ("ppm", "N-nitratos", (0, 200)),
    "S_sulfatos_ppm": ("ppm", "S-sulfatos", (0, 200)),
    "Zn_ppm": ("ppm", "Zinc DTPA", (0, 50)),
    "CE_dS_m": ("dS/m", "Conductividad eléctrica", (0, 30)),
    "CIC_cmol_kg": ("cmol/kg", "Capacidad de intercambio catiónico", (0, 80)),
    "arcilla_pct": ("%", "Arcilla", (0, 100)),
    "limo_pct": ("%", "Limo", (0, 100)),
    "arena_pct": ("%", "Arena", (0, 100)),
}
MIN_POINTS_INTERP = 15
MIN_POINTS_ZONE = 2
IDW_POWER = 2


def make_template(out):
    wb = Workbook()
    ws = wb.active
    ws.title = "Muestras"
    cols = {**REQUIRED, **VARIABLES}
    req_fill = PatternFill("solid", fgColor="FCE4D6")
    for j, (name, (unit, desc, rng)) in enumerate(cols.items(), start=1):
        c = ws.cell(1, j, name)
        c.font = Font(bold=True)
        if name in REQUIRED:
            c.fill = req_fill
        ws.cell(2, j, unit).font = Font(italic=True, color="808080")
        ws.column_dimensions[c.column_letter].width = max(14, len(name) + 2)
        if rng:
            dv = DataValidation(type="decimal", operator="between", formula1=str(rng[0]), formula2=str(rng[1]),
                                showErrorMessage=True, error=f"{name} debe estar entre {rng[0]} y {rng[1]} {unit}")
            dv.add(f"{c.column_letter}3:{c.column_letter}2000")
            ws.add_data_validation(dv)
    ws.freeze_panes = "A3"
    info = wb.create_sheet("Instrucciones")
    lines = [
        "Plantilla de análisis de suelo",
        "1. Una fila por muestra, desde la fila 3. La fila 2 indica unidades: no la borres.",
        "2. Columnas en naranja son obligatorias. Sin latitud y longitud la muestra no se puede usar.",
        "3. Coordenadas en grados decimales (WGS84), como las da el GPS o Google Maps. No usar grados-minutos-segundos.",
        "4. Si una muestra es compuesta, cargá el punto central de la zona muestreada.",
        "5. Dejá vacías las variables que no se analizaron. No escribas 'nd' ni '-'.",
        "6. Si hay varias profundidades en el mismo punto, una fila por profundidad con el mismo id_muestra y distinta profundidad.",
        "",
        "Variable | Unidad | Descripción",
    ] + [f"{k} | {u} | {d}" for k, (u, d, _) in cols.items()]
    for i, line in enumerate(lines, start=1):
        info.cell(i, 1, line).font = Font(bold=(i == 1))
    info.column_dimensions["A"].width = 110
    wb.save(out)


def validate(df, field):
    issues = []
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        return df.iloc[0:0], [{"nivel": "bloquea", "codigo": "suelo-faltan-columnas", "mensaje": f"Faltan columnas obligatorias: {missing}"}]
    df = df.dropna(how="all")
    bad_coords = df["latitud"].isna() | df["longitud"].isna()
    if bad_coords.any():
        issues.append({"nivel": "advierte", "codigo": "suelo-sin-coordenadas", "mensaje": f"{bad_coords.sum()} muestras sin coordenadas se descartan: {df.loc[bad_coords, 'id_muestra'].tolist()}"})
    df = df[~bad_coords].copy()
    swapped = (df["latitud"] < -53) & (df["longitud"] > -56)
    if swapped.any():
        df.loc[swapped, ["latitud", "longitud"]] = df.loc[swapped, ["longitud", "latitud"]].values
        issues.append({"nivel": "advierte", "codigo": "suelo-lat-lon-invertidas", "mensaje": f"{swapped.sum()} muestras tenían latitud y longitud invertidas; se corrigieron."})
    inside = df.apply(lambda r: field.buffer(0.0005).contains(Point(r["longitud"], r["latitud"])), axis=1)
    if (~inside).any():
        issues.append({"nivel": "advierte", "codigo": "suelo-fuera-del-lote", "mensaje": f"{(~inside).sum()} muestras caen fuera del lote y se descartan: {df.loc[~inside, 'id_muestra'].tolist()}"})
    df = df[inside].copy()
    dup = df.duplicated(["id_muestra", "prof_desde_cm", "prof_hasta_cm"], keep="first")
    if dup.any():
        issues.append({"nivel": "advierte", "codigo": "suelo-duplicados", "mensaje": f"{dup.sum()} filas duplicadas (mismo id y profundidad) se descartan."})
    df = df[~dup]
    for col, (unit, _, rng) in {**REQUIRED, **VARIABLES}.items():
        if rng and col in df.columns:
            vals = pd.to_numeric(df[col], errors="coerce")
            out = vals.notna() & ((vals < rng[0]) | (vals > rng[1]))
            if out.any():
                issues.append({"nivel": "advierte", "codigo": "suelo-fuera-de-rango", "mensaje": f"{col}: {out.sum()} valores fuera de rango ({rng[0]}-{rng[1]} {unit}) se ignoran."})
                df.loc[out, col] = np.nan
            df[col] = pd.to_numeric(df[col], errors="coerce") if col not in ("laboratorio",) else df[col]
    return df, issues


def idw(xs, ys, vals, gx, gy):
    d = np.hypot(gx[..., None] - xs, gy[..., None] - ys)
    d = np.maximum(d, 1.0)
    w = 1 / d ** IDW_POWER
    return (w * vals).sum(-1) / w.sum(-1)


def load(kmz, xlsx, d, out=None):
    """Valida el Excel y escribe suelo_capas.tif, suelo_muestras.geojson y suelo_reporte.json en out
    (por defecto, la carpeta del lote d, que tiene las capas de zonificación)."""
    out = Path(out or d)
    out.mkdir(parents=True, exist_ok=True)
    field = read_kmz_polygon(kmz)
    df = pd.read_excel(xlsx, sheet_name="Muestras", skiprows=[1])
    df, issues = validate(df, field)
    if df.empty:
        if not issues:
            issues.append({"nivel": "bloquea", "codigo": "suelo-sin-muestras", "mensaje": "La planilla no tiene muestras válidas dentro del lote."})
        else:
            issues = [{**i, "nivel": "bloquea"} if i["codigo"] == "suelo-fuera-del-lote" else i for i in issues]
        return {"muestras_validas": 0, "muestras_superficiales": 0, "variables": {}, "resumen_por_zona": [], "avisos": issues}
    top = df[df["prof_desde_cm"] == df["prof_desde_cm"].min()]
    with rasterio.open(d / "capas_zonificacion.tif") as s:
        L = {k: s.read(i + 1) for i, k in enumerate(s.descriptions)}
        prof = s.profile.copy()
    to_utm = Transformer.from_crs("EPSG:4326", prof["crs"], always_xy=True).transform
    xs, ys = to_utm(top["longitud"].values, top["latitud"].values)
    rows, cols = rasterio.transform.rowcol(prof["transform"], xs, ys)
    rows, cols = np.clip(rows, 0, prof["height"] - 1), np.clip(cols, 0, prof["width"] - 1)
    top = top.assign(zona=L["zona"][rows, cols], manejo=L["manejo"][rows, cols])
    off = top["zona"].isna()
    if off.any():
        issues.append({"nivel": "advierte", "codigo": "suelo-muestra-en-borde", "mensaje": f"{off.sum()} muestras caen en borde o en manchas excluidas ({top.loc[off, 'id_muestra'].tolist()}): se usan para interpolar pero no representan una zona."})

    present = [v for v in VARIABLES if v != "laboratorio" and v in top.columns and top[v].notna().any()]
    summary = []
    for (z, g), grp in top.groupby(["zona", "manejo"], dropna=False):
        label = "borde/exclusión" if pd.isna(z) or pd.isna(g) else f"zona {int(z)} / manejo {int(g)}"
        summary.append({"zona": label, "n": len(grp),
                        **{v: (None if pd.isna(grp[v].mean()) else round(float(grp[v].mean()), 1)) for v in present}})
    px_ha = abs(prof["transform"].a * prof["transform"].e) / 1e4
    for z in np.unique(L["zona"][np.isfinite(L["zona"])]):
        for g in np.unique(L["manejo"][np.isfinite(L["manejo"])]):
            n = len(top[(top["zona"] == z) & (top["manejo"] == g)])
            area = np.sum((L["zona"] == z) & (L["manejo"] == g)) * px_ha
            if area >= 2 and n < MIN_POINTS_ZONE:
                issues.append({"nivel": "advierte", "codigo": "suelo-zona-sin-muestras", "mensaje": f"Zona {int(z)} / manejo {int(g)} ({area:.0f} ha) tiene {n} muestras; se necesitan al menos {MIN_POINTS_ZONE}."})

    rr, cc = np.mgrid[0:prof["height"], 0:prof["width"]]
    gx, gy = rasterio.transform.xy(prof["transform"], rr.ravel(), cc.ravel())
    gx, gy = np.array(gx).reshape(rr.shape), np.array(gy).reshape(rr.shape)
    inside = L["dentro"] == 1
    bands, method = {}, {}
    for v in present:
        ok = top[v].notna().values
        if ok.sum() >= MIN_POINTS_INTERP:
            bands[v] = idw(np.array(xs)[ok], np.array(ys)[ok], top[v].values[ok], gx, gy)
            method[v] = f"interpolado IDW ({ok.sum()} puntos)"
        elif ok.sum() >= 1:
            zm = top[ok].groupby(["zona", "manejo"])[v].mean()
            arr = np.full(rr.shape, np.nan)
            for (z, g), val in zm.items():
                arr[(L["zona"] == z) & (L["manejo"] == g)] = val
            arr[inside & np.isnan(arr)] = top[v][ok].mean()
            bands[v] = arr
            method[v] = f"promedio por zona ({ok.sum()} puntos, menos de {MIN_POINTS_INTERP} para interpolar)"
        bands[v] = np.where(inside, bands[v], np.nan)
    if bands:
        p = prof.copy()
        p.update(count=len(bands), dtype="float32", nodata=np.nan)
        with rasterio.open(out / "suelo_capas.tif", "w", **p) as dst:
            for i, (k, a) in enumerate(bands.items(), start=1):
                dst.write(a.astype("float32"), i)
                dst.set_band_description(i, k)
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r.longitud, r.latitud]},
              "properties": {k: (None if pd.isna(r[k]) else (r[k] if isinstance(r[k], str) else float(r[k])))
                             for k in ["id_muestra", *present]}} for _, r in top.iterrows()]
    (out / "suelo_muestras.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    report = {"muestras_validas": len(df), "muestras_superficiales": len(top), "variables": method,
              "resumen_por_zona": summary, "avisos": issues}
    (out / "suelo_reporte.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    return report


if __name__ == "__main__":
    if sys.argv[1] == "template":
        make_template(Path(sys.argv[2]))
        print("Template creado:", sys.argv[2])
    else:
        rep = load(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
        print(json.dumps(rep, ensure_ascii=False, indent=1, default=float))
