# Imagen de Demeter: la API de FastAPI sirve también el frontend y los datos de ejemplo.
# Cómo levantarla para la demo (Docker + túnel): docs/DEPLOY.md
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# libexpat1: la usa el GDAL que trae el paquete de rasterio y no viene en la imagen slim
RUN apt-get update     && apt-get install -y --no-install-recommends libexpat1     && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY backend backend
COPY frontend frontend
COPY data/sample data/sample
COPY data/templates data/templates

# Ensayos, productores y logs se escriben en disco (en Cloud Run se pierden al reiniciar el contenedor)
RUN useradd --create-home app \
    && mkdir -p data/trials data/producers logs \
    && chown -R app:app data logs
USER app

EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
