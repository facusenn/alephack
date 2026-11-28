# Demeter: especificación vigente

Solo lo que hay que construir. El porqué y el historial están en `docs/designs/informe-cosecha-hackaton.md`; cada regla cita su decisión ahí. Si algo de este archivo contradice el doc largo, vale este archivo.

## Producto y flujo

- App web en español rioplatense para productores. Nombre en pantalla: **Demeter**, subtítulo "Ensayos a campo" (4A).
- 3 pasos con stepper: **Ensayo → Diseño → Informe**. No hay pantalla Cosecha: "Continuar" en Diseño simula la cosecha y abre el Informe (1C).
- Demo sobre el lote real anonimizado de `data/sample/lote_demo/` (92 ha, sudeste de Córdoba) con los 5 ensayos de `data/sample/ensayos_ejemplo/`. La cosecha es simulada con efectos conocidos (no hay mapas de rinde reales del lote). Que el efecto real se conoce lo explica quien presenta; no hay sello en pantalla (3A).

## Stack y orden

- FastAPI sirve una página HTML con Leaflet + Leaflet.draw desde `frontend/vendor/` (sin CDN); el mapa funciona sin capa base (OV10).
- Persistencia en JSON bajo `data/`, sin base de datos.
- Orden (D6): simulador + tests → diseño + validaciones → limpieza → análisis → API → frontend mínimo → video de respaldo → guardado (`Trial`) → asistente → labores e históricos → expertos.
- Hasta que entra el guardado, endpoints sin estado: `POST /design`, `POST /simulate`, `POST /analyze`, `GET /experts`. Después se adaptan a `/trials/{id}/...`.

## Motor

**Diseño del ensayo.** Lo hace `backend/engine/trial_design.py` (motor de Lucas; detalle en `backend/README.md`): entrada `escenario.json`, salida `propuesta.json` + `franjas.geojson`. Ancho de franja según la máquina que aplica el tratamiento y el cabezal (las labores uniformes no cuentan; al voleo ≥ 2 pasadas; si el cabezal no llena la franja, pasadas centradas y margen como borde; > 60 m bloquea). Bloques candidatos por orientación descontando cabeceras (20 m), exclusiones (+10 m) y 15 m de retraso de flujo por punta; score por ensayo de uniformidad virtual sobre NDVI histórico; aleatorización balanceada por posición con semilla. Cada limitación tiene `nivel` (bloquea/advierte/info) y `codigo` estable.

**Validación previa** (`backend/validate.py`). Antes del motor: ≥ 2 tratamientos, testigo (campo `testigo` o tratamiento llamado "Testigo"), ≥ 3 repeticiones, monitor de rinde o plan alternativo. `validate(escenario, propuesta)` junta eso con las limitaciones del motor en errores / advertencias / info.

**Simulador sobre el diseño real.** `backend/design.py::local_from_franjas` pasa las franjas del motor a coordenadas locales (dirección tomada de la geometría); cada franja conserva su largo útil.

**Simulador** (D7, hecho en `backend/simulate.py`). Rinde base 9.000 kg/ha + efecto + gradiente suave por posición (500 kg/ha de loma a bajo + ondulación) + efecto aleatorio por franja (σ 200) + ruido por punto (σ 600). Cosecha a 6 km/h, 1 punto/s, pasadas en serpentina, con cabeceras, retraso de flujo, 2% outliers y 5% puntos lentos. El efecto verdadero de cada tratamiento sale de `efectos_demo` del escenario (kg/ha sobre el testigo; cada ejemplo trae valores agronómicamente verosímiles, ver `data/sample/ensayos_ejemplo/README.md`); sin ese campo, +300, +600... kg/ha por orden de carga, escalados por cultivo.

**Limpieza** (hecho en `backend/clean.py`). En orden, cada punto cuenta en un solo motivo: no numérico, cabecera, primeros 15 m de cada pasada, velocidad < 3 km/h, outliers **por franja** con regla IQR 1,5 (default) o ±2 DE. Zonas excluidas post-cosecha: se eliminan de todos los tratamientos; franjas vacías se descartan con advertencia; si un tratamiento queda con < 3 bloques, el informe se bloquea (OV7). Franja con < 100 puntos limpios: advertencia. Los conteos suman exacto al total.

