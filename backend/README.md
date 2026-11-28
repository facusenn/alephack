# Motor de ambientación, zonificación y diseño de ensayos

Prototipo en Python que, a partir del contorno de un lote, baja datos satelitales y climáticos, ambienta y zonifica el lote, y propone un diseño de ensayo en franjas (bloques, ancho de franja, aleatorización, limitaciones y preguntas para el productor). Está pensado como base del backend: hoy son scripts de línea de comandos que leen y escriben archivos en una carpeta por lote; la API FastAPI los va a envolver.

Los ejemplos de salida están en `data/sample/ensayos_ejemplo/` y los datos del lote de prueba en `data/sample/lote_demo/`.

## Instalación

```bash
python -m venv .venv
.venv/Scripts/pip install -r backend/requirements.txt   # Windows; en Linux/Mac: .venv/bin/pip
```

Earth Engine necesita un proyecto de Google Cloud habilitado y credenciales:

```bash
gcloud auth application-default login --scopes=https://www.googleapis.com/auth/earthengine,https://www.googleapis.com/auth/cloud-platform
export GEE_PROJECT=<id-del-proyecto>
```

Planetary Computer y NASA POWER no necesitan credenciales.

## Pipeline

Todos los scripts reciben el contorno del lote (KMZ, KML o GeoJSON) y una carpeta de datos del lote, donde leen y escriben. Orden:

```bash
K=data/sample/lote_demo/lote_demo.kmz
D=datos/mi_lote
python backend/engine/sentinel_ndvi.py    $K $D [2025-09-01/2026-05-31]   # NDVI de cada fecha de la campaña actual
python backend/engine/gee_terrain_soil.py $K $D                           # relieve FABDEM y suelo SoilGrids
python backend/engine/gee_climate_ndvi.py $K $D                           # clima mensual 1991-hoy y NDVI de pico por campaña
python backend/engine/nasa_power.py       $K $D                           # clima diario casi en tiempo real
python backend/engine/zoning.py           $K $D                           # ambientación y zonificación
# opcionales, si el productor tiene datos:
python backend/engine/yield_maps.py       $K <carpeta_csv_rinde> $D       # después correr zoning.py de nuevo
python backend/engine/soil_analysis.py cargar $K <analisis.xlsx> $D
# diseño:
python backend/engine/trial_design.py     $K $D <escenario.json>
```

| Módulo | Qué hace | Salidas principales |
|---|---|---|
| `field_io.py` | Lee el contorno (KMZ, KML, GeoJSON); describe posiciones en lenguaje de productor ("al suroeste"); lee `GEE_PROJECT` | - |
| `sentinel_ndvi.py` | Sentinel-2 L2A desde Planetary Computer: recorta al lote, enmascara nubes con la banda SCL, corrige el desplazamiento de +1000 de reflectancia (desde 2022), descarta fechas con menos de 90% de píxeles válidos. También baja Copernicus DEM | `ndvi_AAAA-MM-DD.tif` |
| `gee_terrain_soil.py` | FABDEM (relieve sin árboles ni edificios) y pendiente; SoilGrids 0-5 cm | `fabdem_y_pendiente.tif`, `soilgrids_0-5cm.tif` |
| `gee_climate_ndvi.py` | Clima mensual en el centro del lote: lluvia CHIRPS y ERA5-Land, evaporación real y potencial, temperaturas, días >35 °C, heladas, PDSI (TerraClimate). NDVI de pico (percentil 90 dic-mar) de cada campaña desde 2019 con Sentinel-2 armonizado | `clima_mensual.csv`, `ndvi_campanias/` |
| `nasa_power.py` | NASA POWER mensual y diario (lluvia, temperatura, evapotranspiración, humedad de suelo, viento) | `nasa_power_mensual.csv`, `nasa_power_diario.csv` |
| `zoning.py` | Ambientación y zonificación (ver abajo) | `capas_zonificacion.tif`, `zonas.geojson`, `zonificacion_resumen.json`, `clima_por_campania.csv`, figuras |
| `terrain.py` | Relieve con Google GEM-15, bajos sin salida, escurrimiento y comparación de modelos de elevación contra el lidar satelital GEDI. Sus funciones `priority_flood` y `d8_accumulation` las usa el diseño | `relieve_gem15.tif` |
| `yield_maps.py` | Carga mapas de rinde en CSV, los limpia informando cuántos puntos sacó y por qué, y los lleva a la grilla del lote | `rindes_z/`, `rindes_reporte.json` |
| `soil_analysis.py` | Genera el template de Excel de análisis de suelo y carga uno completo con validación | `suelo_capas.tif`, `suelo_muestras.geojson`, `suelo_reporte.json` |
| `trial_design.py` | Diseño del ensayo (ver abajo) | `diseno_<ensayo>/propuesta.json`, `franjas.geojson`, `diseno.png` |
| `synthetic_data.py` | Solo para pruebas: genera un mapa de rinde y un análisis de suelo sintéticos, con errores a propósito | `*_SINTETICO*` |

