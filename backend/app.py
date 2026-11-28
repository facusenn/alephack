"""API de Demeter. Contrato en docs/SPEC.md, sección "Contrato de la API".

Correr: .venv/Scripts/python -m uvicorn backend.app:app --reload
"""
import json
import random
import sys
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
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
    ancho_m: float = Field(gt=0)
    voleo: bool = False
    seccion_m: Optional[float] = None


class Escenario(BaseModel):
    model_config = ConfigDict(extra="allow")
    nombre: str
    objetivo: Literal["general", "por_ambiente", "fertilizacion_p", "fertilizacion_n"]
    cultivo: Optional[str] = None
    tratamientos: list[str]
    testigo: Optional[str] = None
    repeticiones: int = 4
    maquinas_tratamiento: Optional[list[Maquina]] = None
    ancho_aplicacion_m: Optional[float] = Field(default=None, gt=0)
    ancho_cabezal_m: float = Field(gt=0)
    semilla: Optional[int] = None
    orientacion_grados: Optional[float] = None
    detalle_tratamientos: Optional[dict] = None
    monitor_rinde: bool = True
    plan_cosecha_alternativo: bool = False

    def for_engine(self):
        """Dict para trial_design.py: sin nulos (el motor chequea presencia de claves) y con semilla."""
        d = self.model_dump(exclude_none=True)
        d.setdefault("semilla", random.randint(1, 2**31 - 1))
        d.setdefault("orientacion_grados", None)
        return d


class DesignRequest(BaseModel):
    lote_id: str
    escenario: Escenario


class Cosecha(BaseModel):
    tipo: Literal["simulada"] = "simulada"
    semilla: int = 1


class Precios(BaseModel):
    grano_usd_t: Optional[float] = Field(default=None, gt=0)
    costo_extra_usd_ha: dict[str, float] = {}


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
    if esc.objetivo.startswith("fertilizacion") and not esc.detalle_tratamientos:
        raise DemeterError(422, "falta-detalle-tratamientos", "Falta el detalle de los tratamientos",
                           "Para ensayos de fertilización hace falta el producto, la dosis y el % de "
                           "nutriente de cada tratamiento.",
                           fix="Mandá 'detalle_tratamientos' como en data/sample/ensayos_ejemplo/maiz_nutreo_n.")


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
    propuesta, franjas, _ = trial_design.run_design(kmz, folder, esc)
    v = validate(esc, propuesta)
    bloqueado = bool(v["errores"])
    return {"bloqueado": bloqueado, "validacion": v, "propuesta": propuesta,
            "franjas": empty if bloqueado else franjas}


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    esc = req.escenario
    feats = req.franjas.get("features") or []
    if not feats:
        raise DemeterError(422, "franjas-vacias", "No hay franjas para analizar",
                           "El pedido no trae franjas.", fix="Mandá las 'franjas' que devolvió POST /design.")
    trts_in_strips = {f["properties"]["tratamiento"] for f in feats}
    if not trts_in_strips <= set(esc.tratamientos):
        raise DemeterError(422, "franjas-no-coinciden", "Las franjas no coinciden con el escenario",
                           f"Hay tratamientos en las franjas que no están en el escenario: "
                           f"{', '.join(sorted(trts_in_strips - set(esc.tratamientos)))}.",
                           fix="Mandá el mismo escenario que usaste en POST /design.")
    control = control_of(esc.model_dump())
    if control is None:
        raise DemeterError(422, "falta-testigo", "Falta el testigo",
                           "Elegí cuál de los tratamientos es el testigo.", fix="Completá 'testigo' en el escenario.")

    design_l = local_from_franjas(req.franjas, esc.tratamientos)
    crop = crop_of(esc.model_dump())
    effects = demo_effects(esc.tratamientos, control, crop)
    points = simulate(design_l, effects, req.cosecha.semilla, crop=crop)
    zone = None
    if req.zonas_excluidas and req.zonas_excluidas.get("features"):
        zone = zone_to_local(design_l, unary_union(
            [shape(f["geometry"]) for f in req.zonas_excluidas["features"]]).__geo_interface__)
    kept, counts = clean(points, design_l, req.regla_outliers, excluded=zone)

    price = req.precios.grano_usd_t or cfg.REF_GRAIN_PRICE_USD_T.get(crop or "", 180)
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
    return out


if (ROOT / "frontend").is_dir():  # el frontend (Nico) se sirve desde la misma app
    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
