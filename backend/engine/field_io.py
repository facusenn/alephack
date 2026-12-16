"""Field boundary readers (KMZ, KML, GeoJSON) and shared helpers."""
import json
import os
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from shapely.geometry import Polygon, shape

KML_NS = {"k": "http://www.opengis.net/kml/2.2"}


def _polygon_from_kml(text):
    root = ET.fromstring(text)
    coords_text = root.find(".//k:Polygon//k:coordinates", KML_NS).text
    pts = [tuple(map(float, c.split(",")[:2])) for c in coords_text.split()]
    return Polygon(pts)


def read_kmz_polygon(path):
    """Return the first polygon of a KMZ, KML or GeoJSON file as a shapely Polygon in EPSG:4326."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".kmz":
        with zipfile.ZipFile(path) as z:
            kml_name = next(n for n in z.namelist() if n.endswith(".kml"))
            return _polygon_from_kml(z.read(kml_name))
    if suffix == ".kml":
        return _polygon_from_kml(path.read_bytes())
    data = json.loads(path.read_text(encoding="utf-8"))
    geom = data["features"][0]["geometry"] if data.get("type") == "FeatureCollection" else data
    return shape(geom)


def gee_project():
    project = os.environ.get("GEE_PROJECT")
    if not project:
        key = _service_account_key()
        project = key.get("project_id") if key else None
    if not project:
        raise SystemExit("Definí la variable de entorno GEE_PROJECT con el proyecto de Google Cloud habilitado para Earth Engine.")
    return project


def _service_account_key():
    """Clave JSON de la cuenta de servicio, si está en GEE_SERVICE_ACCOUNT_KEY (texto JSON o ruta)."""
    raw = os.environ.get("GEE_SERVICE_ACCOUNT_KEY", "").strip()
    if not raw:
        return None
    if not raw.startswith("{"):
        raw = Path(raw).read_text(encoding="utf-8")
    return json.loads(raw)


def gee_init():
    """Inicializa Earth Engine: con cuenta de servicio en el servidor, o con las credenciales de gcloud en local."""
    import ee
    key = _service_account_key()
    if key:
        creds = ee.ServiceAccountCredentials(key["client_email"], key_data=json.dumps(key))
        ee.Initialize(creds, project=gee_project())
    else:
        ee.Initialize(project=gee_project())


def last_campaign(today=None):
    """Última campaña con el pico (dic-mar) terminado. Campaña 2025 = siembra primavera 2025, pico dic 2025-mar 2026."""
    import datetime as _dt
    today = today or _dt.date.today()
    return today.year - 1 if today.month >= 4 else today.year - 2


def current_season_range(today=None):
    """Ventana sep-may de la última campaña completa, para el NDVI fecha por fecha."""
    y = last_campaign(today)
    return f"{y}-09-01/{y + 1}-05-31"


def relative_position(point, bounds):
    """Coarse position of a point inside a bounding box, in producer language (norte, centro-este, ...)."""
    minx, miny, maxx, maxy = bounds
    fx = (point.x - minx) / (maxx - minx)
    fy = (point.y - miny) / (maxy - miny)
    ns = "sur" if fy < 1 / 3 else "norte" if fy > 2 / 3 else ""
    ew = "oeste" if fx < 1 / 3 else "este" if fx > 2 / 3 else ""
    if not ns and not ew:
        return "centro"
    if not ns:
        return f"centro-{ew}"
    if not ew:
        return ns
    return {"norte": "nor", "sur": "sur"}[ns] + ew