## Cómo funciona la ambientación y zonificación (`zoning.py`)

1. **Clasificación climática de campañas.** Suma la lluvia CHIRPS de octubre a marzo de cada campaña y la compara con los terciles de 1991-2020: por debajo del primer tercil es seca, por encima del segundo es húmeda. Junto con días de calor, balance lluvia - evaporación potencial y PDSI queda en `clima_por_campania.csv`.

2. **Productividad relativa por campaña.** Para cada campaña toma el NDVI de pico (o el mapa de rinde si existe, que tiene prioridad) y lo normaliza dentro del lote: `z = (valor - media del lote) / desvío del lote`. Así se comparan zonas entre años distintos sin que pese el cultivo, la rotación ni la lluvia total del año. La fuente usada en cada campaña queda registrada.

3. **Capas de ambientación.**
   - `z_medio`: promedio de z entre campañas (productividad relativa histórica).
   - `z_desvio`: desvío de z entre campañas (inestabilidad: zonas que a veces rinden bien y a veces mal).
   - `z_secos`: promedio de z en campañas secas. Es la capa más informativa: en años buenos el NDVI satura y el lote parece homogéneo; en años secos aparece la heterogeneidad (en el lote demo el CV dentro del lote se triplicó en 2022/23).

4. **Exclusiones.** Con las fechas de NDVI de la campaña actual calcula, para cada píxel, la correlación entre su curva de NDVI y la curva mediana del lote. Los píxeles con correlación menor a 0,6 se comportan distinto (otro cultivo, monte, casco, laguna); se limpian con una apertura morfológica y se descartan las manchas menores a 0,5 ha.

5. **Grupos de manejo.** Agrupa en 2 (k-means) las curvas de NDVI de la campaña actual. Si los picos difieren en 7 días o más, probablemente hubo fechas de siembra o cultivos distintos; el motor no puede poner un bloque que cruce esa línea en paralelo a las franjas.

6. **Zonas de productividad.** K-means con 3 grupos sobre `z_medio` (con peso doble), `z_desvio` y la altura FABDEM, excluyendo exclusiones y un borde de 2 píxeles (píxeles mezclados con alambrados y caminos). Los valores extremos se recortan para que no dominen. Se ordenan en baja, media y alta y se suavizan con un filtro de moda. Si el lote es homogéneo, las zonas difieren poco: el motor no fuerza zonas donde no las hay.

7. **Resumen para el asistente.** `zonificacion_resumen.json` tiene campañas con tipo, fuente, NDVI y CV; exclusiones con superficie y posición; grupos de manejo con superficie, fecha de pico y posición; hectáreas por zona. El diseño lo usa para generar preguntas al productor sin texto fijo.

## Cómo funciona el diseño (`trial_design.py`)

**Entrada:** `escenario.json` con nombre, objetivo, tratamientos, repeticiones, máquinas que aplican tratamientos (ancho, si es al voleo, ancho de sección), ancho del cabezal, semilla y, opcional, orientación fija y detalle de insumos por tratamiento. Ver ejemplos en `data/sample/ensayos_ejemplo/*/escenario.json`.

1. **Bajos sin salida.** Rellena las depresiones de FABDEM (algoritmo priority-flood) y marca como bajo todo lo que acumula 3 cm o más, ensanchado 20 m porque el modelo es de 30 m. Penaliza la prioridad de esos píxeles y genera advertencias por bloque.

2. **Score de prioridad por píxel (0-100).** Combina estabilidad (`z_desvio` bajo), representatividad (`z_medio` cerca de 0) y representatividad en años secos. Según el objetivo:
   - `general` (fungicida, híbridos, inoculantes): solo esas tres.
   - `por_ambiente` (densidad, dosis): igual, pero la selección de bloques intenta cubrir las zonas de productividad.
   - `fertilizacion_p`: suma prioridad donde el P Bray está bajo, si hay análisis cargado.
   - `fertilizacion_n`: suma prioridad donde los nitratos están bajos y cubre zonas.

   La tabla de zonas de `propuesta.json` muestra el score promedio de cada zona.

3. **Ancho de franja.** El menor ancho que todas las máquinas que aplican tratamientos pueden cubrir (pasadas completas, o cortando secciones si la máquina las tiene) y que contiene al menos una pasada completa de cabezal. Una máquina al voleo necesita al menos 2 pasadas, porque los bordes de una sola pasada reciben distinta dosis. Si el cabezal no llena la franja, se cosechan pasadas centradas y el margen funciona como borde. Si no hay ancho posible por debajo de 60 m, el diseño se bloquea y propone alternativas.