**Análisis** (OLS hecho en `backend/analyze.py`). OLS `rinde ~ C(tratamiento) + C(bloque)` sobre promedios por franja; contraste contra testigo con IC 95% t en los gl residuales; `P(supera) = 1 − t.cdf(−est/se, gl)`. Break-even = costo extra / precio del grano, con P(superar break-even). Prueba F: en modo de semáforo A, los contrastes de a pares se muestran solo si F es significativa. Texto OFN por p-valor: > 0,10 "sin evidencia", 0,05–0,10 "alguna evidencia", < 0,05 "evidencia fuerte"; si no es significativo, aclarar que puede ser por pocas repeticiones. Margen = Δrinde × precio − Δdosis × costo, o costo por hectárea para producto contra nada. Franja única: las 16 comparaciones posibles (rango), nunca un par elegido a mano.

**Semáforo.** Dos modos que elige el productor, default B (D8):
- A: por P(superar break-even), con la regla F.
- B: rojo si P < 0,70 → ámbar si margen ≤ 0 → ámbar si P < 0,90 o hay advertencias → verde.

Titular según estado (2A):

| Estado | Color | Titular |
|---|---|---|
| Conviene | verde | "Conviene: +X kg/ha y +US$ Y/ha" |
| No paga | ámbar | "Rinde más, pero no paga el insumo" |
| Poca seguridad | ámbar | "Puede ser, con poca seguridad" |
| Sin evidencia | rojo | "No hay evidencia de que rinda más" |
| F no significativa | gris | "No hay diferencia demostrable (puede ser por pocas repeticiones)" |
| Bloqueado | gris oscuro | "No se puede analizar: {tratamiento} quedó con {n} bloques" |

Umbrales en `backend/config.py`, marcados "a validar con agrónomo".

## Datos y guardado

- `Trial` en Pydantic; cada campo es `{value, source}` con `source` en `user | file | inferred` (D9). `model_json_schema()` alimenta el formulario y el tool del asistente.
- `store.py` es el único escritor: `update_field(trial, path, value, source)`, ids validados con `^[a-f0-9]{32}$`, escritura atómica (tmp + `os.replace`), `threading.Lock` alrededor de cada leer-modificar-escribir.
- Archivos: `data/trials/<id>/trial.json`, `data/trials/<id>/chat.jsonl`, `data/producers/<id>.json`.
- Labores: lista con tipo, fecha, máquina, ancho, dirección o línea AB, producto, dosis y geometría. Las preferencias del productor son restricciones del motor.
- Históricos: CSV con lat/lon/rinde de un formato. 422 si faltan columnas (listándolas); advertencia si lat/lon parecen invertidas (rango de Argentina); 413 si pesa más de 50 MB.

## Contrato de la API (frontend ↔ backend)

Es lo único que une frontend y backend: no se cambia un nombre de campo sin avisar al otro lado. Nombres en español `snake_case`, como `escenario.json` y `propuesta.json`. Geometrías GeoJSON en EPSG:4326. Etapa sin estado (D6): el navegador guarda el escenario y la propuesta y los reenvía.

**Restricción del MVP:** el motor necesita capas precalculadas por lote (zonificación, relieve, NDVI). Hoy solo existe `lote_demo`. Un lote dibujado sin capas devuelve el error `demeter/lote-sin-capas`.

**Estado (28/11):** los endpoints sin estado y los de ensayos guardados (sección siguiente) están implementados en `backend/app.py` y cubiertos por `backend/tests/test_api.py`. Correr con `.venv/Scripts/python -m uvicorn backend.app:app --reload` (puerto 8000; CORS abierto para desarrollo local). Tiempos medidos: `/design` ~4,5 s (corre el motor), `/analyze` ~0,5 s. Si existe `frontend/`, la misma app lo sirve en `/`. Además de lo listado, `/analyze` devuelve `precio_grano_usd_t` (el usado; referencia por cultivo si no se manda), `contrastes[].estado` y `titular.tratamiento`. Si el escenario no trae `cultivo`, se deduce del nombre.

