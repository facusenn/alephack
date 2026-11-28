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
        raise SystemExit("Definí la variable de entorno GEE_PROJECT con el proyecto de Google Cloud habilitado para Earth Engine.")
    return project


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
