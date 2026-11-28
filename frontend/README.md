# Frontend de Demeter

Una página HTML con JS vanilla (módulos ES) y Leaflet, sin build. Estilos según `DESIGN.md` (raíz del repo). Habla con la API de `backend/app.py`; el contrato está en `docs/SPEC.md` › "Contrato de la API".

## Correrlo

```bash
.venv/Scripts/python -m uvicorn backend.app:app --reload    # desde la raíz del repo
# abrir http://localhost:8000
```

FastAPI sirve `frontend/` en `/` y la API en el mismo origen. Si se abre desde otro servidor de desarrollo, la página busca la API en `http://127.0.0.1:8000` (o en la que diga `?api=<url>`).

## Atajos para revisar pantallas y grabar la demo

- `/?ejemplo=maiz_hibridos#diseno`: carga el lote demo y ese ensayo, corre `/design` y abre Diseño. Con `&bloque=2` acerca el mapa al bloque 2.
- `/?ejemplo=maiz_hibridos#informe`: además simula la cosecha (`/analyze`) y abre el Informe. Con `&semaforo=A` arranca en el otro modo de semáforo y con `&color=rinde` pinta el mapa por rinde.
- Ids de los ejemplos: `maiz_hibridos`, `soja_fungicida`, `maiz_nutreo_n`, `maiz_densidad`, `fertilizacion_p`.

## Estructura

```
index.html          encabezado, stepper, mapa + panel
styles.css          tokens de DESIGN.md + componentes
js/app.js           estado, navegación por #hash, cargando/error, carga de lote/ejemplos/diseño
js/api.js           cliente de la API (errores RFC 9457 → mensaje + "cómo arreglarlo" + Reintentar)
js/ui.js            piezas compartidas (aviso de error)
js/map.js           mapa: satelital (Esri) o plano, lote, franjas, bloques, leyenda, norte, escala
js/colors.js        color de cada tratamiento (testigo rayado, dosis en verdes, productos categóricos)
js/screens/         ensayo.js, diseno.js, informe.js
vendor/             Leaflet 1.9.4, Leaflet.draw 1.0.4 y fuentes (woff2), con sus licencias
```

## Qué endpoints usa

| Pantalla | Endpoint | Para qué |
|---|---|---|
| Ensayo | `GET /lotes`, `GET /ensayos-ejemplo` | Lote demo y ensayos para elegir |
| Ensayo → Diseño | `POST /design` | Diseño y validación. "Volver a aleatorizar" lo repite con otra `semilla` |
| Diseño → Informe | `POST /analyze` | Cosecha simulada + análisis. Cambiar semáforo, regla de valores raros o precios lo vuelve a llamar |

- El margen usa el costo extra por tratamiento que carga el productor en "Precios para el margen" (empieza en 0) y el precio del grano de referencia del motor, editable.
- Un lote dibujado o subido no tiene capas en el motor: "Generar diseño" queda deshabilitado con la explicación (SPEC › restricción del MVP).

## Diferencias con el SPEC encontradas al integrar

- `GET /lotes` devuelve `contorno` como `FeatureCollection`; el SPEC dice `Feature`. El frontend acepta los dos.
- Con `frontend/` presente, FastAPI monta los estáticos en `/` y `backend/tests/test_api.py::test_unknown_route_is_problem_json` falla: un `POST` a una ruta inexistente devuelve 405 en lugar del 404 `no-encontrado`. Se arregla en `backend/app.py`.

## Pendiente

- Formulario completo con chips de origen (`/trials/schema`, `/trials/...`), labores, históricos, suelo y el chat del asistente en el paso Ensayo.
- Herramienta de zona excluida + "Recalcular" en el Informe (`zonas_excluidas` de `/analyze`).
- Vista "Por rinde" con los puntos del monitor (`puntos` de `/analyze`); hoy pinta el promedio de cada franja.

## Landing de la presentación

`frontend/landing/index.html`, servida en `http://localhost:8000/landing/`. Usa las fuentes de `vendor/fonts/` y las capturas de `landing/img/`, así que funciona sin internet. Los botones "Ver la demo" abren `/?ejemplo=maiz_hibridos#informe` en la misma app. Las maquetas de la sección de asesores son solo de la landing: la app no tiene cuentas ni reseñas.
