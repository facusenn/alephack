# Guía OFN: ensayos en franjas replicadas

Resumen accionable de `OFN15_FarmerFieldGuideDigital-V1.pdf` (Iowa Soybean Association, On-Farm Network, "Guide to On-Farm Replicated Strip Trials"). Unidades convertidas a métrico. Entre corchetes, la página del PDF.

Cada punto indica cómo impacta en la plataforma: **[bloquea]**, **[advierte]**, **[motor]** (regla del diseño), **[limpieza]**, **[análisis]**, **[asistente/form]** (dato a recopilar).

## Diseño del ensayo

- La unidad experimental es la franja (una o más pasadas de sembradora/aplicadora/cosechadora). La cantidad de franjas que entran en el lote define cuántas repeticiones son posibles. [8-9] **[motor]**
- Pocos tratamientos: 2 o 3 por ensayo. Más tratamientos con máquinas anchas reducen las repeticiones. [11] **[advierte]** si hay más de 3.
- Repetir cada tratamiento 4 o más veces (recomendación fuerte). [10-11] Coincide con nuestro mínimo de 3 y advertencia con menos de 4.
- Las franjas deben recorrer el largo del lote. [11] **[motor]**
- No ubicar tratamientos en cabeceras (tránsito, plagas, compactación). [11] **[motor]**
- Mantener constante todo el manejo salvo el tratamiento: mismo híbrido/variedad, curasemilla, fecha de siembra, fecha de cosecha, control de malezas y plagas. [11] **[asistente/form]** y **[advierte]** si el manejo registrado difiere entre franjas.
- Ensayos de curasemilla/inoculante: testigo con la misma base de curasemilla sin el producto, mismo híbrido e idealmente mismo lote de semilla. [18] **[asistente/form]**
- Aleatorizar, pero usar también el conocimiento del productor: evitar que todas las franjas de un tratamiento caigan sobre el mismo patrón (desagües/drenajes, manejo previo, ensayos de años anteriores, gradientes de suelo). [11-13] **[motor]** + **[asistente/form]**: preguntar por patrones conocidos del lote.
- Tendencias espaciales (este-oeste, por ejemplo) sesgan la comparación si no hay bloques ni aleatorización. [13] Refuerza bloques perpendiculares al gradiente.
- Bordes (buffers) entre tratamientos para evitar contaminación cruzada, especialmente en dosis de N: la franja de dosis baja "roba" N a la vecina de dosis alta. [14] **[motor]**: buffer opcional o descartar los surcos de borde en el análisis.
- Ensayos de dos factores: un factor a lo largo de los surcos y otro perpendicular. Las franjas perpendiculares deben tener al menos ~90 m (300 ft) de ancho para tener datos de monitor confiables. [15] **[motor]** (fuera del MVP, pero la regla queda).

## Por tipo de máquina

- **Sembradora:** maíz suele ser simple porque el ancho coincide con el cabezal; soja es más difícil por diferencia de anchos. Métodos: sembradora dividida (split-planter), prescripción (requiere mando eléctrico o hidráulico) o manual (pasadas alternadas). [17-20] **[asistente/form]**: método de implementación.
- **Pulverizadora:** se puede aplicar a favor o en contra del surco; si es perpendicular, franjas de ~90 m. Cuidar momento de aplicación (estado fenológico), compatibilidad de mezcla y seguir marbete/protocolo. [21-23] **[asistente/form]**: estado fenológico objetivo, mezcla.
- **Fertilizadora:** preferible con GPS y caudalímetro. Calibrar. Al voleo (discos), los bordes de la pasada reciben distinta dosis que el centro: un tratamiento de una sola pasada es poco confiable. [24-26] **[advierte]** si el tratamiento con fertilizadora al voleo ocupa una sola pasada.
- **Viento/deriva:** aplicar en días sin viento o ensanchar las franjas. [26, 29] **[asistente/form]** + **[advierte]**. Se conecta con la regla de manejo de dirección por vientos del CLAUDE.md.
- **Aplicación aérea:** tratamientos más anchos que una pasada (el sistema está calibrado para solapar) y verificar que el aplicador registre datos espaciales. [27-29] **[advierte]**.
- **Labranza:** pasadas a favor de los surcos; anchos de implemento compatibles con siembra y cosecha completas. [30-31] **[motor]**.
- **Sin GPS en la máquina de aplicación:** registrar manualmente dónde se aplicó. [26] **[asistente/form]**.

