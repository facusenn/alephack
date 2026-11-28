# CLAUDE.md — AlepHack

Plataforma para que un productor agro diseñe, ejecute y analice ensayos a campo con rigor estadístico sin saber estadística. Hackatón, equipo de 3. Fuente de verdad del producto: `AlepHack - Idea y competidores.md` (leerlo antes de decidir alcance).

## Reglas de trabajo

- **Idioma:** UI, mensajes, advertencias e informes en español rioplatense, lenguaje de productor ("cuánto rinde más, cuánto gana, qué tan seguro es"). Código e identificadores en inglés.
- **Alcance = MVP de la sección 10 del doc.** Todo lo de "No entra" (integración JD/FieldView, ISOXML completo, ensayos ocultos, NDVI automático, pagos) no se toca salvo pedido explícito.
- **Demo primero:** cada feature tiene que poder mostrarse con los datos de ejemplo en `data/sample/`. Si algo no se ve en la demo, no es prioridad.
- **Pragmatismo para el usuario:** pocas preguntas, defaults razonables, todo lo avanzado opcional.
- Navegación web: siempre `/browse` de gstack. Nunca `mcp__claude-in-chrome__*`.

## Setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/Mac: .venv/bin/python
```

Para el asistente: copiar `.env.example` a `.env` y completar `ANTHROPIC_API_KEY` (la app lo carga al arrancar; `.env` no se sube).

Toda dependencia nueva va a `requirements.txt` con versión `==` en el mismo cambio que la usa.

## Testing

- Tests: `.venv/Scripts/python -m pytest backend/tests`
- Demo del motor (verifica que recupera el efecto real): `.venv/Scripts/python -m backend.demo`
- API: `.venv/Scripts/python -m uvicorn backend.app:app --reload` (contrato en `docs/SPEC.md`)
- Correr siempre desde la raíz del repo (los imports usan `backend.`).

## Stack (decidido; para programar leer `docs/SPEC.md`; el porqué está en `docs/designs/informe-cosecha-hackaton.md`)

- `backend/` — Python FastAPI; sirve también el frontend. geopandas/shapely/pyproj para geometría (proyección UTM desde el centroide del lote), statsmodels OLS `rinde ~ C(tratamiento) + C(bloque)` sobre promedios por franja con IC t.
- `frontend/` — una página HTML + JS vanilla con Leaflet + Leaflet.draw, sin build.
- Persistencia — archivos JSON en `data/` (`data/trials/<id>/`, `data/producers/<id>.json`). Sin base de datos.
- `data/sample/` — lote de ejemplo, expertos semilla. El rinde de cosecha e histórico de la demo los genera el simulador (lote sintético con efecto verdadero conocido).

## Reglas de dominio (no negociables, son el diferencial)

**Bloquean el diseño** (doc §6.2): ≥2 tratamientos incluyendo testigo · ≥3 bloques · ≥3 repeticiones · aleatorización dentro de bloque, balanceada por posición y con semilla registrada · ancho de franja compatible con la máquina que aplica el tratamiento y con el cabezal · el ensayo entra en el lote descontando cabeceras y exclusiones · cosecha con monitor georreferenciado o plan alternativo.

**Advierten, no bloquean** (doc §6.3): sin análisis de suelo · sin ambientación/rindes (bloqueo "a ciegas") · CV alto dentro de bloques · bloques que cruzan ambientes · <4 repeticiones · franjas cortas / pocos puntos tras limpieza · as-applied faltante o distinto · diferencia esperada < DMD · autocorrelación espacial en residuos.

- Diseño por defecto: DBCA. Franjas siguen la dirección de trabajo; bloques perpendiculares al gradiente de heterogeneidad.
- Aleatorización balanceada: cada tratamiento ocupa cada posición dentro del bloque (izquierda, centro, derecha) un número parejo de veces entre bloques; se sortea qué bloque recibe cada orden. Evita que una tendencia lateral del lote favorezca siempre al mismo tratamiento (con 2 tratamientos y 4 bloques, una aleatorización libre deja el mismo orden en los 4 bloques 1 de cada 8 veces).
- Limpieza de rindes (doc §7.1): recorte a franjas, filtros de máquina, outliers globales y locales, corrección a humedad comercial, **y siempre reportar cuántos puntos se eliminaron y por qué**.
- Resultados siempre con IC, probabilidad de superar al testigo y margen económico (precio de grano y costo de insumo del usuario).
- Umbrales (CV, largo mínimo de franja, puntos mínimos) viven en un solo archivo de config, con comentario de origen. Hasta validarlos con un agrónomo: largo neto 150–200 m.
- Todo cálculo estadístico nuevo lleva un test con un caso conocido (ej. DBCA chico con resultado calculado a mano).

## Conocimiento técnico

`conocimiento_tecnico/` contiene manuales de referencia y su resumen accionable. Leer el resumen correspondiente antes de implementar reglas de diseño, limpieza de rindes o análisis.

- `guia_ofn_ensayos_en_franjas.md` (resumen de la guía del Iowa Soybean Association On-Farm Network). Puntos que más impactan: analizar promedios por franja, no puntos de monitor; descartar los primeros ~15 m de cada pasada por retraso de flujo; un problema detectado en un tratamiento se elimina de todos los tratamientos en esa zona; cosecha en el mismo día y con una sola cosechadora; manejo constante salvo el tratamiento.

## Carga de datos del ensayo (entra al MVP, ampliación posterior al doc)

Un solo modelo de datos por ensayo (`Trial`). El asistente AI y el formulario son dos vistas sobre el mismo modelo, nunca dos fuentes separadas. Definir el esquema antes de que cada persona arranque.

**Asistente AI por ensayo**
- Conversa con el productor para completar el esquema del ensayo (lote, zonas, cultivo, productos, tratamientos, maquinaria, manejo). Cada respuesta se traduce a campos estructurados que el productor confirma.
- Recopila y explica; **no decide**. Bloques, franjas, aleatorización, validaciones y estadística los resuelve siempre el motor determinista.
- La conversación y los datos extraídos se persisten asociados al ensayo, para retomar después.
- Para la demo: guion de conversación probado sobre `data/sample/`.

**Formulario prellenado**
- Una vez definido lo básico, se genera un formulario con lo que el sistema ya sabe (datos subidos por el productor, datos históricos, respuestas al asistente) y el productor completa o corrige el resto.
- Cada campo registra su origen: `user` (lo dijo/cargó el productor), `file` (salió de un archivo), `inferred` (lo dedujo el sistema). Los `inferred` se muestran marcados para revisar.
- La maquinaria, los lotes y las prácticas habituales se guardan por productor y se reutilizan en ensayos siguientes.

**Registro del manejo en la zona de ensayo** (prioridad alta)
- El manejo se modela como una lista de labores: tipo (siembra, fertilización, aplicación foliar, cosecha, etc.), fecha, máquina, ancho de labor, dirección o línea AB, producto, dosis y geometría.
- Las preferencias del productor son restricciones del motor, no sugerencias. Ej.: dirección de siembra fija por vientos. Si la restricción choca con la orientación óptima respecto al gradiente, el motor la respeta, reacomoda bloques y emite advertencia.
- El ancho de franja lo definen la máquina que aplica el tratamiento y el cabezal de cosecha. Las labores uniformes sobre todo el ensayo (ej. una pulverización igual para todos) no condicionan el ancho. Franja = múltiplo del ancho de aplicación que contenga al menos una pasada completa de cabezal; si no es múltiplo exacto, se cosechan pasadas centradas y se descarta el margen lateral. Si la franja resultante no entra en el lote, advertir y proponer alternativas.
- El manejo planificado se compara contra el as-applied cuando esté disponible.

**Datos históricos del productor**
- Opcionales. Si existen, se usan para estimar heterogeneidad, dirección del gradiente y ubicación del ensayo, y para prellenar el formulario (cultivos previos, manejo habitual).
- MVP: mapas de rinde históricos en shapefile o CSV con lat/lon de un solo formato de monitor. Detección de ensayos ocultos sigue fuera de alcance.
- Jerarquía de fuentes de productividad por campaña: mapa de rinde limpio si existe; si no, NDVI satelital de esa campaña. El sistema informa qué fuente usó en cada campaña.

**Análisis de suelo**
- Se cargan con un template de Excel que provee la plataforma. Cada muestra lleva latitud y longitud (obligatorias), profundidad, fecha y laboratorio. Se validan: punto dentro del lote, rangos posibles por variable, duplicados.
- Con pocas muestras se resumen por zona; con suficientes se interpolan. Zonas sin muestras generan advertencia.

## Modo de trabajo

Trabajan varias personas en paralelo, cada una en su rama y con su propio PR a `main`. Las ramas salen siempre de `main` actualizado; una rama mergeada no se reutiliza.

| Quién | Área | Rama | Carpetas |
|---|---|---|---|
| Facu | API, simulador, limpieza, análisis, guardado, asistente | una rama por tema, desde `main` | `backend/` |
| Nico | Frontend | `frontend`, desde `main` | `frontend/` |
| Lucas | Ambientación y diseño (`backend/engine/`), análisis de suelo, datos de ejemplo | una rama por tema, desde `main` | `backend/engine/`, `data/sample/` |

**Subir el frontend.** `main` ya tiene todo el backend que usa el frontend (contrato completo en `docs/SPEC.md`, incluidos los endpoints `/trials/...`).

```bash
git fetch origin
git checkout -b frontend origin/main        # si la rama ya existe: git checkout frontend && git merge origin/main
# trabajar solo en frontend/
git add frontend && git commit -m "..."
git push -u origin frontend                 # y abrir el PR contra main
```

- Leaflet y Leaflet.draw van copiados en `frontend/vendor/` (sin CDN). FastAPI sirve `frontend/` en `/` apenas existe la carpeta: `.venv/Scripts/python -m uvicorn backend.app:app --reload` y abrir `http://localhost:8000`.
- Antes del PR: `git merge origin/main` y correr los tests del backend.

- **El contrato de la API vive en `docs/SPEC.md`, sección "Contrato de la API".** Es lo único que une frontend y backend. No se cambia un nombre de campo sin acordarlo, y el cambio se escribe primero en SPEC.md.
- No editar carpetas de otro sin avisar. Si hace falta, se puede usar `/freeze <carpeta>` para no tocar lo ajeno.
- GeoJSON en EPSG:4326 en la API; el backend proyecta a UTM para medir en metros.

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

1. Simulador + test de recuperación del efecto verdadero (si no pasa, no hay momento wow).
2. Esquema `Trial` + guardado JSON (base del formulario y del asistente).
3. Motor DBCA + validaciones → limpieza → análisis OLS → informe JSON, con tests.
4. Frontend: lote en Leaflet, formulario precargado, diseño en el mapa, informe (variante C de `docs/mockups/`).
5. Labores, datos históricos y asistente IA sobre el mismo `Trial`.
6. Expertos, export GeoJSON, pitch y demo grabada de respaldo.