4. **Bloques candidatos.** Para cada orientación (eje largo del lote y perpendicular, o la que fije el productor) recorre todas las posiciones posibles cada medio ancho de franja. Descuenta cabeceras (20 m), exclusiones (con 10 m de margen) y 15 m de retraso de flujo de la cosechadora en cada punta. Cada franja del bloque debe tener el mismo tramo útil; se descartan bloques con menos de 150 m netos.

5. **Ensayo de uniformidad virtual.** A cada bloque candidato le aplica el historial: si las franjas de un mismo bloque ya diferían en NDVI (o rinde) en campañas anteriores, el bloque tiene sesgo de origen. El score del bloque (0-100) pesa:
   - 30%: diferencia histórica entre franjas (`z_medio`).
   - 20%: diferencia entre franjas en años secos.
   - 10%: ruido dentro de cada franja.
   - 15%: desbalance de grupos de manejo entre franjas.
   - 15%: prioridad promedio.
   - 10%: superficie en bajos.

6. **Selección.** Toma los mejores bloques que no se superpongan; si el objetivo cubre zonas, primero elige el mejor bloque de cada zona. Entre orientaciones elige la de más bloques válidos; si los scores empatan (diferencia menor a 5), la de franjas más largas, y deja la otra como alternativa.

7. **Aleatorización balanceada.** Rota cíclicamente un orden aleatorio y sortea qué bloque recibe cada rotación: cada tratamiento ocupa cada posición un número parejo de veces. La semilla queda en la propuesta.

8. **Limitaciones y preguntas.** Cada limitación tiene nivel `bloquea`, `advierte` o `info`. Además de las generales (menos de 3 bloques, menos de 4 repeticiones, más de 3 tratamientos, franja ancha, bloques en bajos, desbalance de manejo, sin rinde, sin suelo), cada objetivo agrega las suyas:
   - **Fósforo:** igualdad de P2O5 entre tratamientos, otros nutrientes, voleo en una pasada, testigo sin P, P Bray por bloque.
   - **Nitrógeno:** N por tratamiento, testigo de urea reducida obligatorio cuando un producto "reemplaza" urea, productos que casi no aportan N, bordes entre franjas, desnitrificación en bajos.

   Las preguntas para el productor salen de los datos del lote (exclusiones, grupos de manejo, campañas raras, bajos) y del tipo de ensayo.

**Salida (`propuesta.json`)**, que consume el asistente para discutir con el productor: ancho de franja y cómo lo cubre cada máquina, orientación y alternativas, bloques con orden de tratamientos y métricas, zonas con score de prioridad, balance de posiciones, fuentes de datos usadas, N aportado (si aplica), limitaciones y preguntas.

## Configuración

Todos los umbrales están en el diccionario `CFG` al principio de `trial_design.py` (y `CLEAN` en `yield_maps.py`), con el origen de cada valor. Están pendientes de validar con un agrónomo, en especial los de P Bray y nitratos.

## Tests

```bash
python -m pytest backend/tests
```

Cubren ancho de franja (una máquina, pulverizadora más ancha que el cabezal, voleo más pulverizadora con secciones, caso imposible), aleatorización balanceada, N por tratamiento, relleno de depresiones y posiciones relativas.

## Limitaciones conocidas

- El relieve satelital a 30 m no resuelve bien lotes muy planos; los bajos detectados son orientativos. La altimetría del monitor del productor o un relevamiento lidar con drone deberían reemplazarlo cuando existan.
- FABDEM es solo para uso no comercial; GEM-15 (CC-BY) dio más ruido en el lote demo. Hay que resolverlo antes de comercializar.
- `yield_maps.py` y `soil_analysis.py` usan la grilla de `capas_zonificacion.tif`, así que `zoning.py` corre antes; para incorporar los rindes hay que correr `zoning.py` de nuevo.
- Desde la API (`POST /trials/{id}/suelo`) el suelo se guarda por ensayo en `data/trials/<id>/suelo/` y `run_design(..., soil_dir=...)` lo lee de ahí; por línea de comandos va a la carpeta del lote.
- La detección de exclusiones y grupos de manejo usa solo la campaña actual.
- Los días de calor de ERA5-Land y NASA POWER no coinciden en valor absoluto; sirven para comparar años entre sí.
- Licencias: FABDEM CC BY-NC-SA 4.0; GEM-15 y SoilGrids CC-BY 4.0; Sentinel-2, CHIRPS, ERA5-Land, TerraClimate y NASA POWER abiertos con atribución; Earth Engine gratuito para uso no comercial.
