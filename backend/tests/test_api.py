import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

import backend.app as api
from backend.analyze import STATES

EX = Path(__file__).parents[2] / "data/sample/ensayos_ejemplo"
client = TestClient(api.app)


def _example(case):
    return {n: json.loads((EX / case / f).read_text(encoding="utf-8"))
            for n, f in (("escenario", "escenario.json"), ("franjas", "franjas.geojson"))}


def _problem(r, status, code):
    assert r.status_code == status
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["type"] == f"demeter/{code}" and body["detail"] and "fix" in body
    return body


@pytest.fixture(scope="module")
def designed():
    esc = _example("maiz_hibridos")["escenario"]
    r = client.post("/design", json={"lote_id": "lote_demo", "escenario": esc})
    assert r.status_code == 200
    return esc, r.json()


def test_lotes_lists_demo_field():
    lotes = client.get("/lotes").json()
    assert [l["lote_id"] for l in lotes] == ["lote_demo"]
    assert 85 <= lotes[0]["ha"] <= 100 and lotes[0]["zonas"]["features"]


def test_example_trials():
    ids = {e["id"] for e in client.get("/ensayos-ejemplo").json()}
    assert {"maiz_hibridos", "soja_fungicida", "maiz_nutreo_n"} <= ids


def test_design_runs_engine(designed):
    _, body = designed
    assert body["bloqueado"] is False
    assert len(body["franjas"]["features"]) == 12
    assert body["propuesta"]["ancho_franja_m"] > 0
    items = body["validacion"]["errores"] + body["validacion"]["advertencias"] + body["validacion"]["info"]
    assert items and all(i["codigo"] != "sin-codigo" for i in items)


def test_design_blocked_by_scenario_is_a_result_not_an_error():
    esc = {**_example("maiz_hibridos")["escenario"], "repeticiones": 2}
    body = client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}).json()
    assert body["bloqueado"] is True and body["franjas"]["features"] == []
    assert "repeticiones-insuficientes" in {e["codigo"] for e in body["validacion"]["errores"]}


def test_design_unknown_field_and_bad_body():
    esc = _example("maiz_hibridos")["escenario"]
    _problem(client.post("/design", json={"lote_id": "otro", "escenario": esc}), 404, "lote-sin-capas")
    body = _problem(client.post("/design", json={"lote_id": "lote_demo", "escenario": {"objetivo": "general"}}),
                    422, "pedido-invalido")
    assert "nombre" in body["detail"]


def test_design_fertilization_needs_detail():
    esc = {**_example("maiz_hibridos")["escenario"], "objetivo": "fertilizacion_n"}
    _problem(client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}), 422,
             "falta-detalle-tratamientos")


def test_analyze_on_designed_trial(designed):
    esc, d = designed
    r = client.post("/analyze", json={"escenario": esc, "franjas": d["franjas"],
                                      "precios": {"grano_usd_t": 180, "costo_extra_usd_ha": {"Híbrido A": 25}}})
    assert r.status_code == 200
    out = r.json()
    assert out["titular"]["estado"] in STATES
    assert {c["tratamiento"] for c in out["contrastes"]} == {"Híbrido A", "Híbrido B"}
    lim = out["limpieza"]
    assert sum(lim["motivos"].values()) == lim["total"] - lim["limpios"]
    assert all(f["properties"]["rinde_kg_ha"] for f in out["franjas"]["features"])
    assert 0 < len(out["puntos"]["features"]) <= api.MAX_POINTS_OUT
    assert out["franja_unica"]["n_comparaciones"] == 16 and "efecto_real_kg_ha" in out["franja_unica"]


def test_analyze_excluded_zone_can_block_report(designed):
    esc, d = designed
    blocks_1_2 = [f for f in d["franjas"]["features"] if f["properties"]["bloque"] in (1, 2)]
    zone = unary_union([shape(f["geometry"]) for f in blocks_1_2]).buffer(0.0002)
    out = client.post("/analyze", json={"escenario": esc, "franjas": d["franjas"], "zonas_excluidas": {
        "type": "FeatureCollection", "features": [{"type": "Feature", "geometry": mapping(zone), "properties": {}}]}}).json()
    assert out["limpieza"]["motivos"]["zona_excluida"] > 0
    assert out["titular"]["estado"] == "bloqueado"
    assert any(w["codigo"] == "franja-vacia" for w in out["advertencias"])


