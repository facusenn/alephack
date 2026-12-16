"""API de Demeter. Contrato en docs/SPEC.md, sección "Contrato de la API".

Correr: .venv/Scripts/python -m uvicorn backend.app:app --reload
"""
import json
import random
import sys
from pathlib import Path
from typing import Annotated, Literal, Optional

import io
import zipfile

import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import rasterio
import shapely
from pyproj import Geod
from shapely.geometry import shape
from shapely.ops import unary_union

from backend import assistant, blind_lot, experts, lot_layers, store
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
SOIL_TEMPLATE = ROOT / "data/templates/plantilla_analisis_suelo.xlsx"
sys.path.insert(0, str(ROOT / "backend/engine"))  # los módulos del motor se importan entre sí por nombre
import soil_analysis  # noqa: E402
import trial_design  # noqa: E402



def load_env(path=ROOT / ".env"):
    """Carga el .env de la raíz (ANTHROPIC_API_KEY). Una variable ya definida en el entorno gana."""
    return load_dotenv(path, override=False)


load_env()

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
    lote_id: Optional[str] = None
    escenario: Escenario
    contorno: Optional[dict] = None  # lote marcado por el productor (sin capas): diseño a ciegas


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


class LotePropio(BaseModel):
    contorno: dict


@app.post("/lotes/propio")
def own_lot_start(req: LotePropio):
    """Empieza (o consulta) la ambientación satelital de un lote marcado en el mapa."""
    try:
        return lot_layers.start(req.contorno)
    except blind_lot.LotError as err:
        raise DemeterError(422, "contorno-invalido", "No se puede usar ese contorno", str(err),
                           fix="Volvé a marcar el lote en el mapa, siguiendo su borde.") from err


@app.get("/lotes/propio/{lote_id}")
def own_lot_status(lote_id: str):
    if not lote_id.isalnum() or len(lote_id) != 16:
        raise DemeterError(404, "lote-no-encontrado", "No existe ese lote", "El id no es válido.")
    return lot_layers.status(lote_id)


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
    return _design(req.lote_id, req.escenario, contorno=req.contorno)


def _design(lote_id, escenario, soil_dir=None, contorno=None):
    lotes_ok = _lotes()
    if lote_id not in lotes_ok and contorno is not None:
        return _design_own_lot(contorno, escenario, soil_dir)
    if lote_id not in lotes_ok:
        raise DemeterError(404, "lote-sin-capas", "Ese lote no tiene capas preparadas",
                           f"El lote '{lote_id}' no tiene la ambientación calculada; "
                           f"hoy solo hay: {', '.join(lotes_ok) or 'ninguno'}.",
                           fix="Usá lote_id 'lote_demo' (GET /lotes lista los disponibles).")
    esc = escenario.for_engine()
    empty = {"type": "FeatureCollection", "features": []}
    if any(i["nivel"] == "bloquea" for i in check_scenario(esc)):
        return {"bloqueado": True, "validacion": validate(esc), "propuesta": None, "franjas": empty}
    _machines_or_error(escenario)
    folder, kmz = lotes_ok[lote_id]
    with rasterio.Env():  # un solo entorno GDAL para las ~1.400 máscaras del motor (~0,5 s menos)
        propuesta, franjas, _ = trial_design.run_design(kmz, folder, esc, soil_dir=soil_dir)
    v = validate(esc, propuesta)
    lat, lon = _lote_center(folder, lote_id)
    experts.attach_to_warnings(v["advertencias"] + v["info"], lat, lon)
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


