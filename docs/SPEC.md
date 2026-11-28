# Demeter: especificación vigente

Solo lo que hay que construir. El porqué y el historial están en `docs/designs/informe-cosecha-hackaton.md`; cada regla cita su decisión ahí. Si algo de este archivo contradice el doc largo, vale este archivo.

## Producto y flujo

- App web en español rioplatense para productores. Nombre en pantalla: **Demeter**, subtítulo "Ensayos a campo" (4A).
- 3 pasos con stepper: **Ensayo → Diseño → Informe**. No hay pantalla Cosecha: "Continuar" en Diseño simula la cosecha y abre el Informe (1C).
- Demo sobre lote sintético con efecto verdadero conocido: `{"Testigo": 0, "N medio": 350, "N alto": 600}` (efectos fijos, sin UI). Que el efecto real se conoce lo explica quien presenta; no hay sello en pantalla (3A).

## Stack y orden

- FastAPI sirve una página HTML con Leaflet + Leaflet.draw desde `frontend/vendor/` (sin CDN); el mapa funciona sin capa base (OV10).
- Persistencia en JSON bajo `data/`, sin base de datos.
- Orden (D6): simulador + tests → diseño + validaciones → limpieza → análisis → API → frontend mínimo → video de respaldo → guardado (`Trial`) → asistente → labores e históricos → expertos.
- Hasta que entra el guardado, endpoints sin estado: `POST /design`, `POST /simulate`, `POST /analyze`, `GET /experts`. Después se adaptan a `/trials/{id}/...`.

## Motor

**Ancho de franja.** Anchos redondeados a 0,5 m. Compatible con **todas** las máquinas del ensayo (sembradora, pulverizadora, fertilizadora, cabezal): menor múltiplo común con tolerancia 0,5 m y hasta 3 pasadas de cabezal; si el cabezal excede la franja por la tolerancia, advertencia. Sin solución: menor múltiplo del ancho de aplicación ≥ cabezal + 2 m, con una pasada de cosecha centrada y bordes descartados. Si no entra en el lote, error con alternativas.

**Ubicación.** Cabecera de 20 m hacia adentro. Franjas a lo largo del lado largo del rectángulo rotado mínimo, o de la dirección fija del productor si la cargó. Ensayo centrado en `representative_point()` del lote, largo `min(400 m, lo que entre)`. Si no entra, baja repeticiones hasta 3 (con advertencia). Mínimo 230 m netos con 3 repeticiones; si no, error "El lote no alcanza para un ensayo mínimo: necesitás X m de ancho y 230 m de largo útiles." (OV4)

**Bloques.** Grupos de franjas vecinas, una por tratamiento, orden aleatorio por bloque con `numpy.random.default_rng(semilla)`. Repeticiones = dato del usuario (default 4); con 2, error que bloquea. Si la dirección fija deja los bloques a favor del gradiente: solo advertencia "los bloques cruzan ambientes" (OV5). Sin históricos: advertencia "bloqueo a ciegas"; con históricos, gradiente estimado con `rinde ~ x + y` en UTM.

**Simulador** (D7, hecho en `backend/simulate.py`). Rinde base 9.000 kg/ha + efecto + gradiente suave por posición (500 kg/ha de loma a bajo + ondulación) + efecto aleatorio por franja (σ 200) + ruido por punto (σ 600). Cosecha a 6 km/h, 1 punto/s, pasadas en serpentina, con cabeceras, retraso de flujo, 2% outliers y 5% puntos lentos.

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
- Mapa vacío con "Dibujá el lote o subí un GeoJSON" y botón "Cargar ejemplo (Pergamino)".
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
