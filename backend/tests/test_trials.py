import json
import os
from types import SimpleNamespace

import anthropic
import pytest
from fastapi.testclient import TestClient

import backend.app as api
from backend import assistant, experts, store

client = TestClient(api.app)
CENTER_LAT, CENTER_LON = api._lote_center(*api._lotes()["lote_demo"][:1], "lote_demo")


@pytest.fixture(autouse=True)
def tmp_store(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "TRIALS", tmp_path / "trials")
    monkeypatch.setattr(store, "PRODUCERS", tmp_path / "producers")
    return tmp_path


def _problem(r, status, code):
    assert r.status_code == status, r.text
    assert r.json()["type"] == f"demeter/{code}"
    return r.json()


def _new(**body):
    r = client.post("/trials", json={"lote_id": "lote_demo", **body})
    assert r.status_code == 201, r.text
    return r.json()


# ---------- expertos ----------

def test_haversine_known_distance():
    assert experts.distance_km(-32, -62, -33, -62) == pytest.approx(111.2, abs=0.1)  # 1° de latitud


def test_search_filters_by_radius_and_specialty_sorted():
    found = experts.search(-32.7, -62.15, "laboratorio_suelo")
    assert [e["id"] for e in found] == ["exp-01", "exp-06"]  # exp-06 está lejos pero cubre 250 km
    assert found[0]["distancia_km"] < found[1]["distancia_km"]
    assert experts.search(-24.0, -65.0, "agronomo") == []  # Salta: fuera de todo radio


def test_attach_expert_only_to_warnings_an_expert_solves():
    items = [{"codigo": "sin-analisis-suelo", "mensaje": "x"}, {"codigo": "pocas-repeticiones", "mensaje": "y"}]
    experts.attach_to_warnings(items, -32.7, -62.15)
    assert items[0]["experto"]["id"] == "exp-01" and items[0]["experto"]["especialidad"] == "laboratorio_suelo"
    assert "experto" not in items[1]


def test_experts_endpoint():
    assert client.get("/experts", params={"lat": -32.7, "lon": -62.15}).json()
    _problem(client.get("/experts", params={"lat": -32.7, "lon": -62.15, "especialidad": "brujo"}),
             422, "especialidad-desconocida")
    _problem(client.get("/experts", params={"lat": 200, "lon": 0}), 422, "pedido-invalido")


# ---------- guardado ----------

def test_store_sources_and_confirm(tmp_store):
    t = store.create_trial("lote_demo")
    store.update_field(t["id"], "cultivo", "maíz", "inferred")
    assert store.get_trial(t["id"])["campos"]["cultivo"] == {"value": "maíz", "source": "inferred"}
    assert store.confirm_field(t["id"], "cultivo")["campos"]["cultivo"]["source"] == "user"
    with pytest.raises(ValueError):
        store.update_field(t["id"], "cultivo", "soja", "adivinado")
    assert not list((tmp_store / "trials").rglob("*.tmp"))  # escritura atómica no deja restos


def test_ids_cannot_escape_the_data_folder():
    for bad in ("../../etc/passwd", "ABC", "a" * 31):
        with pytest.raises(store.NotFound):
            store.get_trial(bad)
    _problem(client.get("/trials/NOT-AN-ID"), 404, "ensayo-no-encontrado")


def test_trial_from_example_is_marked_as_file_then_user_edits():
    t = _new(ejemplo_id="maiz_hibridos")
    assert t["campos"]["cultivo"]["source"] == "file" and t["chat"] == []
    t = client.patch(f"/trials/{t['id']}/campos", json={"campos": {"repeticiones": 5}}).json()
    assert t["campos"]["repeticiones"] == {"value": 5, "source": "user"}
    _problem(client.post(f"/trials/{t['id']}/campos/inexistente/confirmar"), 404, "campo-no-encontrado")


def test_trial_errors():
    _problem(client.post("/trials", json={"lote_id": "otro"}), 404, "lote-sin-capas")
    _problem(client.post("/trials", json={"lote_id": "lote_demo", "ejemplo_id": "../x"}), 404, "ejemplo-no-encontrado")
    _problem(client.post("/trials", json={"lote_id": "lote_demo", "productor_id": "f" * 32}),
             404, "productor-no-encontrado")