def _design_own_lot(contorno, escenario, soil_dir=None):
    """Lote marcado en el mapa: capas parejas y advertencia de diseño a ciegas."""
    try:
        geom = blind_lot.polygon_from_geojson(contorno)
        key = blind_lot.lot_key(geom)
        real = lot_layers.is_ready(key)  # ambientación satelital ya calculada para este lote
        if real:
            folder = lot_layers.folder_for(key)
            outline = folder / "lote.geojson"
        else:
            folder, outline, geom = blind_lot.prepare(contorno)
    except blind_lot.LotError as err:
        raise DemeterError(422, "contorno-invalido", "No se puede usar ese contorno", str(err),
                           fix="Volvé a marcar el lote en el mapa, siguiendo su borde.") from err
    esc = escenario.for_engine()
    empty = {"type": "FeatureCollection", "features": []}
    if any(i["nivel"] == "bloquea" for i in check_scenario(esc)):
        return {"bloqueado": True, "validacion": validate(esc), "propuesta": None, "franjas": empty}
    _machines_or_error(escenario)
    with rasterio.Env():
        propuesta, franjas, _ = trial_design.run_design(outline, folder, esc, soil_dir=soil_dir)
    if not real:
        propuesta = blind_lot.adjust_limitations(propuesta)
    v = validate(esc, propuesta)
    c = geom.centroid
    experts.attach_to_warnings(v["advertencias"] + v["info"], c.y, c.x)
    bloqueado = bool(v["errores"])
    if not bloqueado and not franjas["features"]:
        v["errores"].append({"codigo": "no-entran-bloques", "mensaje":
                             "El ensayo no entra en el lote: descontando cabeceras, no hay lugar para los bloques "
                             "con ese ancho de franja. Probá con menos repeticiones o tratamientos, o con un lote más grande."})
        bloqueado = True
    return {"bloqueado": bloqueado, "validacion": v, "propuesta": propuesta,
            "franjas": empty if bloqueado else franjas}


def _lote_geom(folder, lote_id):
    contorno = _read_json(folder / f"{lote_id}.geojson")
    return shape(contorno.get("geometry") or contorno["features"][0]["geometry"])


def _lote_center(folder, lote_id):
    c = _lote_geom(folder, lote_id).centroid
    return c.y, c.x


# ---------- expertos (T10) ----------

@app.get("/experts")
def experts_near(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                 especialidad: Optional[str] = None):
    if especialidad and especialidad not in experts.SPECIALTIES:
        raise DemeterError(422, "especialidad-desconocida", "Especialidad desconocida",
                           f"'{especialidad}' no es una especialidad.",
                           fix=f"Usá una de: {', '.join(experts.SPECIALTIES)}.")
    return experts.search(lat, lon, especialidad)


# ---------- ensayos guardados, labores, históricos y productores (T2 mínimo + T9) ----------

class TrialCreate(BaseModel):
    lote_id: str
    productor_id: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    ejemplo_id: Optional[str] = None


class CamposPatch(BaseModel):
    campos: dict[str, object]


class Labor(BaseModel):
    tipo: Literal["siembra", "fertilizacion", "aplicacion_foliar", "pulverizacion", "cosecha", "otra"]
    fecha: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    maquina: Optional[str] = None
    ancho_m: Optional[float] = Field(default=None, ge=cfg.MIN_MACHINE_WIDTH_M, allow_inf_nan=False)
    rumbo_grados: Optional[float] = Field(default=None, ge=0, lt=360, allow_inf_nan=False)
    linea_ab: Optional[dict] = None
    direccion_fija: bool = False
    producto: Optional[str] = None
    dosis: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    unidad: Optional[str] = None
    uniforme: bool = True  # labor igual en todo el ensayo: no condiciona el ancho de franja
    geometria: Optional[dict] = None


class ChatRequest(BaseModel):
    mensaje: str = Field(min_length=1, max_length=2000)


class Producer(BaseModel):
    model_config = ConfigDict(extra="allow")
    nombre: Optional[str] = None
    maquinas: list[Maquina] = []
    ancho_cabezal_m: Optional[float] = Field(default=None, ge=cfg.MIN_MACHINE_WIDTH_M, allow_inf_nan=False)
    lotes: list[str] = []
    practicas: dict = {}


def _trial_or_404(trial_id):
    try:
        return store.get_trial(trial_id)
    except store.NotFound:
        raise DemeterError(404, "ensayo-no-encontrado", "No existe ese ensayo",
                           f"No hay un ensayo con id '{trial_id}'.", fix="Creá uno con POST /trials.")


def _with_chat(trial):
    return {**trial, "chat": store.read_chat(trial["id"])}


@app.get("/trials/schema")
def trial_schema():
    """Campos del ensayo para armar el formulario (mismos nombres que escenario.json)."""
    return {"campos": Escenario.model_json_schema(), "origenes": list(store.SOURCES)}


