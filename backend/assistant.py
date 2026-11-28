"""Asistente IA por ensayo (T8): conversa con el productor y propone valores para el formulario.

Una llamada a la API de Claude por mensaje, con salida estructurada (respuesta + campos). El
asistente recopila y explica; nunca decide bloques, franjas, semilla ni resultados (CLAUDE.md).
Todo lo que extrae entra como 'inferred' y el productor lo confirma en el formulario.
La API key vive solo en el servidor (ANTHROPIC_API_KEY o el perfil de `ant auth login`).
"""
import json
from typing import Literal, Optional

import anthropic
from pydantic import BaseModel, Field, ValidationError

from backend import store

MODEL = "claude-haiku-5-5"  # extracción de campos y respuestas cortas: rápido y barato
TIMEOUT_S = 30  # design review 2B: sin respuesta en 30 s, banda gris y seguir con el formulario
HISTORY_TURNS = 20

SYSTEM = """Sos el asistente de Demeter, una herramienta para que productores agropecuarios argentinos \
diseñen ensayos a campo en franjas. Hablás en español rioplatense, simple y breve (2 o 3 oraciones), \
como un agrónomo de confianza.

Tu trabajo es ayudar a completar los datos del ensayo conversando:
- nombre del ensayo, cultivo, objetivo, tratamientos, cuál es el testigo (la práctica habitual),
  repeticiones, ancho de la máquina que aplica el tratamiento y ancho del cabezal de la cosechadora.
- Hacé una sola pregunta por vez, empezando por lo que falte.
- Cuando el productor te diga un dato, cargalo en "campos". Si no estás seguro de un valor, \
preguntá en vez de suponer. Dejá en null todo campo que el productor no haya dicho en este mensaje.
- Recordale que los valores que cargás quedan marcados como sugeridos y que los confirma él \
en el formulario.

Nunca decidís cómo se arma el ensayo: los bloques, las franjas, la aleatorización, las \
validaciones y la estadística las hace el motor de Demeter. Si te preguntan por eso, explicá \
en general cómo funciona y aclarás que lo calcula el sistema.

"objetivo" es uno de: general (híbridos, fungicidas, inoculantes), por_ambiente (densidad o \
dosis según ambiente), fertilizacion_p, fertilizacion_n."""


class CamposExtraidos(BaseModel):
    """Lo que el modelo puede proponer. Mismos nombres que escenario.json (contrato en SPEC.md)."""
    nombre: Optional[str] = Field(default=None, max_length=120)
    cultivo: Optional[str] = Field(default=None, max_length=40)
    objetivo: Optional[Literal["general", "por_ambiente", "fertilizacion_p", "fertilizacion_n"]] = None
    tratamientos: Optional[list[str]] = Field(default=None, max_length=10)
    testigo: Optional[str] = Field(default=None, max_length=80)
    repeticiones: Optional[int] = Field(default=None, ge=2, le=10)
    ancho_aplicacion_m: Optional[float] = Field(default=None, ge=1, le=60)
    ancho_cabezal_m: Optional[float] = Field(default=None, ge=1, le=20)


class Salida(BaseModel):
    respuesta: str
    campos: CamposExtraidos


def _nullable(t):
    return {"anyOf": [t, {"type": "null"}]}


OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "respuesta": {"type": "string"},
        "campos": {
            "type": "object",
            "properties": {
                "nombre": _nullable({"type": "string"}),
                "cultivo": _nullable({"type": "string"}),
                "objetivo": _nullable({"type": "string", "enum": ["general", "por_ambiente",
                                                                  "fertilizacion_p", "fertilizacion_n"]}),
                "tratamientos": _nullable({"type": "array", "items": {"type": "string"}}),
                "testigo": _nullable({"type": "string"}),
                "repeticiones": _nullable({"type": "integer"}),
                "ancho_aplicacion_m": _nullable({"type": "number"}),
                "ancho_cabezal_m": _nullable({"type": "number"}),
            },
            "required": ["nombre", "cultivo", "objetivo", "tratamientos", "testigo", "repeticiones",
                         "ancho_aplicacion_m", "ancho_cabezal_m"],
            "additionalProperties": False,
        },
    },
    "required": ["respuesta", "campos"],
    "additionalProperties": False,
}


class AssistantUnavailable(Exception):
    """Sin credenciales, sin red, rechazo o timeout: el front muestra la banda gris."""

    def __init__(self, motivo, retry):
        super().__init__(motivo)
        self.motivo, self.retry = motivo, retry


_client = None


def get_client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def _context(trial):
    known = {k: v["value"] for k, v in trial["campos"].items()}
    return ("Datos ya cargados en el formulario (no los vuelvas a preguntar salvo que el productor los cambie): "
            + json.dumps(known, ensure_ascii=False))


def _call(messages):
    try:
        # Haiku no tiene fallback del lado del servidor: un rechazo cae en la banda gris (abajo)
        response = get_client().with_options(timeout=TIMEOUT_S, max_retries=1).messages.create(
            model=MODEL,
            max_tokens=8000,  # el razonamiento también cuenta contra este tope
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
            system=SYSTEM,
            messages=messages,
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        raise AssistantUnavailable("credenciales", retry=False) from e
    except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError) as e:
        raise AssistantUnavailable("conexion", retry=True) from e
    except anthropic.AnthropicError as e:
        raise AssistantUnavailable("error", retry=False) from e
    except TypeError as e:  # sin ANTHROPIC_API_KEY ni perfil, el SDK falla al armar los encabezados
        if "authentication" not in str(e):
            raise
        raise AssistantUnavailable("credenciales", retry=False) from e
    if response.stop_reason == "refusal":
        raise AssistantUnavailable("rechazo", retry=False)
    if response.stop_reason == "max_tokens":
        raise AssistantUnavailable("respuesta-incompleta", retry=True)
    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise AssistantUnavailable("sin-texto", retry=True)
    try:
        return Salida.model_validate_json(text)
    except ValidationError as e:  # nunca guardar salida del modelo sin validar
        raise AssistantUnavailable("salida-invalida", retry=True) from e


def chat(trial_id, mensaje):
    """Un turno de conversación. Devuelve {respuesta, campos_actualizados}."""
    trial = store.get_trial(trial_id)
    history = store.read_chat(trial_id)[-2 * HISTORY_TURNS:]
    messages = [{"role": h["rol"], "content": h["texto"]} for h in history]
    messages.append({"role": "user", "content": f"{_context(trial)}\n\nProductor: {mensaje}"})
    salida = _call(messages)

    campos = {k: v for k, v in salida.campos.model_dump().items() if v is not None}
    if "tratamientos" in campos:
        campos["tratamientos"] = [t.strip() for t in campos["tratamientos"] if t and t.strip()]
    if campos:
        store.update_fields(trial_id, campos, source="inferred")
    store.append_chat(trial_id, {"rol": "user", "texto": mensaje},
                      {"rol": "assistant", "texto": salida.respuesta, "campos": sorted(campos)})
    return {"respuesta": salida.respuesta, "campos_actualizados": sorted(campos)}