def test_producer_machinery_prefills_next_trial():
    pid = "a" * 32
    r = client.put(f"/producers/{pid}", json={"nombre": "Demo", "ancho_cabezal_m": 9.1,
                                              "maquinas": [{"nombre": "Sembradora", "ancho_m": 8.4}]})
    assert r.status_code == 200 and r.json()["id"] == pid
    t = _new(productor_id=pid)
    assert t["campos"]["ancho_cabezal_m"] == {"value": 9.1, "source": "user"}
    assert t["campos"]["maquinas_tratamiento"]["value"][0]["ancho_m"] == 8.4
    _problem(client.put("/producers/nope", json={}), 422, "id-invalido")
    _problem(client.get("/producers/" + "b" * 32), 404, "productor-no-encontrado")


def test_design_from_saved_trial():
    t = _new(ejemplo_id="maiz_hibridos")
    r = client.post(f"/trials/{t['id']}/design")
    assert r.status_code == 200 and r.json()["franjas"]["features"]
    _problem(client.post(f"/trials/{_new()['id']}/design"), 422, "ensayo-incompleto")


# ---------- labores ----------

def test_labor_bearing_converts_to_engine_angle():
    t = _new()
    north = client.post(f"/trials/{t['id']}/labores", json={"tipo": "siembra", "rumbo_grados": 0}).json()
    assert north["direccion_grados"] == 90  # norte = 90° desde el este
    ab = {"type": "LineString", "coordinates": [[-62.0, -32.70], [-61.99, -32.70]]}  # hacia el este
    east = client.post(f"/trials/{t['id']}/labores", json={"tipo": "siembra", "linea_ab": ab}).json()
    assert east["rumbo_grados"] == pytest.approx(90, abs=0.1) and east["direccion_grados"] == pytest.approx(0, abs=0.1)


def test_fixed_sowing_direction_constrains_the_engine():
    t = _new(ejemplo_id="maiz_hibridos")
    client.post(f"/trials/{t['id']}/labores", json={"tipo": "pulverizacion", "rumbo_grados": 10})
    client.post(f"/trials/{t['id']}/labores", json={"tipo": "siembra", "rumbo_grados": 45, "direccion_fija": True})
    assert store.escenario_from_trial(store.get_trial(t["id"]))["orientacion_grados"] == 45
    _problem(client.post(f"/trials/{t['id']}/labores", json={"tipo": "siembra", "direccion_fija": True}),
             422, "falta-direccion")
    _problem(client.post(f"/trials/{t['id']}/labores", json={"tipo": "siembra", "linea_ab": {"type": "Point"}}),
             422, "linea-ab-invalida")


# ---------- históricos ----------

def _csv(rows, header="lat,lon,rinde"):
    return header + "\n" + "\n".join(",".join(map(str, r)) for r in rows)


def _post_csv(trial_id, text):
    return client.post(f"/trials/{trial_id}/historicos", content=text.encode(), headers={"content-type": "text/csv"})


def test_historic_csv_summary_inside_field():
    t = _new()
    rows = [(CENTER_LAT + i * 1e-5, CENTER_LON, r) for i, r in enumerate([9000, 11000, "x"])]
    s = _post_csv(t["id"], _csv(rows)).json()
    assert s["puntos"] == 2 and s["filas_descartadas"] == 1 and s["rinde_medio_kg_ha"] == 10000
    assert s["cv_pct"] == pytest.approx(14.1, abs=0.1) and s["advertencias"] == []
    assert store.get_trial(t["id"])["historicos"]["puntos"] == 2


def test_historic_csv_swapped_columns_and_missing_columns():
    t = _new()
    s = _post_csv(t["id"], _csv([(CENTER_LON, CENTER_LAT, 9000)])).json()
    assert [a["codigo"] for a in s["advertencias"]] == ["lat-lon-invertidas"] and s["puntos"] == 1
    body = _problem(_post_csv(t["id"], _csv([(1, 2)], header="latitud,rinde")), 422, "csv-faltan-columnas")
    assert "lat" in body["detail"] and "lon" in body["detail"]
    far = _post_csv(t["id"], _csv([(-34.6, -58.4, 9000)])).json()
    assert [a["codigo"] for a in far["advertencias"]] == ["historico-fuera-del-lote"]


# ---------- asistente ----------

class FakeClient:
    def __init__(self, reply=None, stop="end_turn", error=None):
        self.reply, self.stop, self.error, self.calls = reply, stop, error, []
        self.messages = SimpleNamespace(create=self._create)

    def with_options(self, **_):
        return self

    def _create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop,
                               content=[SimpleNamespace(type="text", text=json.dumps(self.reply))])