def test_analyze_uses_crop_base_yield():
    ex = _example("soja_fungicida")
    out = client.post("/analyze", json={"escenario": {**ex["escenario"], "cultivo": "soja"},
                                        "franjas": ex["franjas"]}).json()
    rindes = [f["properties"]["rinde_kg_ha"] for f in out["franjas"]["features"]]
    assert 2500 < sum(rindes) / len(rindes) < 4500
    assert out["precio_grano_usd_t"] == 300


def test_analyze_rejects_mismatched_strips():
    ex = _example("soja_fungicida")
    _problem(client.post("/analyze", json={"escenario": _example("maiz_hibridos")["escenario"],
                                           "franjas": ex["franjas"]}), 422, "franjas-no-coinciden")


def test_unexpected_error_returns_id_and_logs(monkeypatch, tmp_path):
    import logging

    import backend.errors as errors
    log = logging.getLogger("demeter.errores")
    saved = log.handlers[:]
    log.handlers.clear()
    monkeypatch.setattr(errors, "LOG_DIR", tmp_path)  # no escribir en el logs/ real del repo

    def boom(*a, **k):
        raise RuntimeError("falla de prueba")
    monkeypatch.setattr(api, "simulate", boom)
    ex = _example("soja_fungicida")
    r = TestClient(api.app, raise_server_exceptions=False).post(
        "/analyze", json={"escenario": ex["escenario"], "franjas": ex["franjas"]})
    body = _problem(r, 500, "error-interno")
    assert body["retry"] is True
    assert r.headers["access-control-allow-origin"] == "*"
    for h in log.handlers:
        h.close()
    text = (tmp_path / "errores.log").read_text(encoding="utf-8")
    log.handlers[:] = saved
    assert f"id={body['id']}" in text and "falla de prueba" in text


# ---- códigos de error y validaciones (revisión /review D2/D4): cada código tiene su test ----

def _analyze_body(case="soja_fungicida", **over):
    ex = _example(case)
    return {"escenario": ex["escenario"], "franjas": ex["franjas"], **over}


def test_points_fall_inside_their_strips(designed):
    from shapely.geometry import Point
    esc, d = designed
    out = client.post("/analyze", json={"escenario": esc, "franjas": d["franjas"]}).json()
    strips = unary_union([shape(f["geometry"]) for f in d["franjas"]["features"]]).buffer(1e-5)
    assert all(strips.contains(Point(p["geometry"]["coordinates"])) for p in out["puntos"]["features"])


def test_design_missing_machines():
    esc = {**_example("maiz_hibridos")["escenario"]}
    esc.pop("ancho_aplicacion_m")
    _problem(client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}), 422, "faltan-maquinas")


def test_design_rejects_tiny_machine_width():
    esc = {**_example("maiz_hibridos")["escenario"], "ancho_cabezal_m": 0.01}
    _problem(client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}), 422, "pedido-invalido")


def test_design_blocks_repeated_treatments():
    esc = {**_example("maiz_hibridos")["escenario"]}
    esc["tratamientos"] = esc["tratamientos"] + ["híbrido a "]
    body = client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}).json()
    assert body["bloqueado"] and "tratamientos-repetidos" in {e["codigo"] for e in body["validacion"]["errores"]}


def test_design_nitrogen_detail_must_cover_every_treatment():
    esc = {**_example("maiz_nutreo_n")["escenario"]}
    esc["detalle_tratamientos"] = {k: v for k, v in esc["detalle_tratamientos"].items() if k != esc["testigo"]}
    _problem(client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}), 422, "detalle-incompleto")


@pytest.mark.parametrize("case", ["fertilizacion_p", "maiz_densidad"])
def test_every_example_can_be_designed(case):
    esc = _example(case)["escenario"]
    body = client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}).json()
    assert body["bloqueado"] is False, body["validacion"]["errores"]


def test_analyze_empty_strips():
    _problem(client.post("/analyze", json=_analyze_body(franjas={"type": "FeatureCollection", "features": []})),
             422, "franjas-vacias")


def test_analyze_without_control():
    body = _analyze_body()
    body["escenario"] = {**body["escenario"], "tratamientos": ["Fungicida", "Otro"]}
    for f in body["franjas"]["features"]:
        f["properties"]["tratamiento"] = "Fungicida" if f["properties"]["tratamiento"] == "Fungicida" else "Otro"
    _problem(client.post("/analyze", json=body), 422, "falta-testigo")


