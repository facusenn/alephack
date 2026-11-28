import json
from pathlib import Path

import pytest

from backend.analyze import contrasts, strip_means
from backend.clean import clean
from backend.design import local_from_franjas
from backend.simulate import simulate
from backend.validate import check_scenario, validate

EX = Path(__file__).parents[2] / "data/sample/ensayos_ejemplo"


def _load(case, name):
    return json.loads((EX / case / name).read_text(encoding="utf-8"))


def test_local_layout_from_engine_strips():
    esc, prop = _load("maiz_hibridos", "escenario.json"), _load("maiz_hibridos", "propuesta.json")
    d = local_from_franjas(_load("maiz_hibridos", "franjas.geojson"),
                           esc["tratamientos"])
    assert len(d["strips"]) == 12 and d["reps"] == 4
    assert d["strip_width_m"] == pytest.approx(prop["ancho_franja_m"], abs=0.2)
    largos = {b["bloque"]: b["largo_neto_m"] for b in prop["bloques"]}
    for s in d["strips"]:
        assert s["length_m"] == pytest.approx(largos[s["block"]], rel=0.05)


def test_end_to_end_on_engine_design_recovers_effect():
    esc, prop = _load("maiz_hibridos", "escenario.json"), _load("maiz_hibridos", "propuesta.json")
    d = local_from_franjas(_load("maiz_hibridos", "franjas.geojson"),
                          esc["tratamientos"])
    control, a, b = esc["testigo"], *[t for t in esc["tratamientos"] if t != esc["testigo"]]
    effects = {control: 0, a: 400, b: 800}
    kept, counts = clean(simulate(d, effects, seed=3), d)
    assert counts["total"] == sum(v for k, v in counts.items() if k not in ("total", "limpios")) + counts["limpios"]
    c = contrasts(strip_means(kept), control)
    for t in (a, b):
        assert c[t]["ci_low"] <= effects[t] <= c[t]["ci_high"]


def test_scenario_checks_have_stable_codes():
    ok = _load("maiz_hibridos", "escenario.json")
    assert check_scenario(ok) == []
    bad = {"tratamientos": ["A"], "testigo": "X", "repeticiones": 2, "monitor_rinde": False}
    assert {i["codigo"] for i in check_scenario(bad)} == {
        "tratamientos-insuficientes", "falta-testigo", "repeticiones-insuficientes", "sin-cosecha-medida"}


def test_validate_groups_engine_limitations_by_level():
    esc, prop = _load("soja_fungicida", "escenario.json"), _load("soja_fungicida", "propuesta.json")
    v = validate(esc, prop)
    assert v["errores"] == []
    assert any("análisis de suelo" in a["mensaje"] for a in v["advertencias"])
    assert all("codigo" in i for i in v["info"])
    blocked = validate(esc, {"limitaciones": [{"nivel": "bloquea", "codigo": "ancho-imposible", "mensaje": "x"}]})
    assert blocked["errores"] == [{"codigo": "ancho-imposible", "mensaje": "x"}]
