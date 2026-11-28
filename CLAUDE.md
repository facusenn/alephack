# CLAUDE.md — AlepHack

Plataforma para que un productor agro diseñe, ejecute y analice ensayos a campo con rigor estadístico sin saber estadística. Hackatón, equipo de 3. Fuente de verdad del producto: `AlepHack - Idea y competidores.md` (leerlo antes de decidir alcance).

## Reglas de trabajo

- **Idioma:** UI, mensajes, advertencias e informes en español rioplatense, lenguaje de productor ("cuánto rinde más, cuánto gana, qué tan seguro es"). Código e identificadores en inglés.
- **Alcance = MVP de la sección 10 del doc.** Todo lo de "No entra" (integración JD/FieldView, ISOXML completo, ensayos ocultos, NDVI automático, pagos) no se toca salvo pedido explícito.
- **Demo primero:** cada feature tiene que poder mostrarse con los datos de ejemplo en `data/sample/`. Si algo no se ve en la demo, no es prioridad.
- **Pragmatismo para el usuario:** pocas preguntas, defaults razonables, todo lo avanzado opcional.
- Navegación web: siempre `/browse` de gstack. Nunca `mcp__claude-in-chrome__*`.

## Stack (default del doc; cambiar acá si el equipo decide otra cosa)

- `frontend/` — Next.js + MapLibre (o Leaflet) con dibujo de polígonos; Turf.js para geometría en el navegador.
- `backend/` — Python FastAPI; geopandas/shapely (KMZ/KML/shapefile/GeoJSON), statsmodels (`mixedlm`) para el modelo mixto.
- DB — Supabase (Postgres + PostGIS) para lotes, ensayos y expertos (búsqueda por distancia con `ST_DWithin`).
- `data/sample/` — lote, ambientación, rinde histórico y rinde de cosecha de ejemplo + expertos semilla.

## Reglas de dominio (no negociables, son el diferencial)

**Bloquean el diseño** (doc §6.2): ≥2 tratamientos incluyendo testigo · ≥3 bloques · ≥3 repeticiones · aleatorización dentro de bloque con semilla registrada · ancho de franja compatible con máquina de aplicación y cabezal (múltiplo común) · el ensayo entra en el lote descontando cabeceras y exclusiones · cosecha con monitor georreferenciado o plan alternativo.

**Advierten, no bloquean** (doc §6.3): sin análisis de suelo · sin ambientación/rindes (bloqueo "a ciegas") · CV alto dentro de bloques · bloques que cruzan ambientes · <4 repeticiones · franjas cortas / pocos puntos tras limpieza · as-applied faltante o distinto · diferencia esperada < DMD · autocorrelación espacial en residuos.

- Diseño por defecto: DBCA. Franjas siguen la dirección de trabajo; bloques perpendiculares al gradiente de heterogeneidad.
- Limpieza de rindes (doc §7.1): recorte a franjas, filtros de máquina, outliers globales y locales, corrección a humedad comercial, **y siempre reportar cuántos puntos se eliminaron y por qué**.
- Resultados siempre con IC, probabilidad de superar al testigo y margen económico (precio de grano y costo de insumo del usuario).
- Umbrales (CV, largo mínimo de franja, puntos mínimos) viven en un solo archivo de config, con comentario de origen. Hasta validarlos con un agrónomo: largo neto 150–200 m.
- Todo cálculo estadístico nuevo lleva un test con un caso conocido (ej. DBCA chico con resultado calculado a mano).

## Reparto (doc §11)

| Persona | Área | Carpeta principal |
|---|---|---|
| 1 | Mapa y carga de datos | `frontend/` |
| 2 | Motor de diseño y análisis | `backend/` |
| 3 | Expertos, datos de ejemplo, pitch | `backend/experts`, `data/sample/`, `pitch/` |

Contrato entre frontend y backend: GeoJSON (EPSG:4326) en la API; el backend proyecta a UTM para medir en metros. Cada persona puede usar `/freeze <carpeta>` para no pisar a los demás.

## Flujo con gstack

| Momento | Skill | Para qué |
|---|---|---|
| Arranque (una vez) | `/office-hours` | Afilar el problema y la demo; responder preguntas abiertas del doc §12 |
| Antes de codear | `/plan-eng-review` | Fijar arquitectura, contrato de API, modelos de datos, casos borde y tests |
| UI | `/design-consultation` → `/design-shotgun` → `/design-html` | Sistema visual, variantes, HTML final |
| Revisión de plan completa | `/autoplan` | Si hay que replanificar rápido (CEO + diseño + eng) |
| Mientras se codea | `/build-check` | Correr checks/tests hasta verde |
| Bugs raros | `/investigate` | Debug con causa raíz |
| Antes de mergear | `/review` | Revisar el diff |
| Probar la app | `/qa` (o `/qa-only` para solo reportar) | Recorrer el flujo usuario completo en el navegador |
| Pulido visual | `/design-review` | Antes de la demo |
| Subir | `/gstack-ship` | Tests + review + PR |
| Guardar/retomar contexto | `/context-save`, `/context-restore` | Entre turnos del equipo |
| Comandos destructivos | `/careful` o `/guard` | Cerca del deadline |
| Docs / pitch | `/document-generate`, `/make-pdf`, `/diagram` | README, informe PDF, diagrama de arquitectura |
| Cierre | `/retro` | Qué salió y qué quedó |

## Orden de construcción sugerido

1. Datos de ejemplo en `data/sample/` (sin esto no hay demo).
2. Carga/dibujo de lote + formulario de tratamientos y maquinaria.
3. Motor DBCA + validaciones + semáforo → visualización en mapa → export GeoJSON/shapefile.
4. Carga de rinde de cosecha → limpieza → modelo mixto → informe de una página.
5. Base de expertos + búsqueda por distancia y especialidad.
6. Pitch y demo grabada como respaldo.
