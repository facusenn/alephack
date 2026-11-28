# Lote demo

Lote real anonimizado de 92 ha en el sudeste de Córdoba, usado para desarrollar y mostrar la demo. Todos los rasters están en EPSG:32720 (UTM 20S); los vectores, en EPSG:4326.

## Archivos

| Archivo | Contenido | Fuente |
|---|---|---|
| `lote_demo.kmz`, `lote_demo.geojson` | Contorno del lote | Productor (anonimizado) |
| `ndvi_campanias/ndvi_pico_AAAA-AAAA.tif` | NDVI de pico (percentil 90, dic-mar) por campaña 2019/20 a 2025/26, 10 m | Sentinel-2 L2A vía Google Earth Engine (`COPERNICUS/S2_SR_HARMONIZED`), máscara de nubes SCL |
| `fabdem_y_pendiente.tif` | Banda 1: altura sin árboles ni edificios (m). Banda 2: pendiente (%). 30 m | FABDEM vía Earth Engine (`projects/sat-io/open-datasets/FABDEM`) |
| `capas_zonificacion.tif` | Bandas: `z_medio` (productividad relativa media), `z_desvio` (inestabilidad entre campañas), `z_secos` (productividad en años secos), `altura`, `exclusion`, `manejo` (grupos de manejo 2025/26), `zona` (0 baja, 1 media, 2 alta), `dentro`. 10 m | Derivado de NDVI y FABDEM |
| `zonas.geojson` | Polígonos de zonas y exclusiones | Derivado |
| `clima_mensual.csv` | Mensual 1991-2026: lluvia (CHIRPS y ERA5-Land), evaporación real y potencial, temperatura máxima y mínima media, días >35 °C, días con helada, PDSI | CHIRPS, ERA5-Land, TerraClimate vía Earth Engine |
| `clima_por_campania.csv` | Totales oct-mar por campaña y clasificación seco / normal / húmedo por terciles de lluvia 1991-2020 | Derivado de `clima_mensual.csv` |
| `nasa_power_mensual.csv`, `nasa_power_diario.csv` | Lluvia, temperatura, evapotranspiración, humedad de suelo, viento | NASA POWER (API pública, sin credenciales) |

## Lo que muestra el lote (útil para la demo)

- 4 ha de manchas excluidas (bajos y un casco/monte al suroeste) detectadas porque su curva de NDVI no sigue la del lote.
- En 2025/26 la mitad norte llegó al pico de NDVI unas dos semanas después que la sur (posible fecha de siembra distinta).
- 2022/23 fue la campaña más seca (513 mm oct-mar, 40 días >35 °C): la variabilidad dentro del lote se triplicó respecto de un año normal.
- Fuera de las exclusiones el lote es bastante homogéneo; el NDVI de pico satura en años buenos.

## Datos que no están

No hay mapas de rinde ni análisis de suelo reales de este lote. Para probar esas cargas se usan datos sintéticos generados aparte; no subirlos como si fueran reales.

## Licencias a tener en cuenta

- FABDEM: CC BY-NC-SA 4.0, solo uso no comercial. Si el producto se comercializa hay que reemplazarlo.
- Sentinel-2 (Copernicus), CHIRPS, ERA5-Land, TerraClimate y NASA POWER: datos abiertos con atribución.
- Google Earth Engine: gratuito para uso no comercial.
