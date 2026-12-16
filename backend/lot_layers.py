"""Ambientación real de un lote marcado por el productor, en segundo plano.

Corre el mismo pipeline que armó el lote demo (backend/README.md › Pipeline) sobre el contorno marcado:
  1. sentinel_ndvi.py     NDVI fecha por fecha de la última campaña (Planetary Computer, sin credenciales)
  2. gee_terrain_soil.py  relieve FABDEM y suelo SoilGrids (Earth Engine)
  3. gee_climate_ndvi.py  clima desde 1991 y NDVI de pico de cada campaña (Earth Engine)
  4. zoning.py            ambientación, exclusiones, grupos de manejo y zonas

Los scripts se ejecutan dentro del mismo proceso (runpy), de a un lote por vez: en el plan gratuito de
Render (512 MB) un proceso aparte con rasterio y numpy no entra. Si Earth Engine no está configurado o
algo falla, el diseño sigue funcionando "a ciegas" (blind_lot.py).
"""
import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend import blind_lot

ENGINE = Path(__file__).parent / "engine"
CACHE = Path(tempfile.gettempdir()) / "demeter_ambientacion"
STEPS = [
    ("sentinel_ndvi.py", "Bajando las imágenes satelitales de la última campaña"),
    ("gee_terrain_soil.py", "Bajando el relieve y el suelo"),
    ("gee_climate_ndvi.py", "Bajando el clima y el NDVI de las campañas anteriores"),
    ("zoning.py", "Armando los ambientes del lote"),
]
READY_FILES = ("capas_zonificacion.tif", "fabdem_y_pendiente.tif", "zonas.geojson")
RETRY_AFTER_S = 120


def _step_done(script, d):
    """Un paso que ya dejó sus salidas no se repite al reintentar (bajar imágenes es lo lento)."""
    if script == "sentinel_ndvi.py":
        return any(d.glob("ndvi_20*.tif"))
    if script == "gee_terrain_soil.py":
        return (d / "fabdem_y_pendiente.tif").exists()
    if script == "gee_climate_ndvi.py":
        return (d / "clima_mensual.csv").exists() and any((d / "ndvi_campanias").glob("ndvi_pico_*.tif"))
    return False

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ambientacion")
_running = set()
_lock = threading.Lock()


def configured():
    return bool(os.environ.get("GEE_SERVICE_ACCOUNT_KEY") or os.environ.get("GEE_PROJECT"))


def folder_for(key):
    return CACHE / key


def is_ready(key):
    d = folder_for(key)
    return all((d / f).exists() for f in READY_FILES)


def _status_path(key):
    return folder_for(key) / "estado.json"


def _write_status(key, **st):
    p = _status_path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def status(key):
    """Estado público: no_disponible | pendiente | calculando | listo | error."""
    base = {"id": key, "pasos_total": len(STEPS)}
    if is_ready(key):
        return {**base, "estado": "listo", "paso": len(STEPS), **_summary(key)}
    p = _status_path(key)
    st = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    if st.get("estado") == "calculando" and key not in _running:
        st = {}  # el servidor se reinició a mitad de camino
    if not st:
        if not configured():
            return {**base, "estado": "no_disponible",
                    "mensaje": "La ambientación satelital no está configurada en este servidor."}
        return {**base, "estado": "pendiente", "paso": 0}
    st.pop("log", None)
    return {**base, **st}


def start(contorno):
    """Valida el contorno y, si hace falta, encola la ambientación. Devuelve el estado."""
    geom = blind_lot.polygon_from_geojson(contorno)
    key = blind_lot.lot_key(geom)
    d = folder_for(key)
    st = status(key)
    if st["estado"] in ("listo", "calculando", "no_disponible"):
        return st
    if st["estado"] == "error" and time.time() - st.get("t", 0) < RETRY_AFTER_S:
        return st  # no reintentar en loop
    d.mkdir(parents=True, exist_ok=True)
    outline = d / "lote.geojson"
    outline.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": blind_lot.mapping(geom)}]}), encoding="utf-8")
    with _lock:
        if key in _running:
            return status(key)
        _running.add(key)
    _write_status(key, estado="calculando", paso=0, mensaje=STEPS[0][1], t=time.time())
    _pool.submit(_run, key, outline, d)
    return status(key)


def _run(key, outline, d):
    log = []
    script = "-"
    try:
        for i, (script, label) in enumerate(STEPS):
            _write_status(key, estado="calculando", paso=i, mensaje=label, t=time.time())
            if _step_done(script, d):
                continue
            out = _run_script(script, [str(outline), str(d)])
            log.append(f"## {script}\n{out[-4000:]}")
        if not is_ready(key):
            raise RuntimeError("El pipeline terminó sin generar las capas.")
        _write_status(key, estado="listo", paso=len(STEPS), t=time.time())
    except BaseException as err:  # noqa: BLE001 - SystemExit de los scripts incluido
        log.append(traceback.format_exc())
        full = "\n".join(log)
        print(f"[ambientacion {key}] falló en {script}:\n{full[-8000:]}", file=sys.__stderr__, flush=True)
        _write_status(key, estado="error", t=time.time(), log=full[-20000:], paso_fallido=script,
                      mensaje="No se pudo calcular la ambientación de este lote. El diseño se hace a ciegas.",
                      detalle=str(err)[:300])
    finally:
        with _lock:
            _running.discard(key)


_argv_lock = threading.Lock()


def _run_script(script, args):
    """Ejecuta un script del motor como __main__ con sus argumentos y devuelve lo que imprimió."""
    buf = io.StringIO()
    with _argv_lock:
        old_argv = sys.argv
        sys.argv = [str(ENGINE / script), *args]
        try:
            with contextlib.redirect_stdout(buf):
                runpy.run_path(str(ENGINE / script), run_name="__main__")
        except SystemExit as e:
            if e.code not in (None, 0):
                raise RuntimeError(f"{script}: {e.code}") from e
        finally:
            sys.argv = old_argv
    return buf.getvalue()


def _summary(key):
    """Datos cortos para mostrarle al productor qué se encontró."""
    d = folder_for(key)
    out = {}
    try:
        out["zonas"] = json.loads((d / "zonas.geojson").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    try:
        r = json.loads((d / "zonificacion_resumen.json").read_text(encoding="utf-8"))
        camps = r.get("campanias", [])
        out["resumen"] = {
            "campanias": len(camps),
            "secas": sum(1 for c in camps if c.get("tipo") == "seco"),
            "zonas_ha": r.get("zonas_ha") or r.get("ha_por_zona"),
            "exclusiones_ha": round(sum(e.get("ha", 0) for e in r.get("exclusiones", [])), 1),
        }
    except Exception:  # noqa: BLE001
        pass
    return out