def test_analyze_rejects_unknown_cost_keys():
    _problem(client.post("/analyze", json=_analyze_body(precios={"costo_extra_usd_ha": {"fungicida ": 30}})),
             422, "costo-tratamiento-desconocido")


def test_analyze_rejects_malformed_strips():
    body = _analyze_body()
    del body["franjas"]["features"][0]["properties"]["bloque"]
    _problem(client.post("/analyze", json=body), 422, "franjas-invalidas")


def test_analyze_caps_strip_count(monkeypatch):
    monkeypatch.setattr(api.cfg, "MAX_STRIPS", 3)
    _problem(client.post("/analyze", json=_analyze_body()), 422, "demasiadas-franjas")


def test_analyze_caps_total_strip_length(monkeypatch):
    monkeypatch.setattr(api.cfg, "MAX_TOTAL_STRIP_M", 100)
    _problem(client.post("/analyze", json=_analyze_body()), 422, "franjas-demasiado-largas")


def test_analyze_rejects_non_polygon_zone():
    zone = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
                                                      "geometry": {"type": "Point", "coordinates": [0, 0]}}]}
    _problem(client.post("/analyze", json=_analyze_body(zonas_excluidas=zone)), 422, "zonas-invalidas")


def test_analyze_warns_when_zone_misses_the_trial():
    far = {"type": "Polygon", "coordinates": [[[0, 0], [0, 1e-3], [1e-3, 1e-3], [1e-3, 0], [0, 0]]]}
    out = client.post("/analyze", json=_analyze_body(zonas_excluidas={
        "type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": far}]})).json()
    assert out["limpieza"]["motivos"]["zona_excluida"] == 0
    assert any(w["codigo"] == "zona-excluida-fuera-del-ensayo" for w in out["advertencias"])


def test_excluding_one_strip_removes_all_its_points():
    body = _analyze_body()
    strip = body["franjas"]["features"][0]
    out = client.post("/analyze", json={**body, "zonas_excluidas": {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": strip["geometry"]}]}}).json()
    first = out["franjas"]["features"][0]["properties"]
    assert first["puntos_limpios"] == 0 and first["problema"] == "franja-vacia"


def test_body_too_large(monkeypatch):
    monkeypatch.setattr(api.cfg, "MAX_BODY_BYTES", 100)
    _problem(client.post("/analyze", json=_analyze_body()), 413, "pedido-muy-grande")


def test_unknown_route_is_problem_json():
    _problem(client.get("/analyz"), 404, "no-encontrado")  # GET: con frontend/ montado, un POST desconocido da 405


# ---------- lote marcado por el productor (diseño a ciegas) ----------

OWN_LOT = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {
    "type": "Polygon", "coordinates": [[[-62.105, -32.690], [-62.097, -32.6905], [-62.0965, -32.6975],
                                        [-62.1055, -32.6970], [-62.105, -32.690]]]}}]}
OWN_TRIAL = {"nombre": "Mi ensayo", "objetivo": "general", "cultivo": "soja",
             "tratamientos": ["Lo de siempre", "Inoculante X"], "testigo": "Lo de siempre", "repeticiones": 4,
             "maquinas_tratamiento": [{"nombre": "sembradora", "ancho_m": 10.5, "voleo": False}],
             "ancho_cabezal_m": 9.1, "semilla": 7}


def test_design_own_lot_is_blind_but_works():
    r = client.post("/design", json={"contorno": OWN_LOT, "escenario": OWN_TRIAL})
    assert r.status_code == 200
    d = r.json()
    assert d["bloqueado"] is False
    codes = [a["codigo"] for a in d["validacion"]["advertencias"]]
    assert codes[0] == "diseno-a-ciegas"
    assert "sin-mapas-rinde" not in [i["codigo"] for i in d["validacion"]["info"]]
    assert {f["properties"]["tratamiento"] for f in d["franjas"]["features"]} == set(OWN_TRIAL["tratamientos"])
    assert len(d["propuesta"]["bloques"]) == 4
    # el análisis funciona igual sobre esas franjas
    a = client.post("/analyze", json={"escenario": OWN_TRIAL, "franjas": d["franjas"]})
    assert a.status_code == 200 and a.json()["titular"]["estado"]


