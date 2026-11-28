# Frontend de Demeter

Una página HTML con JS vanilla (módulos ES) y Leaflet, sin build. Estilos según `DESIGN.md` (raíz del repo).

## Correrlo

Hace falta un servidor estático en la **raíz del repo**, porque la página lee `/data/sample/...`:

```bash
python -m http.server 8000      # desde la raíz del repo
# abrir http://localhost:8000/frontend/
```

Abrir `index.html` con doble clic no funciona: los módulos ES y `fetch` necesitan `http://`.

## Modo ejemplo

Mientras no está la API, `js/api.js` lee los 5 ensayos de `data/sample/ensayos_ejemplo/`. Atajos para revisar pantallas y grabar la demo:

- `/frontend/?ejemplo=maiz_hibridos#diseno` precarga el lote demo y ese ensayo en el paso Diseño.
- `&bloque=2` además acerca el mapa al bloque 2.
- Claves: `maiz_hibridos`, `soja_fungicida`, `maiz_nutreo_n`, `maiz_densidad`, `fertilizacion_p`.
- `/frontend/?ejemplo=maiz_hibridos#informe` abre el informe. `&semaforo=A` usa el otro modo de semáforo y `&color=rinde` pinta el mapa por rinde.
- Solo `maiz_hibridos` tiene informe de ejemplo (`data/sample/informe_ejemplo/maiz_hibridos.json`); en los demás, el Informe ofrece abrir ese.

## Estructura

```
index.html          encabezado, stepper, mapa + panel
styles.css          tokens de DESIGN.md + componentes
js/app.js           estado, navegación por #hash, cargando/error
js/api.js           fuente de datos (hoy: modo ejemplo)
js/map.js           mapa: satelital (Esri) o plano, lote, franjas, bloques, leyenda, norte, escala
js/colors.js        color de cada tratamiento (testigo rayado, dosis en verdes, productos categóricos)
js/screens/         ensayo.js, diseno.js, informe.js
vendor/             Leaflet 1.9.4, Leaflet.draw 1.0.4 y fuentes (woff2), con sus licencias
```

## Para conectar la API

- FastAPI tiene que servir `frontend/` y, mientras se use el modo ejemplo, `data/sample/`.
- Agregar en `js/api.js` un modo `api` con los mismos métodos (`design`, y después `simulate`/`analyze`) y poner `canRerandomize: true`. Las pantallas no cambian.
- `design()` tiene que devolver `{ proposal, strips }`: `proposal` con la forma de `propuesta.json` y `strips` con la de `franjas.geojson` (EPSG:4326, propiedades `bloque`, `franja`, `tratamiento`).
- `analyze()` (simular cosecha + analizar) tiene que devolver un JSON con la forma de `data/sample/informe_ejemplo/maiz_hibridos.json`. Lo que usa la pantalla:
  - `control`, `headline_treatment`, `grain_price_usd_t`, `title`, `crop`, `seed`, `model`.
  - `contrasts[tratamiento]`: los campos de `backend/analyze.contrasts()` (`estimate`, `se`, `ci_low`, `ci_high`, `df`, `p_beats_control`) más `p_value`, `extra_cost_usd_ha`, `margin_usd_ha`, `break_even_kg_ha`, `p_beats_break_even` y `status: {A, B}`, con un estado de semáforo por modo: `conviene`, `no_paga`, `poca_seguridad`, `sin_evidencia` o `f_no_significativa`. El semáforo lo decide el motor; la pantalla solo lo muestra.
  - `f_test: {F, df_num, df_den, p_value}`.
  - `single_strip: {treatment, comparisons, min, max}`: el rango de las comparaciones franja contra franja, nunca un par elegido.
  - `true_effects`: solo en la demo con cosecha simulada.
  - `cleaning: {rule, rule_label, counts}`, con los conteos de `backend/clean.clean()`.
  - `strip_means: [{strip, block, treatment, yield_kg_ha, n_points}]`, donde `strip` es la `franja` del GeoJSON.
  - `warnings: [{level, message, strips}]`: las franjas listadas se marcan con borde ámbar.
  - `blocked: null | {treatment, blocks}` deja el informe en estado "Bloqueado".
- Los números del JSON de ejemplo salen de un DBCA calculado igual que `contrasts()` (promedios por franja, IC t con gl residuales) sobre una cosecha simulada con efectos reales A +300 y B +600 kg/ha. Los umbrales del modo A del semáforo (0,90 y 0,70 sobre la probabilidad de pagar el insumo, F con p ≤ 0,10) son una propuesta a validar.

## Pendiente

- Herramienta de zona excluida + "Recalcular" en el Informe (necesita el motor).
- Formulario completo con chips de origen, labores, históricos y el chat del asistente en el paso Ensayo.
- Experto más cercano junto a las advertencias.

## Mapa satelital

El fondo por defecto es Esri World Imagery (necesita internet; se pide con las coordenadas del lote). Si las imágenes no cargan, el mapa pasa solo al plano y lo avisa. El selector "Satélite | Plano" está arriba a la izquierda.
