"""Guardado de ensayos y productores en archivos JSON (sin base de datos).

store.py es el único que escribe estos archivos: formulario, asistente, labores e históricos
pasan todos por acá (eng review, hallazgo 1). Ids validados (sin path traversal), escritura
atómica (tmp + os.replace) y un lock por proceso para que dos ediciones no se pisen.
"""
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parents[1]
TRIALS = ROOT / "data/trials"
PRODUCERS = ROOT / "data/producers"
SOURCES = ("user", "file", "inferred")
_ID = re.compile(r"^[a-f0-9]{32}$")
_lock = threading.Lock()


class NotFound(Exception):
    pass


def new_id():
    return uuid.uuid4().hex


def _check_id(value):
    if not isinstance(value, str) or not _ID.match(value):
        raise NotFound(value)
    return value


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)  # atómico: un corte a mitad de escritura no deja el archivo roto


def _read(path):
    if not path.exists():
        raise NotFound(path.name)
    return json.loads(path.read_text(encoding="utf-8"))


def trial_dir(trial_id):
    return TRIALS / _check_id(trial_id)


# ---------- ensayos ----------

def create_trial(lote_id, productor_id=None, campos=None):
    """campos: {nombre_de_campo: {"value": ..., "source": ...}} para precargar."""
    trial = {"id": new_id(), "lote_id": lote_id, "productor_id": productor_id, "creado": _now(),
             "campos": campos or {}, "labores": [], "historicos": None}
    with _lock:
        _write(trial_dir(trial["id"]) / "trial.json", trial)
    return trial


def get_trial(trial_id):
    return _read(trial_dir(trial_id) / "trial.json")


def _update(trial_id, fn):
    with _lock:  # leer-modificar-escribir bajo el mismo lock
        path = trial_dir(trial_id) / "trial.json"
        trial = _read(path)
        fn(trial)
        trial["modificado"] = _now()
        _write(path, trial)
        return trial


def update_field(trial_id, campo, value, source):
    if source not in SOURCES:
        raise ValueError(f"origen desconocido: {source}")
    return _update(trial_id, lambda t: t["campos"].__setitem__(campo, {"value": value, "source": source}))


def update_fields(trial_id, values, source):
    def apply(t):
        for campo, value in values.items():
            t["campos"][campo] = {"value": value, "source": source}
    return _update(trial_id, apply)


def confirm_field(trial_id, campo):
    """El productor confirmó un valor sugerido: pasa a 'user'."""
    def apply(t):
        if campo not in t["campos"]:
            raise NotFound(campo)
        t["campos"][campo]["source"] = "user"
    return _update(trial_id, apply)


def add_labor(trial_id, labor):
    labor = {"id": new_id(), **labor}
    _update(trial_id, lambda t: t["labores"].append(labor))
    return labor


def set_historicos(trial_id, csv_text, resumen):
    with _lock:
        (trial_dir(trial_id) / "historico.csv").write_text(csv_text, encoding="utf-8")
    return _update(trial_id, lambda t: t.__setitem__("historicos", resumen))


def trial_file(trial_id, *parts):
    """Ruta dentro de la carpeta del ensayo (suelo, diseño), validando el id."""
    return trial_dir(trial_id).joinpath(*parts)


def set_section(trial_id, key, value, clear=()):
    """Guarda un resultado (suelo, diseno, informe) y borra los que quedaron viejos."""
    def apply(t):
        t[key] = value
        for k in clear:
            t.pop(k, None)
    return _update(trial_id, apply)


def escenario_from_trial(trial):
    """Escenario plano (formato escenario.json) con los valores de los campos y las labores.
    Una siembra con dirección fija es una restricción del motor (CLAUDE.md, registro del manejo)."""
    esc = {k: v["value"] for k, v in trial["campos"].items()}
    fija = [l for l in trial["labores"] if l.get("tipo") == "siembra" and l.get("direccion_fija")
            and l.get("direccion_grados") is not None]
    if fija:
        esc["orientacion_grados"] = fija[-1]["direccion_grados"]
    return esc


# ---------- chat ----------

def append_chat(trial_id, *entries):
    with _lock:
        path = trial_dir(trial_id) / "chat.jsonl"
        if not (trial_dir(trial_id) / "trial.json").exists():
            raise NotFound(trial_id)
        with path.open("a", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps({"ts": _now(), **e}, ensure_ascii=False) + "\n")


def read_chat(trial_id):
    path = trial_dir(trial_id) / "chat.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------- productores ----------

def get_producer(producer_id):
    return _read(PRODUCERS / f"{_check_id(producer_id)}.json")


def save_producer(producer_id, data):
    with _lock:
        _write(PRODUCERS / f"{_check_id(producer_id)}.json", {**data, "id": producer_id, "modificado": _now()})
    return get_producer(producer_id)