## Cosecha

- Sin rinde georreferenciado el ensayo no está completo. [32] Coincide con nuestro mínimo bloqueante.
- Plan de cosecha definido antes de sembrar. [32] **[asistente/form]**.
- Cosechar todo el ensayo el mismo día; si no se puede, al menos cada repetición/bloque completo el mismo día. [32, 36] **[advierte]**.
- Usar una sola cosechadora (evita diferencias de calibración). [32] **[advierte]** si hay más de una.
- El ancho del cabezal debe calzar con cada tratamiento (pasadas completas). Ej.: franja de 9 m cosechada con cabezal de 12 m mezcla tratamientos. [32-33] Coincide con regla bloqueante de ancho compatible.
- Monitor con firmware actualizado y GPS funcionando. Calibrar por cultivo, híbrido y nivel de humedad (en maíz, calibraciones distintas por encima y por debajo de 20% de humedad). [33] **[advierte]**.
- Cosechar a favor de los surcos; si se cosecha en ángulo (común en soja), franjas más anchas. [34] **[asistente/form]**.

## Limpieza y control de calidad de datos

- Superponer as-applied/as-planted, rinde e imagen de fin de campaña; seleccionar "pasadas limpias": un solo tratamiento, mismo híbrido, mismo día, todo lo demás constante. [34] **[limpieza]**
- Eliminar cabeceras y los primeros ~15 m (50 ft) de cada pasada por el retraso de flujo de la cosechadora. [34] **[limpieza]**: valor default en el archivo de umbrales.
- Usar imágenes para mapear encharcamientos, cambios de híbrido, fallas de N u otros problemas. Si un problema afecta a un tratamiento en una zona, eliminar esa zona de **todos** los tratamientos. [35] **[limpieza]**. Aplica a Sentinel-2/drone.
- Outliers: picos altos al inicio del flujo y ceros con el cabezal girando sin cosechar. El glosario define outlier como fuera de ±2 desvíos estándar. [35, 49] **[limpieza]**. Nota: el doc del producto dice ±3 DE; decidir y dejarlo en config.
- Cambios de humedad de 2 puntos o más respecto de la calibración son señal de error de rinde. [36] **[limpieza]** + **[advierte]**.
- Velocidad de cosecha constante y similar entre tratamientos. [36] **[limpieza]**.
- Si hay varios híbridos, el ensayo solo sirve si cada híbrido tiene suficientes repeticiones. [36] **[advierte]**.
- Si el ensayo no cumple los requisitos mínimos, OFN no lo publica ni lo agrega a la red; el productor igual recibe sus datos. [36] Compatible con nuestro esquema bloquea/advierte; útil si a futuro agregamos resultados entre productores.

## Contexto para interpretar resultados

- El rinde solo no cuenta toda la historia (ej. insecticida en un año sin plaga). Registrar lluvias, conteo de plantas, enfermedades, suelo e imágenes. [37] **[asistente/form]** + red de expertos: estas son las mediciones a pedir.

## Análisis

- Se analizan promedios por franja (unidad experimental), no puntos del monitor como repeticiones. [39-42] **[análisis]**
- Dos tratamientos: prueba de aleatorización (permutar etiquetas manteniendo los pares de cada repetición) o t pareada. [39-41] **[análisis]**: implementable y explicable al productor.
- Más de dos tratamientos: LSD, usarlo solo si hay al menos una diferencia significativa (ANOVA significativo). [42-43] **[análisis]**
- Lenguaje para el productor según p-valor [40] **[análisis]** (texto del informe):
  - p > 0,10: sin evidencia de diferencia.
  - 0,05 a 0,10: alguna evidencia.
  - p < 0,05: evidencia fuerte.
- Un resultado no significativo puede significar que no hay efecto o que hubo mucha variabilidad o pocas repeticiones: el informe debe decirlo. [40] **[análisis]**
- Hacer siempre el análisis económico, aun sin significancia: respuesta de equilibrio (break-even = costo extra / precio del grano) y probabilidad de superar el break-even. [43-45] **[análisis]**. Coincide con "probabilidad de superar al testigo" y margen del CLAUDE.md.
- A futuro: combinar resultados de varios sitios y años da intervalos y curvas de riesgo más útiles que un solo ensayo. [43-45] (fuera del MVP; argumento de pitch para la red).