@app.post("/trials", status_code=201)
def create_trial(req: TrialCreate):
    if req.lote_id not in _lotes():
        raise DemeterError(404, "lote-sin-capas", "Ese lote no tiene capas preparadas",
                           f"El lote '{req.lote_id}' no existe.", fix="GET /lotes lista los disponibles.")
    campos = {}
    if req.productor_id:  # lo que el productor ya cargó en ensayos anteriores
        try:
            prod = store.get_producer(req.productor_id)
        except store.NotFound:
            raise DemeterError(404, "productor-no-encontrado", "No existe ese productor",
                               f"No hay un productor con id '{req.productor_id}'.",
                               fix="Crealo con PUT /producers/{id}.")
        if prod.get("maquinas"):
            campos["maquinas_tratamiento"] = {"value": prod["maquinas"], "source": "user"}
        if prod.get("ancho_cabezal_m"):
            campos["ancho_cabezal_m"] = {"value": prod["ancho_cabezal_m"], "source": "user"}
    if req.ejemplo_id:
        path = EXAMPLES / req.ejemplo_id / "escenario.json"
        if req.ejemplo_id not in {d.name for d in EXAMPLES.iterdir()} or not path.exists():
            raise DemeterError(404, "ejemplo-no-encontrado", "No existe ese ensayo de ejemplo",
                               f"No hay un ejemplo '{req.ejemplo_id}'.", fix="GET /ensayos-ejemplo lista los ids.")
        campos.update({k: {"value": v, "source": "file"} for k, v in _read_json(path).items()})
    return _with_chat(store.create_trial(req.lote_id, req.productor_id, campos))


@app.get("/trials/{trial_id}")
def get_trial(trial_id: str):
    return _with_chat(_trial_or_404(trial_id))


@app.patch("/trials/{trial_id}/campos")
def patch_fields(trial_id: str, req: CamposPatch):
    _trial_or_404(trial_id)
    return _with_chat(store.update_fields(trial_id, req.campos, source="user"))


@app.post("/trials/{trial_id}/campos/{campo}/confirmar")
def confirm_field(trial_id: str, campo: str):
    _trial_or_404(trial_id)
    try:
        return _with_chat(store.confirm_field(trial_id, campo))
    except store.NotFound:
        raise DemeterError(404, "campo-no-encontrado", "Ese campo no está cargado",
                           f"El ensayo no tiene el campo '{campo}'.", fix="Cargalo con PATCH /trials/{id}/campos.")


def _rumbo_ab(linea):
    """Rumbo (grados desde el norte, sentido horario) de una línea AB GeoJSON."""
    coords = (linea or {}).get("coordinates") or []
    if (linea or {}).get("type") != "LineString" or len(coords) < 2:
        raise DemeterError(422, "linea-ab-invalida", "La línea AB no es válida",
                           "La línea AB tiene que ser un LineString con al menos dos puntos.",
                           fix="Dibujá la línea AB con dos puntos sobre el lote.")
    (lon1, lat1), (lon2, lat2) = coords[0][:2], coords[-1][:2]
    return Geod(ellps="WGS84").inv(lon1, lat1, lon2, lat2)[0] % 360


@app.post("/trials/{trial_id}/labores", status_code=201)
def add_labor(trial_id: str, req: Labor):
    _trial_or_404(trial_id)
    labor = req.model_dump(exclude_none=True)
    if req.linea_ab is not None and req.rumbo_grados is None:
        labor["rumbo_grados"] = round(_rumbo_ab(req.linea_ab), 1)
    if "rumbo_grados" in labor:  # el motor mide desde el este, en [0, 180)
        labor["direccion_grados"] = round((90 - labor["rumbo_grados"]) % 180, 1)
    if req.direccion_fija and "direccion_grados" not in labor:
        raise DemeterError(422, "falta-direccion", "Falta la dirección fija",
                           "Marcaste la dirección como fija pero no cargaste el rumbo ni la línea AB.",
                           fix="Mandá 'rumbo_grados' o 'linea_ab'.")
    return store.add_labor(trial_id, labor)


HIST_COLUMNS = ("lat", "lon", "rinde")


