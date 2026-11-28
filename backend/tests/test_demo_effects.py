"""Efectos verdaderos de la cosecha simulada (escenario.efectos_demo)."""
from fastapi.testclient import TestClient

import backend.app as api

client = TestClient(api.app)


def _problem(r, status, code):
    assert r.status_code == status, r.text
    assert r.json()["type"] == f"demeter/{code}"
    return r.json()


def test_declared_demo_effects_override_load_order():
    from backend.simulate import demo_effects
    fx = demo_effects(["U135", "U35+N", "U35"], "U135", "maíz", {"U35+N": -650, "U35": -900, "U135": 99})
    assert fx == {"U135": 0, "U35+N": -650, "U35": -900}  # el testigo siempre 0
    assert demo_effects(["T", "A", "B"], "T", "maíz", {"B": 600}) == {"T": 0, "A": 0, "B": 600}
    assert demo_effects(["T", "A"], "T", "maíz") == {"T": 0, "A": 300}  # sin declarar: por orden


def test_every_example_declares_effects_for_its_treatments():
    for e in client.get("/ensayos-ejemplo").json():
        esc = e["escenario"]
        control = esc.get("testigo") or "Testigo"
        assert set(esc["efectos_demo"]) == set(esc["tratamientos"]) - {control}, e["id"]


def test_reduced_urea_never_beats_full_urea_in_the_demo():
    esc = next(e["escenario"] for e in client.get("/ensayos-ejemplo").json() if e["id"] == "maiz_nutreo_n")
    d = client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}).json()
    a = client.post("/analyze", json={"escenario": esc, "franjas": d["franjas"]}).json()
    assert all(c["ic95_kg_ha"][1] < 0 for c in a["contrastes"])  # las dos variantes con 100 kg menos de urea pierden
    assert a["titular"]["estado"] == "sin_evidencia"
    assert a["franja_unica"]["efecto_real_kg_ha"] == esc["efectos_demo"][a["franja_unica"]["tratamiento"]]


def test_unknown_demo_effect_key_is_rejected():
    esc = next(e["escenario"] for e in client.get("/ensayos-ejemplo").json() if e["id"] == "maiz_hibridos")
    d = client.post("/design", json={"lote_id": "lote_demo", "escenario": esc}).json()
    bad = {**esc, "efectos_demo": {"Híbrido Z": 500}}
    _problem(client.post("/analyze", json={"escenario": bad, "franjas": d["franjas"]}), 422, "efectos-demo-desconocidos")
