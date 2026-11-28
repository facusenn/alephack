"""Red de expertos por zona: búsqueda por distancia y especialidad, y el experto que resuelve
cada advertencia (decisión 7B: el experto aparece junto a la advertencia que lo motiva)."""
import json
import math
from pathlib import Path

EXPERTS_FILE = Path(__file__).parents[1] / "data/sample/expertos.json"
SPECIALTIES = ("laboratorio_suelo", "agronomo", "drone", "fenotipado", "calicatas", "contratista_dosis_variable")

# advertencia (código del motor o de validate) -> especialidad que la resuelve
WARNING_SPECIALTY = {
    "sin-analisis-suelo": "laboratorio_suelo",
    "sin-p-bray": "laboratorio_suelo",
    "p-bray-alto": "laboratorio_suelo",
    "bloque-en-bajo": "agronomo",
    "bloques-en-bajo-n": "agronomo",
    "bloque-baja-calidad": "agronomo",
    "bloque-desbalance-manejo": "agronomo",
    "sin-mapas-rinde": "drone",
}


def _load():
    return json.loads(EXPERTS_FILE.read_text(encoding="utf-8"))


def distance_km(lat1, lon1, lat2, lon2):
    """Haversine."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def search(lat, lon, specialty=None, max_km=None):
    """Expertos que llegan a (lat, lon): dentro de su radio de servicio (y de max_km si se pide),
    ordenados por distancia."""
    out = []
    for e in _load():
        if specialty and specialty not in e["especialidades"]:
            continue
        d = distance_km(lat, lon, e["lat"], e["lon"])
        if d <= e["radio_km"] and (max_km is None or d <= max_km):
            out.append({**e, "distancia_km": round(d, 1)})
    return sorted(out, key=lambda e: e["distancia_km"])


def attach_to_warnings(items, lat, lon):
    """Agrega 'experto' (el más cercano que llega) a cada advertencia que un experto resuelve."""
    for it in items:
        spec = WARNING_SPECIALTY.get(it.get("codigo"))
        found = search(lat, lon, spec) if spec else []
        if found:
            e = found[0]
            it["experto"] = {k: e[k] for k in ("id", "nombre", "distancia_km", "tarifa_orientativa", "contacto")}
            it["experto"]["especialidad"] = spec
    return items
