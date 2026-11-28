import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

import backend.app as api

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
    assert out["titular"]["estado"] in api.report.__globals__["STATES"]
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


def test_unexpected_error_returns_id_and_logs(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("falla de prueba")
    monkeypatch.setattr(api, "simulate", boom)
    ex = _example("soja_fungicida")
    r = TestClient(api.app, raise_server_exceptions=False).post(
        "/analyze", json={"escenario": ex["escenario"], "franjas": ex["franjas"]})
    body = _problem(r, 500, "error-interno")
    assert body["retry"] is True
    log = (Path(api.__file__).parents[1] / "logs/errores.log").read_text(encoding="utf-8")
    assert f"id={body['id']}" in log and "falla de prueba" in log