def test_design_own_lot_too_small():
    tiny = {"type": "Polygon", "coordinates": [[[-62.1, -32.69], [-62.0999, -32.69], [-62.0999, -32.6901], [-62.1, -32.69]]]}
    _problem(client.post("/design", json={"contorno": tiny, "escenario": OWN_TRIAL}), 422, "contorno-invalido")


def test_design_unknown_lot_without_outline_still_404():
    _problem(client.post("/design", json={"lote_id": "otro", "escenario": OWN_TRIAL}), 404, "lote-sin-capas")


# ---------- ambientación satelital de lotes propios (lot_layers.py) ----------

ROOT = Path(__file__).parents[2]


def _demo_outline():
    import json as _json
    gj = _json.loads((ROOT / "data/sample/lote_demo/lote_demo.geojson").read_text(encoding="utf-8"))
    return gj


def test_own_lot_not_configured(monkeypatch):
    monkeypatch.delenv("GEE_SERVICE_ACCOUNT_KEY", raising=False)
    monkeypatch.delenv("GEE_PROJECT", raising=False)
    r = client.post("/lotes/propio", json={"contorno": OWN_LOT})
    assert r.status_code == 200 and r.json()["estado"] == "no_disponible"


def test_own_lot_uses_real_layers_when_ready(monkeypatch, tmp_path):
    import shutil
    from backend import blind_lot, lot_layers
    monkeypatch.setattr(lot_layers, "CACHE", tmp_path)
    outline = _demo_outline()
    key = blind_lot.lot_key(blind_lot.polygon_from_geojson(outline))
    d = lot_layers.folder_for(key)
    d.mkdir(parents=True)
    for f in ("capas_zonificacion.tif", "fabdem_y_pendiente.tif", "zonas.geojson"):
        shutil.copy(ROOT / "data/sample/lote_demo" / f, d / f)
    (d / "lote.geojson").write_text(__import__("json").dumps(outline), encoding="utf-8")
    assert client.get(f"/lotes/propio/{key}").json()["estado"] == "listo"
    r = client.post("/design", json={"contorno": outline, "escenario": OWN_TRIAL}).json()
    assert r["bloqueado"] is False
    assert "diseno-a-ciegas" not in [a["codigo"] for a in r["validacion"]["advertencias"]]


def test_own_lot_pipeline_runs_in_background(monkeypatch, tmp_path):
    import time as _time
    from backend import lot_layers
    engine = tmp_path / "engine"
    engine.mkdir()
    fake = ("import sys, pathlib\nd = pathlib.Path(sys.argv[2])\n"
            "for f in ('capas_zonificacion.tif', 'fabdem_y_pendiente.tif', 'zonas.geojson'):\n"
            "    (d / f).write_text('x') if 'zoning' in sys.argv[0] else None\n")
    for script, _ in lot_layers.STEPS:
        (engine / script).write_text(fake, encoding="utf-8")
    monkeypatch.setattr(lot_layers, "ENGINE", engine)
    monkeypatch.setattr(lot_layers, "CACHE", tmp_path / "cache")
    monkeypatch.setenv("GEE_PROJECT", "proyecto-de-prueba")
    st = client.post("/lotes/propio", json={"contorno": OWN_LOT}).json()
    assert st["estado"] in ("calculando", "listo")
    for _ in range(50):
        st = client.get(f"/lotes/propio/{st['id']}").json()
        if st["estado"] != "calculando":
            break
        _time.sleep(0.1)
    assert st["estado"] == "listo"


def test_own_lot_pipeline_error_is_reported(monkeypatch, tmp_path):
    import time as _time
    from backend import lot_layers
    engine = tmp_path / "engine"
    engine.mkdir()
    for script, _ in lot_layers.STEPS:
        (engine / script).write_text("raise SystemExit('sin credenciales')", encoding="utf-8")
    monkeypatch.setattr(lot_layers, "ENGINE", engine)
    monkeypatch.setattr(lot_layers, "CACHE", tmp_path / "cache")
    monkeypatch.setenv("GEE_PROJECT", "proyecto-de-prueba")
    st = client.post("/lotes/propio", json={"contorno": OWN_LOT}).json()
    for _ in range(50):
        st = client.get(f"/lotes/propio/{st['id']}").json()
        if st["estado"] != "calculando":
            break
        _time.sleep(0.1)
    assert st["estado"] == "error" and "log" not in st
