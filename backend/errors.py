"""Errores de la API en formato RFC 9457 (decisión D4 de la revisión de DX).

Cuerpo: {"type": "demeter/<codigo>", "title", "status", "detail" (español), "fix", "retry"}.
Las excepciones inesperadas devuelven 500 con un id; la traza queda en logs/errores.log.
"""
import logging
import traceback
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

LOG_DIR = Path(__file__).parents[1] / "logs"
MEDIA = "application/problem+json"


class DemeterError(Exception):
    def __init__(self, status, code, title, detail, fix=None, retry=False):
        super().__init__(detail)
        self.status, self.code, self.title = status, code, title
        self.detail, self.fix, self.retry = detail, fix, retry

    def response(self):
        return JSONResponse(self.body(), status_code=self.status, media_type=MEDIA)

    def body(self):
        return {"type": f"demeter/{self.code}", "title": self.title, "status": self.status,
                "detail": self.detail, "fix": self.fix, "retry": self.retry}


def _logger():
    log = logging.getLogger("demeter.errores")
    if not log.handlers:
        try:
            LOG_DIR.mkdir(exist_ok=True)
            h = logging.FileHandler(LOG_DIR / "errores.log", encoding="utf-8")
        except OSError:  # carpeta de solo lectura: el manejador de errores nunca debe fallar
            h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.ERROR)
    return log


def install(app: FastAPI):
    @app.exception_handler(DemeterError)
    async def demeter_error(_: Request, exc: DemeterError):
        return JSONResponse(exc.body(), status_code=exc.status, media_type=MEDIA)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = {404: "no-encontrado", 405: "metodo-no-permitido"}.get(exc.status_code, "error-http")
        title = ("La ruta o el método no existen" if exc.status_code in (404, 405)
                 else "No se pudo leer el pedido")  # ej. 400 por un JSON mal codificado
        return JSONResponse(DemeterError(
            exc.status_code, code, title, str(exc.detail),
            fix="Revisá la ruta y el método en la sección 'Contrato de la API' de docs/SPEC.md.").body(),
            status_code=exc.status_code, media_type=MEDIA)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError):
        campos = sorted({".".join(str(p) for p in e["loc"] if p != "body") for e in exc.errors()})
        return JSONResponse(DemeterError(
            422, "pedido-invalido", "El pedido no tiene el formato esperado",
            f"Revisá estos campos: {', '.join(campos)}.",
            fix="Compará el pedido con la sección 'Contrato de la API' de docs/SPEC.md.").body(),
            status_code=422, media_type=MEDIA)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        error_id = uuid.uuid4().hex[:8]
        _logger().error("id=%s %s %s\n%s", error_id, request.method, request.url.path,
                        "".join(traceback.format_exception(exc)))
        return JSONResponse({"type": "demeter/error-interno", "title": "Algo falló", "status": 500,
                             "detail": f"Algo falló (id {error_id}). Reintentá en unos segundos.",
                             "fix": f"Si se repite, buscá el id {error_id} en logs/errores.log.",
                             "retry": True, "id": error_id}, status_code=500, media_type=MEDIA,
                            # corre fuera de CORSMiddleware: sin esto el navegador no ve el id
                            headers={"Access-Control-Allow-Origin": "*"})