def _reply(texto="¿Cuál es el testigo?", **campos):
    base = dict.fromkeys(assistant.CamposExtraidos.model_fields)
    return {"respuesta": texto, "campos": {**base, **campos}}


def test_chat_stores_inferred_fields_and_persists_conversation(monkeypatch):
    fake = FakeClient(_reply(cultivo="maíz", tratamientos=["DK 72-10", " AX 7761 "]))
    monkeypatch.setattr(assistant, "_client", fake)
    t = _new()
    r = client.post(f"/trials/{t['id']}/chat", json={"mensaje": "Quiero comparar DK 72-10 y AX 7761 en maíz"})
    assert r.json() == {"respuesta": "¿Cuál es el testigo?", "campos_actualizados": ["cultivo", "tratamientos"]}
    got = client.get(f"/trials/{t['id']}").json()
    assert got["campos"]["tratamientos"] == {"value": ["DK 72-10", "AX 7761"], "source": "inferred"}
    assert [m["rol"] for m in got["chat"]] == ["user", "assistant"]
    fake.reply = _reply("Listo.", testigo="DK 72-10")
    client.post(f"/trials/{t['id']}/chat", json={"mensaje": "El testigo es DK 72-10"})
    sent = fake.calls[-1]
    assert [m["role"] for m in sent["messages"]] == ["user", "assistant", "user"]  # retoma la conversación
    assert "maíz" in sent["messages"][-1]["content"]  # le pasa lo ya cargado
    assert sent["model"] == "claude-haiku-5-5" and sent["output_config"]["format"]["type"] == "json_schema"
    assert "fallbacks" not in sent and "betas" not in sent  # Haiku no acepta fallback del servidor


def test_chat_rejects_invalid_model_output_without_storing(monkeypatch):
    monkeypatch.setattr(assistant, "_client", FakeClient(_reply(repeticiones=50)))
    t = _new()
    body = _problem(client.post(f"/trials/{t['id']}/chat", json={"mensaje": "50 repeticiones"}),
                    503, "asistente-no-disponible")
    assert body["detail"] == "El asistente no está disponible; seguí con el formulario."
    got = client.get(f"/trials/{t['id']}").json()
    assert got["campos"] == {} and got["chat"] == []


@pytest.mark.parametrize("fake,retry", [
    (FakeClient(_reply(), stop="refusal"), False),
    (FakeClient(error=anthropic.AnthropicError("sin credenciales")), False),
])
def test_chat_unavailable_falls_back_to_form(monkeypatch, fake, retry):
    monkeypatch.setattr(assistant, "_client", fake)
    body = _problem(client.post(f"/trials/{_new()['id']}/chat", json={"mensaje": "hola"}),
                    503, "asistente-no-disponible")
    assert body["retry"] is retry


def test_chat_unknown_trial_and_empty_message():
    _problem(client.post("/trials/" + "c" * 32 + "/chat", json={"mensaje": "hola"}), 404, "ensayo-no-encontrado")
    _problem(client.post(f"/trials/{_new()['id']}/chat", json={"mensaje": ""}), 422, "pedido-invalido")


# ---------- .env ----------

def test_env_file_loads_api_key_without_overriding_environment(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=desde-archivo\nDEMETER_PRUEBA=1\n", encoding="utf-8")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("DEMETER_PRUEBA", "del-entorno")
    assert api.load_env(env)
    assert os.environ["ANTHROPIC_API_KEY"] == "desde-archivo"
    assert os.environ["DEMETER_PRUEBA"] == "del-entorno"  # el entorno gana sobre el archivo
    assert not api.load_env(tmp_path / "no-existe.env")  # sin .env la app arranca igual


def test_chat_without_credentials_is_unavailable_not_500(monkeypatch):
    t = _new()

    class NoCredentials(FakeClient):
        def _create(self, **kw):
            raise TypeError('"Could not resolve authentication method. Expected one of api_key, auth_token, '
                            'or credentials to be set."')

    monkeypatch.setattr(assistant, "_client", NoCredentials())
    body = _problem(client.post(f"/trials/{t['id']}/chat", json={"mensaje": "hola"}), 503, "asistente-no-disponible")
    assert body["retry"] is False