### `GET /lotes`
Respuesta: `[{"lote_id": "lote_demo", "nombre": "Lote demo", "ha": 92, "contorno": <Feature>, "zonas": <FeatureCollection>}]`. `zonas` sale de `zonas.geojson` (zonas y exclusiones, para pintar el mapa).

### `GET /ensayos-ejemplo`
Respuesta: `[{"id": "maiz_hibridos", "nombre": "Híbridos de maíz", "escenario": {...}}]`, los 5 de `data/sample/ensayos_ejemplo/`. Es lo que usa el botón "Cargar ejemplo".

### `POST /design`
Pedido:
```json
{
  "lote_id": "lote_demo",
  "escenario": {
    "nombre": "Híbridos de maíz", "objetivo": "general", "cultivo": "maíz",
    "tratamientos": ["Híbrido habitual", "Híbrido A", "Híbrido B"], "testigo": "Híbrido habitual",
    "repeticiones": 4,
    "maquinas_tratamiento": [{"nombre": "sembradora", "ancho_m": 8.4, "voleo": false, "seccion_m": null}],
    "ancho_cabezal_m": 8.4, "semilla": 20261128, "orientacion_grados": null,
    "detalle_tratamientos": null, "monitor_rinde": true, "plan_cosecha_alternativo": false,
    "efectos_demo": {"Híbrido A": 300, "Híbrido B": 600}
  }
}
```
`objetivo`: `general | por_ambiente | fertilizacion_p | fertilizacion_n`. En lugar de `maquinas_tratamiento` se acepta `ancho_aplicacion_m` (una sola máquina). `orientacion_grados`: null para que elija el motor, o la dirección fija del productor (grados desde el este).

Respuesta 200 (también si el diseño queda bloqueado: es un resultado, no un error):
```json
{
  "bloqueado": false,
  "validacion": {"errores": [], "advertencias": [{"codigo": "sin-analisis-suelo", "mensaje": "..."}], "info": [...]},
  "propuesta": { "...": "salida de trial_design.py tal cual (ver propuesta.json)" },
  "franjas": {"type": "FeatureCollection", "features": [{"properties": {"bloque": 1, "franja": 1, "tratamiento": "Híbrido A"}, "geometry": {...}}]}
}
```
De `propuesta` el frontend usa: `ancho_franja_m`, `pasadas_cosecha_por_franja`, `como_aplica_cada_maquina`, `orientacion_grados`, `area_ensayo_ha`, `semilla_aleatorizacion`, `bloques[].{bloque, tratamientos_en_orden, largo_neto_m, score}`, `alternativas` y `preguntas_para_el_productor`. Si `bloqueado`, `franjas` viene vacío y `validacion.errores` explica por qué. Cada ítem de `validacion` trae `codigo` estable; en las propuestas de ejemplo viejas puede venir `sin-codigo`.

### `POST /analyze`
Pedido:
```json
{
  "escenario": {"...": "el mismo de /design"},
  "franjas": {"type": "FeatureCollection", "features": ["..."]},
  "cosecha": {"tipo": "simulada", "semilla": 1},
  "precios": {"grano_usd_t": 180, "costo_extra_usd_ha": {"Híbrido A": 25, "Híbrido B": 40}},
  "regla_outliers": "iqr",
  "modo_semaforo": "B",
  "zonas_excluidas": null
}
```
`cosecha.tipo` hoy solo puede ser `simulada`; el efecto verdadero de cada tratamiento sale de `escenario.efectos_demo` (opcional; una clave que no es tratamiento da 422 `efectos-demo-desconocidos`); `archivo` queda para después. `costo_extra_usd_ha` va por tratamiento, contra el testigo. `regla_outliers`: `iqr` (default) o `sd2`. `modo_semaforo`: `B` (default) o `A`. `zonas_excluidas`: FeatureCollection opcional dibujada en el Informe.

