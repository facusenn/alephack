# Ensayos de ejemplo

Cinco diseños generados por el prototipo del motor sobre `../lote_demo/` (92 ha, sin análisis de suelo ni mapas de rinde: la productividad histórica sale solo de NDVI). Sirven como casos para la demo y como referencia del contrato que tiene que producir el motor.

Cada carpeta tiene:

- `escenario.json`: lo que cargó el productor (tratamientos, máquinas, repeticiones). Es la entrada del motor.
- `propuesta.json`: la salida del motor, que consume el asistente para discutir con el productor: ancho de franja, cómo aplica cada máquina, orientación y alternativas, bloques con score y orden de tratamientos, tabla de zonas con score de prioridad, balance de posiciones, limitaciones (`bloquea` / `advierte` / `info`) y preguntas para el productor.
- `franjas.geojson`: franjas en EPSG:4326 con `bloque`, `franja` y `tratamiento`.
- `diseno.png`: score de prioridad por píxel y franjas sobre el NDVI de años secos. Gris: exclusiones. Azul: bajos sin salida.

Todos usan 4 bloques, aleatorización balanceada por posición y semilla `20261128`. El motor eligió franjas casi norte-sur (77,6°) porque dan franjas más largas con el mismo score; la orientación es una pregunta abierta al productor.

## Resumen

| Ensayo | Objetivo | Tratamientos | Franja | Área | Qué muestra en la demo |
|---|---|---|---|---|---|
| `maiz_nutreo_n` | `fertilizacion_n` | Urea 135 / Urea 35 + Nutreo N / Urea 35 | 36 m | 36,5 ha | Producto que dice reemplazar urea: el motor arma el testigo de urea reducida, calcula el N de cada tratamiento y combina dos máquinas (fertilizadora al voleo 18 m en 2 pasadas, pulverizadora 28 m cortando secciones) |
| `fertilizacion_p` | `fertilizacion_p` | MAP / Nuevo P | 8,4 m | 7,8 ha | Advierte que los tratamientos no aportan el mismo P2O5 (52 vs 45 kg/ha) y que el nuevo producto suma S y Zn; pide testigo sin P y P Bray |
| `soja_fungicida` | `general` | Testigo / Fungicida | 28 m | 24,3 ha | Pulverizadora más ancha que el cabezal: se cosechan 2 pasadas centrales y se descartan 4,9 m por lado |
| `maiz_densidad` | `por_ambiente` | 60k / 75k / 90k | 8,4 m | 10,8 ha | Ensayo de dosis cuya respuesta depende del ambiente; franjas largas que cruzan zonas |
| `maiz_hibridos` | `general` | Híbrido habitual / A / B | 8,4 m | 10,5 ha | Caso simple con sembradora; útil como primer ejemplo |

## Efectos de la cosecha simulada

Cada `escenario.json` trae `efectos_demo`: el efecto verdadero de cada tratamiento sobre el testigo, en kg/ha, que usa la cosecha simulada. Están elegidos para que el resultado sea verosímil y para que la demo muestre los distintos estados del informe, no para predecir la respuesta real de estos productos.

| Ensayo | Testigo | Efecto verdadero | Por qué | Informe esperado (cosecha semilla 1) |
|---|---|---|---|---|
| `maiz_hibridos` | Híbrido habitual | A +300, B +600 | Diferencias entre híbridos del 3 al 7% sobre 9.000 kg/ha | Conviene: +650 kg/ha |
| `maiz_densidad` | 75k | 60k −400, 90k +200 | Bajar densidad pierde más de lo que gana subirla en un ambiente medio | Conviene 90k, con IC que cruza 0 |
| `fertilizacion_p` | MAP | Nuevo P +120 | A igual P, una fuente nueva difiere poco (aporta además S y Zn) | Puede ser, con poca seguridad |
| `maiz_nutreo_n` | Urea 135 | Urea 35 + Nutreo N −650, Urea 35 −900 | Sacar 100 kg de urea (46 kg de N) cuesta rinde; el producto (0,3 kg de N) recupera una parte | No hay evidencia de que rinda más |
| `soja_fungicida` | Testigo | Fungicida +150 | Respuesta típica del 3 al 5% sobre 3.500 kg/ha | Puede ser, con poca seguridad |

## Ejemplo de diálogo (urea vs Nutreo N)

Productor: "Pongo 135 kg de urea en maíz y quiero probar Nutreo N de UPL."

Asistente (a partir de `maiz_nutreo_n/propuesta.json`):
1. Nutreo N se aplica foliar, 6 L/ha en V6, y aporta unos 0,3 kg de N; la urea aporta 62 kg. No se comparan a igual dosis: se prueba si permite bajar la urea. Propone 3 tratamientos, incluido Urea 35 sola, para saber si el efecto es del producto o de que el lote tenía N.
2. La franja queda de 36 m por la fertilizadora al voleo y la pulverizadora; el ensayo ocupa 36,5 ha. Ofrece bajar a 3 bloques o usar otra máquina.
3. Pregunta nitratos de presiembra, antecesor, cómo aplica la urea, quién pulveriza en V6 y precios.
4. Muestra que los bloques esquivan los bajos del centro-este y pregunta si se anegan.

## Advertencias

- Las afirmaciones sobre Nutreo N (dosis, reemplazo de 100 kg de urea) son de UPL; no se encontró etiqueta ni ensayos independientes. La densidad del producto no se conoce: se asumió 1 kg/L.
- Los umbrales (P Bray, nitratos, largos mínimos) están pendientes de validar con un agrónomo.
- Las preguntas sobre el lote (manchas, mitad norte sembrada más tarde, bajos) salen de los datos del lote demo; con otro lote cambian.
