# Levantar Demeter para la demo

Una sola imagen: FastAPI sirve la API, el frontend (`/`) y los datos de ejemplo (`/data/sample`). Corre en una notebook con Docker y se publica con un túnel de Cloudflare, sin cuenta ni tarjeta.

## Lo que hace falta en la notebook

- Docker Desktop abierto.
- `cloudflared`: `winget install --id Cloudflare.cloudflared -e` (Windows) o `brew install cloudflared` (Mac).
- Opcional, para el asistente: `.env` en la raíz del repo con `ANTHROPIC_API_KEY` (copiar de `.env.example`). Sin él todo funciona y el chat muestra la banda gris.

## Levantar

Desde la raíz del repo, con `main` actualizado:

```bash
docker build -t demeter .
docker run -d --name demeter --restart unless-stopped -p 8080:8080 --env-file .env demeter   # sin .env: sacar --env-file .env
# abrir http://localhost:8080 y verificar

cloudflared tunnel --url http://localhost:8080
```

`cloudflared` imprime una URL `https://<palabras>.trycloudflare.com`: esa es la que se comparte. La terminal de `cloudflared` tiene que quedar abierta.

## Antes de la demo, saber esto

- **La URL cambia cada vez que se reinicia `cloudflared`.** Levantar el túnel una vez, poco antes de presentar, y no cerrarlo.
- **La notebook no puede suspenderse** ni quedarse sin internet: si se duerme, la URL deja de responder. Desactivar la suspensión mientras dure la demo.
- **Los ensayos guardados viven en el contenedor** (`data/trials/`). Sobreviven a un reinicio del contenedor, pero se pierden si se borra (`docker rm`) o se reconstruye. Los 5 ensayos de ejemplo y el lote demo vienen en la imagen.
- **Un cambio en el código** requiere `docker build` y recrear el contenedor (`docker rm -f demeter` y el `docker run` de arriba). El túnel no hace falta reiniciarlo: apunta al puerto 8080.

## URLs de la demo

Servido por la API, el frontend está en `/` (no en `/frontend/` como con `python -m http.server`). Los atajos de `frontend/README.md` quedan así: `https://<url>/?ejemplo=maiz_hibridos#diseno`, `https://<url>/?ejemplo=maiz_hibridos#informe`.

## Verificar

- `GET /lotes` devuelve `lote_demo`.
- `/` carga la pantalla Ensayo y "Cargar ejemplo" trae el lote.
- `POST /design` con un ejemplo tarda unos segundos y devuelve franjas.
- Errores 500: `docker logs demeter`; la traza completa queda en el contenedor: `docker exec demeter cat logs/errores.log`.

## Por qué no un servicio en la nube

Cloud Run, Render y similares necesitan una cuenta de facturación aunque el uso quede dentro de la capa gratuita, y el equipo decidió no crear una. Si más adelante alguien la tiene, la misma imagen corre en Cloud Run: una sola instancia (los ensayos se guardan en disco), 2 GiB y 2 CPU, la clave del asistente como secreto.