@app.post("/trials/{trial_id}/historicos")
async def upload_historicos(trial_id: str, request: Request):
    """Mapa de rinde histórico en CSV (lat, lon, rinde; opcional campania). Cuerpo = el CSV."""
    trial = _trial_or_404(trial_id)
    text = (await request.body()).decode("utf-8-sig", errors="replace")
    try:
        df = pd.read_csv(io.StringIO(text), sep=None, engine="python")  # coma o punto y coma
    except Exception:
        raise DemeterError(422, "csv-ilegible", "No se pudo leer el CSV",
                           "El archivo no parece un CSV.", fix="Exportá el mapa de rinde como CSV con encabezados.")
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in HIST_COLUMNS if c not in df.columns]
    if missing:
        raise DemeterError(422, "csv-faltan-columnas", "Faltan columnas en el CSV",
                           f"Faltan las columnas: {', '.join(missing)}. Están: {', '.join(df.columns)}.",
                           fix="El CSV tiene que tener columnas lat, lon y rinde.")
    for c in HIST_COLUMNS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    n_total = len(df)
    df = df.dropna(subset=list(HIST_COLUMNS))
    if df.empty:
        raise DemeterError(422, "csv-sin-datos", "El CSV no tiene datos numéricos",
                           "Ninguna fila tiene lat, lon y rinde numéricos.", fix="Revisá el separador decimal.")
    advertencias = []
    # Argentina: lat entre -55 y -21, lon entre -74 y -53; si está al revés, se invirtieron
    if df["lat"].between(-74, -53).mean() > 0.9 and df["lon"].between(-55, -21).mean() > 0.9:
        df[["lat", "lon"]] = df[["lon", "lat"]].to_numpy()
        advertencias.append({"codigo": "lat-lon-invertidas", "mensaje":
                             "Las columnas lat y lon parecían invertidas; se dieron vuelta."})
    folder, _ = _lotes()[trial["lote_id"]]
    lote = _lote_geom(folder, trial["lote_id"])
    inside = shapely.contains_xy(lote, df["lon"].to_numpy(), df["lat"].to_numpy())
    if inside.mean() < 0.5:
        advertencias.append({"codigo": "historico-fuera-del-lote", "mensaje":
                             f"Solo {inside.mean():.0%} de los puntos cae dentro del lote. ¿Es el mapa de este lote?"})
    d = df[inside] if inside.any() else df
    campanias = sorted(map(str, d["campania"].dropna().unique())) if "campania" in d.columns else []
    resumen = {"puntos": int(len(d)), "filas_descartadas": int(n_total - len(d)),
               "rinde_medio_kg_ha": round(float(d["rinde"].mean())),
               "cv_pct": round(float(d["rinde"].std() / d["rinde"].mean() * 100), 1) if len(d) > 1 else None,
               "campanias": campanias, "fuente": "mapa_de_rinde", "advertencias": advertencias}
    store.set_historicos(trial_id, text, resumen)
    return resumen


@app.post("/trials/{trial_id}/design")
def design_trial(trial_id: str):
    """Diseña con lo cargado en el ensayo (formulario + asistente + labores)."""
    trial = _trial_or_404(trial_id)
    try:
        esc = Escenario.model_validate(store.escenario_from_trial(trial))
    except ValidationError as e:
        campos = sorted({str(err["loc"][0]) for err in e.errors()})
        raise DemeterError(422, "ensayo-incompleto", "Faltan datos del ensayo",
                           f"Faltan o están mal estos campos: {', '.join(campos)}.",
                           fix="Completalos en el formulario o con el asistente.")
    if esc.semilla is None:  # la semilla queda registrada para poder reproducir el sorteo
        esc.semilla = random.randint(1, 2**31 - 1)
    soil_dir = store.trial_file(trial_id, "suelo") if trial.get("suelo") else None
    out = _design(trial["lote_id"], esc, soil_dir)
    store.set_section(trial_id, "diseno", {"escenario": esc.model_dump(exclude_none=True), **out},
                      clear=("informe",))
    return out


class TrialAnalyzeRequest(BaseModel):
    cosecha: Cosecha = Cosecha()
    precios: Precios = Precios()
    regla_outliers: Literal["iqr", "sd2"] = "iqr"
    modo_semaforo: Literal["A", "B"] = "B"
    zonas_excluidas: Optional[dict] = None


@app.post("/trials/{trial_id}/analyze")
def analyze_trial(trial_id: str, req: TrialAnalyzeRequest):
    """Analiza el último diseño guardado del ensayo y guarda el informe."""
    trial = _trial_or_404(trial_id)
    diseno = trial.get("diseno")
    if not diseno or diseno.get("bloqueado"):
        raise DemeterError(409, "ensayo-sin-diseno", "El ensayo no tiene un diseño válido",
                           "Todavía no hay un diseño sin errores para analizar.",
                           fix="Generá el diseño con POST /trials/{id}/design y resolvé los errores.")
    out = analyze(AnalyzeRequest(escenario=Escenario.model_validate(diseno["escenario"]),
                                 franjas=diseno["franjas"], **req.model_dump()))
    store.set_section(trial_id, "informe", {"pedido": req.model_dump(), "resultado": out})
    return out