Respuesta 200:
```json
{
  "titular": {"estado": "conviene", "color": "verde", "texto": "Conviene: +650 kg/ha y +US$ 77/ha"},
  "contrastes": [{
    "tratamiento": "Híbrido B", "estimado_kg_ha": 650, "ic95_kg_ha": [145, 1155],
    "p_supera_testigo": 0.98, "break_even_kg_ha": 222, "p_supera_break_even": 0.93,
    "margen_usd_ha": 77, "evidencia": "evidencia fuerte"
  }],
  "prueba_f": {"p_valor": 0.03, "significativa": true},
  "franja_unica": {"tratamiento": "Híbrido B", "n_comparaciones": 16, "min_kg_ha": -35, "max_kg_ha": 1063, "efecto_real_kg_ha": 600},
  "limpieza": {"regla": "iqr", "total": 7773, "limpios": 6900, "motivos": {"cabecera": 0, "primeros_15m": 0, "velocidad": 0, "outlier_iqr": 0, "zona_excluida": 0, "no_numerico": 0}},
  "advertencias": [{"codigo": "franja-pocos-puntos", "mensaje": "...", "franja": 7}],
  "franjas": {"type": "FeatureCollection", "features": [{"properties": {"bloque": 1, "franja": 1, "tratamiento": "Híbrido A", "rinde_kg_ha": 9512, "puntos_limpios": 431, "problema": null}}]},
  "puntos": {"type": "FeatureCollection", "features": ["puntos limpios con rinde_kg_ha, para la vista 'Por rinde'"]},
  "detalle_tecnico": {"gl_residuales": 6, "anova": ["..."], "se_kg_ha": {"Híbrido A": 210}}
}
```
- `titular.estado`: `conviene | no_paga | poca_seguridad | sin_evidencia | sin_diferencia | bloqueado`; el texto sale de la tabla del semáforo.
- `efecto_real_kg_ha` viene solo con cosecha simulada.
- `motivos` suma exacto `total − limpios`.
- Los números ya vienen redondeados; el frontend formatea los miles con punto.

### Ensayos guardados

Los mismos datos que los endpoints sin estado, guardados en `data/trials/<id>/`. Ids de 32 caracteres hex. Toda respuesta de ensayo trae el `trial.json` completo más `chat`.

| Endpoint | Cuerpo | Respuesta |
|---|---|---|
| `GET /trials/schema` | | `{"campos": <JSON Schema del escenario>, "origenes": ["user", "file", "inferred"]}`: arma el formulario |
| `POST /trials` | `{"lote_id", "productor_id"?, "ejemplo_id"?}` | 201, ensayo. Con `ejemplo_id` los campos vienen `file`; con `productor_id`, máquinas y cabezal vienen `user` |
| `GET /trials/{id}` | | ensayo |
| `PATCH /trials/{id}/campos` | `{"campos": {"nombre": valor}}` | ensayo; los campos quedan `user` |
| `POST /trials/{id}/campos/{campo}/confirmar` | | ensayo; el campo pasa de `inferred` a `user` |
| `POST /trials/{id}/chat` | `{"mensaje"}` | `{"respuesta", "campos_actualizados"}`; 503 `asistente-no-disponible` → banda gris |
| `POST /trials/{id}/labores` | labor (`tipo`, `fecha`, `rumbo_grados` o `linea_ab`, `direccion_fija`, ...) | 201, labor. Siembra con dirección fija = restricción del motor |
| `POST /trials/{id}/historicos` | CSV crudo (`lat, lon, rinde`, opcional `campania`) | resumen con `advertencias` |
| `GET /plantilla-suelo` | | la plantilla .xlsx |
| `POST /trials/{id}/suelo` | .xlsx crudo con la plantilla | reporte: `variables` (método por variable), `resumen_por_zona`, `avisos`, `muestras` (GeoJSON de puntos) |
| `POST /trials/{id}/design` | | igual que `POST /design`; se guarda en `diseno` con la semilla usada |
| `POST /trials/{id}/analyze` | `cosecha`, `precios`, `regla_outliers`, `modo_semaforo`, `zonas_excluidas` (igual que `/analyze` sin escenario ni franjas) | igual que `POST /analyze`; se guarda en `informe` |
| `GET /producers/{id}`, `PUT /producers/{id}` | `{"nombre", "maquinas", "ancho_cabezal_m", ...}` | productor |
| `GET /experts?lat=&lon=&especialidad=` | | expertos que llegan a ese punto, por distancia |

