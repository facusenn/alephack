"""API de Demeter. Contrato en docs/SPEC.md, sección "Contrato de la API".

Correr: .venv/Scripts/python -m uvicorn backend.app:app --reload
"""
import json
import random
import sys
from pathlib import Path
from typing import Annotated, Literal, Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
import rasterio
from pyproj import Geod
from shapely.geometry import shape
from shapely.ops import unary_union

from backend import config as cfg
from backend.analyze import report
from backend.clean import clean
from backend.design import local_from_franjas, points_to_lonlat, zone_to_local
from backend.errors import DemeterError, install
from backend.simulate import crop_of, demo_effects, simulate
from backend.validate import check_scenario, control_of, validate

ROOT = Path(__file__).parents[1]
SAMPLE = ROOT / "data/sample"
EXAMPLES = SAMPLE / "ensayos_ejemplo"
sys.path.insert(0, str(ROOT / "backend/engine"))  # los módulos del motor se importan entre sí por nombre
import trial_design  # noqa: E402

MAX_POINTS_OUT = 3000  # puntos de rinde devueltos para la vista 'Por rinde' (muestra pareja)

app = FastAPI(title="Demeter API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
install(app)


@app.middleware("http")
async def limit_body(request: Request, call_next):
    size = request.headers.get("content-length")
    if size and size.isdigit() and int(size) > cfg.MAX_BODY_BYTES:
        return DemeterError(413, "pedido-muy-grande", "El pedido es demasiado grande",
                            f"El pedido pesa {int(size) // 1_000_000} MB; el máximo es "
                            f"{cfg.MAX_BODY_BYTES // 1_000_000} MB.",
                            fix="Mandá menos franjas o geometrías más simples.").response()
    return await call_next(request)


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _lotes():
    """Lotes con capas precalculadas: carpetas de data/sample con capas_zonificacion.tif y un KMZ."""
    out = {}
    for d in sorted(p for p in SAMPLE.iterdir() if p.is_dir()):
        kmz = next(d.glob("*.kmz"), None)
        if kmz and (d / "capas_zonificacion.tif").exists():
            out[d.name] = (d, kmz)
    return out


# ---------- modelos del contrato ----------

class Maquina(BaseModel):
    nombre: str
    ancho_m: float = Field(ge=cfg.MIN_MACHINE_WIDTH_M, allow_inf_nan=False)
    voleo: bool = False
    seccion_m: Optional[float] = Field(default=None, ge=cfg.MIN_MACHINE_WIDTH_M, allow_inf_nan=False)


class Escenario(BaseModel):
    model_config = ConfigDict(extra="allow")
    nombre: str
    objetivo: Literal["general", "por_ambiente", "fertilizacion_p", "fertilizacion_n"]
    cultivo: Optional[str] = None
    tratamientos: list[str]
    testigo: Optional[str] = None
    repeticiones: int = Field(default=4, le=cfg.MAX_REPS)
    maquinas_tratamiento: Optional[list[Maquina]] = None
    ancho_aplicacion_m: Optional[float] = Field(default=None, ge=cfg.MIN_MACHINE_WIDTH_M, allow_inf_nan=False)
    ancho_cabezal_m: float = Field(ge=cfg.MIN_MACHINE_WIDTH_M, allow_inf_nan=False)
    semilla: Optional[int] = Field(default=None, ge=0)
    orientacion_grados: Optional[float] = None
    detalle_tratamientos: Optional[dict] = None
    monitor_rinde: bool = True
    plan_cosecha_alternativo: bool = False

    def for_engine(self):
        """Dict para trial_design.py: sin nulos (el motor chequea presencia de claves) y con semilla."""
        d = self.model_dump(exclude_none=True)
        if not d.get("maquinas_tratamiento"):
            d.pop("maquinas_tratamiento", None)  # el motor prefiere la lista aunque esté vacía
        d.setdefault("semilla", random.randint(1, 2**31 - 1))
        return d


class DesignRequest(BaseModel):
    lote_id: str
    escenario: Escenario


class Cosecha(BaseModel):
    tipo: Literal["simulada"] = "simulada"
    semilla: int = Field(default=1, ge=0)


class Precios(BaseModel):
    grano_usd_t: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    costo_extra_usd_ha: dict[str, Annotated[float, Field(ge=0, allow_inf_nan=False)]] = {}


class AnalyzeRequest(BaseModel):
    escenario: Escenario
    franjas: dict
    cosecha: Cosecha = Cosecha()
    precios: Precios = Precios()
    regla_outliers: Literal["iqr", "sd2"] = "iqr"
    modo_semaforo: Literal["A", "B"] = "B"
    zonas_excluidas: Optional[dict] = None


# ---------- endpoints ----------

@app.get("/lotes")
def lotes():
    geod = Geod(ellps="WGS84")
    out = []
    for lote_id, (d, _) in _lotes().items():
        contorno = _read_json(d / f"{lote_id}.geojson")
        geom = contorno.get("geometry") or contorno["features"][0]["geometry"]
        ha = abs(geod.geometry_area_perimeter(shape(geom))[0]) / 1e4
        zonas = d / "zonas.geojson"
        out.append({"lote_id": lote_id, "nombre": "Lote demo" if lote_id == "lote_demo" else lote_id,
                    "ha": round(ha), "contorno": contorno,
                    "zonas": _read_json(zonas) if zonas.exists() else None})
    return out


@app.get("/ensayos-ejemplo")
def ensayos_ejemplo():
    return [{"id": d.name, "nombre": (esc := _read_json(d / "escenario.json"))["nombre"], "escenario": esc}
            for d in sorted(EXAMPLES.iterdir()) if (d / "escenario.json").exists()]


def _machines_or_error(esc: Escenario):
    if not esc.maquinas_tratamiento and not esc.ancho_aplicacion_m:
        raise DemeterError(422, "faltan-maquinas", "Faltan las máquinas del tratamiento",
                           "Cargá la máquina que aplica el tratamiento (ancho de labor).",
                           fix="Mandá 'maquinas_tratamiento' o 'ancho_aplicacion_m' en el escenario.")
    if esc.objetivo == "fertilizacion_n":  # el chequeo de P del motor usa aporte_P2O5_kg_ha, no el detalle
        if not esc.detalle_tratamientos:
            raise DemeterError(422, "falta-detalle-tratamientos", "Falta el detalle de los tratamientos",
                               "Para ensayos de nitrógeno hace falta el producto, la dosis y el % de N "
                               "de cada tratamiento.",
                               fix="Mandá 'detalle_tratamientos' como en data/sample/ensayos_ejemplo/maiz_nutreo_n.")
        missing = sorted(set(esc.tratamientos) - set(esc.detalle_tratamientos))
        if missing:
            raise DemeterError(422, "detalle-incompleto", "Falta el detalle de algunos tratamientos",
                               f"No hay detalle para: {', '.join(missing)}.",
                               fix="Agregá una entrada en 'detalle_tratamientos' por cada tratamiento.")


def _check_analyze_input(req):
    """Validación de /analyze en el borde: formas, topes y coherencia con el escenario."""
    esc = req.escenario
    blocking = [i for i in check_scenario(esc.model_dump()) if i["nivel"] == "bloquea"
                and i["codigo"] != "sin-cosecha-medida"]  # la cosecha simulada no necesita monitor
    if blocking:
        raise DemeterError(422, blocking[0]["codigo"], "El escenario no se puede analizar",
                           " ".join(i["mensaje"] for i in blocking),
                           fix="Corregí el escenario y volvé a diseñar con POST /design.")
    feats = req.franjas.get("features") or []
    if not feats:
        raise DemeterError(422, "franjas-vacias", "No hay franjas para analizar",
                           "El pedido no trae franjas.", fix="Mandá las 'franjas' que devolvió POST /design.")
    if len(feats) > cfg.MAX_STRIPS:
        raise DemeterError(422, "demasiadas-franjas", "Demasiadas franjas",
                           f"El pedido trae {len(feats)} franjas; el máximo es {cfg.MAX_STRIPS}.",
                           fix="Mandá las franjas de un solo ensayo.")
    for i, f in enumerate(feats):
        props, geom = f.get("properties") or {}, f.get("geometry") or {}
        if (geom.get("type") != "Polygon" or not isinstance(props.get("bloque"), int)
                or not isinstance(props.get("tratamiento"), str)):
            raise DemeterError(422, "franjas-invalidas", "Hay franjas mal formadas",
                               f"La franja {i + 1} no es un polígono con 'bloque' (entero) y 'tratamiento'.",
                               fix="Mandá las 'franjas' tal como las devolvió POST /design.")
    trts_in_strips = {f["properties"]["tratamiento"] for f in feats}
    if not trts_in_strips <= set(esc.tratamientos):
        raise DemeterError(422, "franjas-no-coinciden", "Las franjas no coinciden con el escenario",
                           f"Hay tratamientos en las franjas que no están en el escenario: "
                           f"{', '.join(sorted(trts_in_strips - set(esc.tratamientos)))}.",
                           fix="Mandá el mismo escenario que usaste en POST /design.")
    control = control_of(esc.model_dump())
    unknown = sorted(set(req.precios.costo_extra_usd_ha) - (set(esc.tratamientos) - {control}))
    if unknown:
        raise DemeterError(422, "costo-tratamiento-desconocido", "Hay costos para tratamientos que no existen",
                           f"Estas claves de 'costo_extra_usd_ha' no son tratamientos (distintos del testigo): "
                           f"{', '.join(unknown)}. Un costo mal escrito se tomaría como 0.",
                           fix="Usá exactamente los nombres de 'tratamientos'.")
    zfeats = (req.zonas_excluidas or {}).get("features") or []
    if len(zfeats) > cfg.MAX_ZONE_FEATURES or any(
            (z.get("geometry") or {}).get("type") not in ("Polygon", "MultiPolygon") for z in zfeats):
        raise DemeterError(422, "zonas-invalidas", "Zonas excluidas inválidas",
                           f"Las zonas excluidas tienen que ser polígonos (máximo {cfg.MAX_ZONE_FEATURES}).",
                           fix="Dibujá las zonas como polígonos sobre el mapa.")
    return feats, control, zfeats


@app.post("/design")
def design(req: DesignRequest):
    lotes_ok = _lotes()
    if req.lote_id not in lotes_ok:
        raise DemeterError(404, "lote-sin-capas", "Ese lote no tiene capas preparadas",
                           f"El lote '{req.lote_id}' no tiene la ambientación calculada; "
                           f"hoy solo hay: {', '.join(lotes_ok) or 'ninguno'}.",
                           fix="Usá lote_id 'lote_demo' (GET /lotes lista los disponibles).")
    esc = req.escenario.for_engine()
    empty = {"type": "FeatureCollection", "features": []}
    if any(i["nivel"] == "bloquea" for i in check_scenario(esc)):
        return {"bloqueado": True, "validacion": validate(esc), "propuesta": None, "franjas": empty}
    _machines_or_error(req.escenario)
    folder, kmz = lotes_ok[req.lote_id]
    with rasterio.Env():  # un solo entorno GDAL para las ~1.400 máscaras del motor (~0,5 s menos)
        propuesta, franjas, _ = trial_design.run_design(kmz, folder, esc)
    v = validate(esc, propuesta)
    bloqueado = bool(v["errores"])
    return {"bloqueado": bloqueado, "validacion": v, "propuesta": propuesta,
            "franjas": empty if bloqueado else franjas}


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    esc = req.escenario
    feats, control, zfeats = _check_analyze_input(req)
    design_l = local_from_franjas(req.franjas, esc.tratamientos)
    total_m = sum(s["length_m"] for s in design_l["strips"])
    if total_m > cfg.MAX_TOTAL_STRIP_M:
        raise DemeterError(422, "franjas-demasiado-largas", "Las franjas suman demasiado largo",
                           f"Las franjas suman {total_m / 1000:.0f} km; el máximo es "
                           f"{cfg.MAX_TOTAL_STRIP_M / 1000:.0f} km.", fix="Mandá las franjas de un solo ensayo.")
    crop = crop_of(esc.model_dump())
    effects = demo_effects(esc.tratamientos, control, crop)
    points = simulate(design_l, effects, req.cosecha.semilla, crop=crop)
    zone = None
    if zfeats:
        zone = zone_to_local(design_l, unary_union([shape(f["geometry"]) for f in zfeats]).__geo_interface__)
    kept, counts = clean(points, design_l, req.regla_outliers, excluded=zone)

    price = req.precios.grano_usd_t or cfg.REF_GRAIN_PRICE_USD_T.get(crop or "", cfg.REF_GRAIN_PRICE_USD_T["maíz"])
    out = report(kept, counts, design_l, control, esc.tratamientos, price, req.precios.costo_extra_usd_ha,
                 rule=req.regla_outliers, mode=req.modo_semaforo, true_effects=effects)

    by_id = {r["strip_id"]: r for r in out.pop("franjas")}
    out["franjas"] = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": f["geometry"],
         "properties": {k: v for k, v in by_id[i].items() if k != "strip_id"}}
        for i, f in enumerate(feats)]}
    sample = kept.iloc[::max(1, -(-len(kept) // MAX_POINTS_OUT))]  # paso redondeado hacia arriba
    lon, lat = points_to_lonlat(design_l, sample) if len(sample) else ([], [])
    out["puntos"] = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(float(x), 6), round(float(y), 6)]},
         "properties": {"rinde_kg_ha": round(float(r))}}
        for x, y, r in zip(lon, lat, sample["yield_kg_ha"])]}
    out["precio_grano_usd_t"] = price
    if zfeats and counts.get("zona_excluida", 0) == 0:  # ej. lat/lon invertidas al dibujar
        out["advertencias"].append({"codigo": "zona-excluida-fuera-del-ensayo", "mensaje":
                                    "La zona excluida no toca ninguna franja del ensayo: no se sacó ningún punto. "
                                    "Revisá que esté dibujada sobre el lote."})
    return out


if (ROOT / "frontend").is_dir():  # el frontend (Nico) se sirve desde la misma app
    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
