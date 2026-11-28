# Despliegue en Cloud Run

Una sola imagen: FastAPI sirve la API, el frontend (`/`) y los datos de ejemplo (`/data/sample`). Se construye con el `Dockerfile` de la raíz.

## Antes de la demo, saber esto

- **Los ensayos guardados no persisten.** Viven en el disco del contenedor (`data/trials/`). Si Cloud Run lo apaga o lo reemplaza, se pierden. Los 5 ensayos de ejemplo y el lote demo vienen en la imagen y no se pierden.
- **Una sola instancia** (`--max-instances 1`). Con dos instancias, cada una tendría sus propios ensayos y un pedido podría caer en la que no tiene el ensayo.
- **Durante la demo, `--min-instances 1`** para que no se apague entre pedidos (no pierde ensayos y evita los ~20 s de arranque en frío). Después volver a 0 para no pagar la instancia encendida.
- `/design` corre el motor (~5 s, usa memoria): 2 GiB y 2 CPU.

## Una vez por proyecto

```bash
gcloud config set project <PROYECTO>
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com

# Clave del asistente en Secret Manager (no va en la imagen ni en el repo)
printf "%s" "<ANTHROPIC_API_KEY>" | gcloud secrets create anthropic-api-key --data-file=-
gcloud secrets add-iam-policy-binding anthropic-api-key \
  --member="serviceAccount:$(gcloud projects describe <PROYECTO> --format='value(projectNumber)')-compute@developer.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
```

## Desplegar (cada vez que cambia `main`)

Desde la raíz del repo, con `main` actualizado:

```bash
gcloud run deploy demeter --source . --region southamerica-east1 \
  --allow-unauthenticated --memory 2Gi --cpu 2 --timeout 120 \
  --max-instances 1 --min-instances 0 \
  --set-secrets ANTHROPIC_API_KEY=anthropic-api-key:latest
```

`--source .` sube el repo (respetando `.dockerignore`), Cloud Build construye el `Dockerfile` y Cloud Run publica la URL `https://demeter-....run.app`.

Encender para la demo y apagar después:

```bash
gcloud run services update demeter --region southamerica-east1 --min-instances 1
gcloud run services update demeter --region southamerica-east1 --min-instances 0
```

## Probar la imagen en local

```bash
docker build -t demeter .
docker run --rm -p 8080:8080 --env-file .env demeter
# abrir http://localhost:8080
```

## URLs de la demo

Servido por la API, el frontend está en `/` (no en `/frontend/` como con `python -m http.server`). Los atajos de `frontend/README.md` quedan así: `https://<url>/?ejemplo=maiz_hibridos#diseno`, `https://<url>/?ejemplo=maiz_hibridos#informe`.

## Verificar después de desplegar

- `GET /lotes` devuelve `lote_demo`.
- `/` carga la pantalla Ensayo y "Cargar ejemplo" trae el lote.
- `POST /design` con un ejemplo tarda unos segundos y devuelve franjas.
- Errores 500: `gcloud run services logs read demeter --region southamerica-east1` (la traza completa también queda en `logs/errores.log` dentro del contenedor).