- **Suelo:** cada ensayo guarda su propio análisis en `data/trials/<id>/suelo/` y el motor lo usa en el diseño (prioridad por P Bray o nitratos según el objetivo, P Bray por bloque). Con 15 muestras o más se interpola (IDW); con menos, promedio por zona. Errores 422: `suelo-ilegible` (no es .xlsx o no tiene la hoja `Muestras`), `suelo-faltan-columnas`, `suelo-fuera-del-lote` (ninguna muestra cae en el lote), `suelo-sin-muestras`. Un error borra el suelo anterior; los avisos que no bloquean vienen en `avisos` con `codigo`.
- **Qué invalida qué:** cargar suelo borra `diseno` e `informe`; volver a diseñar borra `informe`. `POST /trials/{id}/analyze` sin diseño válido: 409 `ensayo-sin-diseno`.
- Para repetir el mismo sorteo, mandar la `semilla` de `propuesta.semilla_aleatorizacion` en `PATCH .../campos`.

## API y errores (D4 DX)

- Errores 4xx con formato RFC 9457: `type` estable `demeter/<codigo>`, `title`, `detail` en español, `fix`, `retry`. Cada código tiene su test.
- Excepción inesperada: 500 con id de error, traza en `logs/errores.log` (fuera de git); al usuario "Algo falló (id XXXX). Reintentar".
- GeoJSON EPSG:4326 en la API; UTM por centroide del lote (`pyproj` `query_utm_crs_info`) para medir en metros.

## Asistente

- Claude con tool use sobre el esquema de `Trial`; solo campos de datos, nunca bloques, franjas, semilla ni resultados. Todo lo extraído entra como `inferred` y pasa a `user` cuando el productor confirma.
- API key solo en el backend (`ANTHROPIC_API_KEY` en `.env`, fuera de git).
- Timeout 30 s. Sin red: banda gris "El asistente no está disponible; seguí con el formulario".
- Guion de demo probado sobre `data/sample/`.

## Pantallas

**Ensayo** (mockup `docs/mockups/carga-ensayo-C.png`):
- Mapa a la izquierda; formulario con chips de origen a la derecha. Confirmar aparece solo en "Sugerido, revisar".
- Mapa vacío con "Dibujá el lote o subí un GeoJSON" y botón "Cargar ejemplo (lote demo)".
- Labores e históricos plegados bajo "Opcional".
- Chat en cajón lateral que corre el formulario y nunca tapa "Generar diseño", con el aviso "El asistente puede cometer errores. Verificá siempre la información."
- Estados del chat: pensando (3 puntos), sin red, campo escrito (late y queda "Sugerido, revisar").
- "Generar diseño" permitido con "N campos sugeridos sin confirmar".

**Diseño** (1D):
- Mapa con franjas etiquetadas por tratamiento y bloque.
- Panel: errores rojos que deshabilitan "Continuar", advertencias ámbar con el experto más cercano cuando aplica (7B), resumen (ancho, repeticiones, semilla), "Volver a aleatorizar", "Volver a Ensayo", "Continuar".

**Informe** (mockup `docs/mockups/informe-C.png` solo como layout; mapa y números salen siempre del JSON):
- Titular único con IC 95% en palabras (1A); KPIs: margen y probabilidad.
- Cuadro "franja única vs bloques" debajo de los KPIs, visible sin scroll en 1366×768.
- Selector de semáforo visible con "recomendado" y pro/contra; al cambiar: "Recalculando…" y se resaltan los valores que cambiaron (1B).
- Regla de outliers dentro del detalle técnico; el resumen de limpieza nombra la regla usada.
- Mapa con interruptor "Por tratamiento | Por rinde" (default tratamiento) y herramienta de zona excluida con "Recalcular".
- Franjas con problema con borde ámbar y contador "N advertencias" junto al semáforo (2D).

**Todas:**
- Cargando: esqueleto + "Calculando…". Error: mensaje + "Reintentar" sin perder lo cargado.
- 1366, 1920 y 390 px. En celular, Ensayo usa mapa a pantalla completa con botón "Formulario" (hoja inferior) y Diseño pone el mapa arriba y el panel abajo.
- Accesibilidad: texto ≥ 16 px, contraste ≥ 4,5:1, toques ≥ 44 px, foco visible, teclado, landmarks, semáforo siempre con texto.
- Colores, tipografía y espaciado: pendientes de `DESIGN.md` (correr `/design-consultation` antes del frontend).
