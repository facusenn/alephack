"""Mínimos que bloquean y advertencias (doc §6.2/§6.3), con código estable (D4 DX).

Dos fuentes: `check_scenario` revisa lo que cargó el productor antes de correr el motor
(lo que `trial_design.py` no mira), y `validate` lo junta con las limitaciones de la propuesta.
"""
MIN_REPS = 3


def _item(nivel, codigo, mensaje):
    return {"nivel": nivel, "codigo": codigo, "mensaje": mensaje}


def control_of(escenario):
    """Testigo declarado, o el tratamiento que se llama 'Testigo' (como en soja_fungicida)."""
    trts = escenario.get("tratamientos", [])
    if escenario.get("testigo") in trts:
        return escenario["testigo"]
    return next((t for t in trts if t.strip().lower() == "testigo"), None)


def check_scenario(escenario):
    """escenario: mismo formato que data/sample/ensayos_ejemplo/*/escenario.json."""
    out = []
    trts = escenario.get("tratamientos", [])
    if len(trts) < 2:
        out.append(_item("bloquea", "tratamientos-insuficientes",
                         "Hacen falta al menos 2 tratamientos para comparar."))
    if len({t.strip().lower() for t in trts}) != len(trts):
        out.append(_item("bloquea", "tratamientos-repetidos",
                         "Hay tratamientos con el mismo nombre; cada uno tiene que ser distinto."))
    if control_of(escenario) is None:
        out.append(_item("bloquea", "falta-testigo",
                         "Elegí cuál de los tratamientos es el testigo (tu práctica habitual)."))
    reps = escenario.get("repeticiones", 0)
    if reps < MIN_REPS:
        out.append(_item("bloquea", "repeticiones-insuficientes",
                         f"Con {reps} repeticiones no se puede separar el tratamiento del ambiente: "
                         f"hacen falta al menos {MIN_REPS}."))
    if not escenario.get("monitor_rinde", True) and not escenario.get("plan_cosecha_alternativo", False):
        out.append(_item("bloquea", "sin-cosecha-medida",
                         "Sin monitor de rinde georreferenciado hace falta un plan de cosecha por franja "
                         "con balanza o tolva."))
    return out


def validate(escenario, propuesta=None):
    """Devuelve {"errores", "advertencias", "info"}; con errores el diseño queda bloqueado."""
    items = check_scenario(escenario) + list((propuesta or {}).get("limitaciones", []))
    by_level = {"bloquea": "errores", "advierte": "advertencias", "info": "info"}
    res = {"errores": [], "advertencias": [], "info": []}
    for it in items:
        res[by_level[it["nivel"]]].append(
            {"codigo": it.get("codigo", "sin-codigo"), "mensaje": it["mensaje"]})
    return res