@app.get("/plantilla-suelo")
def soil_template():
    return FileResponse(SOIL_TEMPLATE, filename="plantilla_analisis_suelo.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


SOIL_OUTPUTS = ("suelo_capas.tif", "suelo_muestras.geojson", "suelo_reporte.json")


@app.post("/trials/{trial_id}/suelo")
async def upload_soil(trial_id: str, request: Request):
    """Análisis de suelo con la plantilla de Excel (GET /plantilla-suelo). Cuerpo = el .xlsx."""
    trial = _trial_or_404(trial_id)
    body = await request.body()
    if not body.startswith(b"PK"):  # todo .xlsx es un zip
        raise DemeterError(422, "suelo-ilegible", "No se pudo leer el análisis de suelo",
                           "El archivo no es un Excel .xlsx.", fix="Usá la plantilla de GET /plantilla-suelo.")
    folder, kmz = _lotes()[trial["lote_id"]]
    out_dir = store.trial_file(trial_id, "suelo")
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in SOIL_OUTPUTS:  # que no quede nada de una carga anterior
        (out_dir / f).unlink(missing_ok=True)
    xlsx = out_dir / "analisis.xlsx"
    xlsx.write_bytes(body)
    try:
        reporte = soil_analysis.load(kmz, xlsx, folder, out=out_dir)
    except (ValueError, KeyError, zipfile.BadZipFile) as e:
        store.set_section(trial_id, "suelo", None, clear=("diseno", "informe"))
        raise DemeterError(422, "suelo-ilegible", "No se pudo leer el análisis de suelo",
                           f"La planilla no tiene la hoja 'Muestras' con el formato de la plantilla ({e}).",
                           fix="Usá la plantilla de GET /plantilla-suelo sin cambiar los encabezados.")
    bloquea = [i for i in reporte["avisos"] if i["nivel"] == "bloquea"]
    if bloquea:
        store.set_section(trial_id, "suelo", None, clear=("diseno", "informe"))
        raise DemeterError(422, bloquea[0]["codigo"], "El análisis de suelo no se puede usar",
                           " ".join(i["mensaje"] for i in bloquea),
                           fix="Corregí la planilla: columnas de la plantilla y coordenadas dentro del lote.")
    muestras = json.loads((out_dir / "suelo_muestras.geojson").read_text(encoding="utf-8"))
    resumen = {**json.loads(json.dumps(reporte, default=float)), "muestras": muestras}
    store.set_section(trial_id, "suelo", resumen, clear=("diseno", "informe"))
    return resumen


@app.post("/trials/{trial_id}/chat")
def chat(trial_id: str, req: ChatRequest):
    _trial_or_404(trial_id)
    try:
        return assistant.chat(trial_id, req.mensaje)
    except assistant.AssistantUnavailable as e:
        raise DemeterError(503, "asistente-no-disponible", "El asistente no está disponible",
                           "El asistente no está disponible; seguí con el formulario.",
                           fix="Completá los datos en el formulario.", retry=e.retry)


@app.get("/producers/{producer_id}")
def get_producer(producer_id: str):
    try:
        return store.get_producer(producer_id)
    except store.NotFound:
        raise DemeterError(404, "productor-no-encontrado", "No existe ese productor",
                           f"No hay un productor con id '{producer_id}'.", fix="Crealo con PUT /producers/{id}.")


@app.put("/producers/{producer_id}")
def put_producer(producer_id: str, req: Producer):
    try:
        return store.save_producer(producer_id, req.model_dump(mode="json"))
    except store.NotFound:
        raise DemeterError(422, "id-invalido", "Id de productor inválido",
                           "El id tiene que ser de 32 caracteres hexadecimales.", fix="Generá uno con uuid4().hex.")


@app.get("/", include_in_schema=False)
def landing():
    """Landing pública; la app vive en /app."""
    return FileResponse(ROOT / "frontend/landing.html")


@app.get("/app", include_in_schema=False)
def app_page():
    return FileResponse(ROOT / "frontend/index.html")


@app.get("/app/", include_in_schema=False)
def app_page_slash():
    return RedirectResponse("/app", status_code=308)


if (ROOT / "frontend").is_dir():  # el frontend (Nico) se sirve desde la misma app
    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
