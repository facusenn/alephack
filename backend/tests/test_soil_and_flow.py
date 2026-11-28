"""Análisis de suelo por ensayo, esquema del formulario y recorrido guardado diseño -> informe."""
import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from shapely.geometry import Point

import backend.app as api
from backend import store

client = TestClient(api.app)
FOLDER, KMZ = api._lotes()["lote_demo"]
FIELD = api._lote_geom(FOLDER, "lote_demo")
XLSX = {"content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


@pytest.fixture(autouse=True)
def tmp_store(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "TRIALS", tmp_path / "trials")
    monkeypatch.setattr(store, "PRODUCERS", tmp_path / "producers")


def _problem(r, status, code):
    assert r.status_code == status, r.text
    assert r.json()["type"] == f"demeter/{code}"


def _new(ejemplo_id):
    r = client.post("/trials", json={"lote_id": "lote_demo", "ejemplo_id": ejemplo_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _points_inside(n, seed=0):
    rng = np.random.default_rng(seed)
    core = FIELD.buffer(-0.0008)
    x0, y0, x1, y1 = core.bounds
    out = []
    while len(out) < n:
        p = Point(rng.uniform(x0, x1), rng.uniform(y0, y1))
        if core.contains(p):
            out.append((p.y, p.x))
    return out


def _soil_xlsx(points, p_bray=None):
    """Planilla con el formato de la plantilla: encabezados, fila de unidades y una muestra por fila."""
    wb = load_workbook(api.SOIL_TEMPLATE)
    ws = wb["Muestras"]
    cols = {c.value: c.column for c in ws[1]}
    for i, (lat, lon) in enumerate(points):
        r = 3 + i
        ws.cell(r, cols["id_muestra"], f"M{i + 1}")
        ws.cell(r, cols["latitud"], lat)
        ws.cell(r, cols["longitud"], lon)
        ws.cell(r, cols["prof_desde_cm"], 0)
        ws.cell(r, cols["prof_hasta_cm"], 20)
        ws.cell(r, cols["fecha_muestreo"], "2026-08-15")
        ws.cell(r, cols["P_Bray_ppm"], p_bray[i] if p_bray else 12 + i % 10)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_template_and_schema():
    r = client.get("/plantilla-suelo")
    assert r.status_code == 200 and r.content.startswith(b"PK")
    assert "Muestras" in load_workbook(io.BytesIO(r.content)).sheetnames
    schema = client.get("/trials/schema").json()
    assert {"tratamientos", "ancho_cabezal_m", "objetivo"} <= set(schema["campos"]["properties"])
    assert schema["origenes"] == ["user", "file", "inferred"]


def test_soil_upload_interpolates_and_feeds_the_design():
    tid = _new("fertilizacion_p")
    r = client.post(f"/trials/{tid}/suelo", content=_soil_xlsx(_points_inside(20)), headers=XLSX)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["muestras_validas"] == 20 and rep["variables"]["P_Bray_ppm"].startswith("interpolado IDW")
    assert len(rep["muestras"]["features"]) == 20
    assert store.trial_file(tid, "suelo", "suelo_capas.tif").exists()

    d = client.post(f"/trials/{tid}/design").json()
    assert d["propuesta"]["fuentes_de_datos"]["suelo"] == ["P_Bray_ppm"]
    codes = {i["codigo"] for i in d["validacion"]["advertencias"] + d["validacion"]["info"]}
    assert "sin-analisis-suelo" not in codes and "sin-p-bray" not in codes
    assert codes & {"p-bray-por-bloque", "p-bray-alto"}


def test_soil_with_few_samples_uses_zone_means():
    tid = _new("fertilizacion_p")
    rep = client.post(f"/trials/{tid}/suelo", content=_soil_xlsx(_points_inside(5)), headers=XLSX).json()
    assert rep["variables"]["P_Bray_ppm"].startswith("promedio por zona")


def test_soil_errors_leave_no_soil_layer():
    tid = _new("fertilizacion_p")
    _problem(client.post(f"/trials/{tid}/suelo", content=b"id,lat,lon\n1,2,3", headers=XLSX), 422, "suelo-ilegible")

    wb, buf = Workbook(), io.BytesIO()
    wb.active.title = "Otra"
    wb.save(buf)
    _problem(client.post(f"/trials/{tid}/suelo", content=buf.getvalue(), headers=XLSX), 422, "suelo-ilegible")

    client.post(f"/trials/{tid}/suelo", content=_soil_xlsx(_points_inside(20)), headers=XLSX)
    far = [(-34.6, -58.4)] * 3  # Buenos Aires: fuera del lote
    _problem(client.post(f"/trials/{tid}/suelo", content=_soil_xlsx(far), headers=XLSX), 422, "suelo-fuera-del-lote")
    assert not store.trial_file(tid, "suelo", "suelo_capas.tif").exists()  # no queda la carga anterior
    assert client.get(f"/trials/{tid}").json()["suelo"] is None


def test_saved_design_then_report_and_redesign_clears_report():
    tid = _new("maiz_hibridos")
    _problem(client.post(f"/trials/{tid}/analyze", json={}), 409, "ensayo-sin-diseno")

    d = client.post(f"/trials/{tid}/design").json()
    saved = client.get(f"/trials/{tid}").json()["diseno"]
    assert saved["franjas"] == d["franjas"] and saved["escenario"]["semilla"] == d["propuesta"]["semilla_aleatorizacion"]

    r = client.post(f"/trials/{tid}/analyze", json={"cosecha": {"tipo": "simulada", "semilla": 3}})
    assert r.status_code == 200, r.text
    assert r.json()["titular"]["texto"]
    assert client.get(f"/trials/{tid}").json()["informe"]["resultado"]["titular"] == r.json()["titular"]

    client.post(f"/trials/{tid}/design")
    assert "informe" not in client.get(f"/trials/{tid}").json()


def test_same_seed_reproduces_the_saved_design():
    tid = _new("maiz_hibridos")
    first = client.post(f"/trials/{tid}/design").json()
    seed = first["propuesta"]["semilla_aleatorizacion"]
    client.patch(f"/trials/{tid}/campos", json={"campos": {"semilla": seed}})
    again = client.post(f"/trials/{tid}/design").json()
    assert again["franjas"] == first["franjas"]
