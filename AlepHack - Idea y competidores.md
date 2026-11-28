# **AlepHack: plataforma de ensayos a escala productor**

*Documento de trabajo del equipo (3 personas). Versión 1, 28/11/2026. Todo es editable: comenten y propongan cambios.*

## **1\. Idea en una línea**

Una plataforma que le permite a un productor diseñar, ejecutar y analizar un ensayo a campo con rigor estadístico, sin saber estadística. El sistema decide bloques, franjas y aleatorización a partir del lote, la maquinaria y los análisis disponibles, valida las condiciones mínimas, advierte lo que falta y conecta al productor con expertos de su zona para las mediciones que no puede hacer solo.

## **2\. Problema**

> * Los "ensayos" de productor suelen ser franjas demostrativas sin repetición: el resultado no se puede separar del efecto ambiente.  
> * Diseñar bien un ensayo exige saber de bloques, aleatorización, ancho de máquina, cabeceras y limpieza de rindes. Pocos productores o asesores lo hacen.  
> * Los datos ya existen (mapas de rinde, ambientaciones, NDVI, análisis de suelo) pero están dispersos y en formatos distintos.  
> * Cuando hace falta una medición extra (fenotipo, raíces, vuelo de drone, muestreo de suelo) el productor no sabe a quién llamar cerca.

## **3\. Principio de diseño: pragmatismo para el usuario**

> * Cargar lo que ya tiene, en el formato que lo tenga. El sistema se adapta, no el productor.  
> * Pocas preguntas, con valores por defecto razonables. Todo lo avanzado es opcional.  
> * El diseño sale listo para cargar en la máquina (prescripción) y para imprimir (plano del ensayo).  
> * El análisis se explica en lenguaje de productor: cuánto rinde más, cuánto gana, qué tan seguro es.

## **4\. Flujo del usuario**

> 1. **Lote:** subir KMZ/KML/shapefile/GeoJSON o dibujar el contorno en el mapa embebido. Marcar zonas a excluir (bajos, alambrados, molinos).  
> 2. **Pregunta del ensayo:** qué quiere comparar (híbrido, densidad, dosis de N/P, fungicida, inoculante, etc.) y cuántos tratamientos. Siempre incluye un testigo.  
> 3. **Maquinaria:** elegir de su parque (sembradora, pulverizadora, fertilizadora, cosechadora) con ancho de labor, si tiene dosis variable y monitor de rinde. Se guarda para próximos ensayos.  
> 4. **Capas opcionales:** ambientación, mapas de rinde históricos, mapa de siembra, NDVI/drone, altimetría, análisis de suelo, conductividad eléctrica.  
> 5. **Diseño automático:** el sistema propone ubicación, orientación, bloques, franjas y aleatorización. Muestra un semáforo de calidad del diseño. El usuario puede mover el ensayo en el mapa y se recalcula.  
> 6. **Exportar:** prescripción (shapefile / ISOXML) para el monitor, plano PDF, y checklist de campo.  
> 7. **Durante la campaña:** cargar mapa "as-applied" y de siembra para verificar que se aplicó lo diseñado. Pedir mediciones a expertos de la zona.  
> 8. **Cosecha:** subir el mapa de rinde crudo. El sistema limpia, analiza y genera el informe con advertencias.

## **5\. Datos de entrada y formatos**

| Dato | Formatos | Uso en el sistema |
| :---- | :---- | :---- |
| Contorno del lote | KMZ, KML, shapefile (zip), GeoJSON, dibujo en mapa | Base del diseño, cálculo de cabeceras |
| Ambientación | shapefile, GeoJSON, GeoTIFF | Bloqueo y covariable |
| Rindes históricos | shapefile de monitor (JD, Case, New Holland, Agleader), CSV con lat/lon | Heterogeneidad, dirección del gradiente, ubicación óptima |
| Drone / satélite | GeoTIFF (NDVI, RGB, multiespectral) | Covariable, monitoreo en campaña |
| Mapa de siembra / as-applied | shapefile, ISOXML | Verificar ejecución del diseño |
| Análisis de suelo | CSV / planilla con puntos georreferenciados o por ambiente | Covariables (MO, P, pH, N-nitratos, textura) |
| Maquinaria | Formulario | Ancho de franja, transiciones, factibilidad de dosis variable |

## **6\. Motor de diseño automático**

### **6.1 Lógica**

> * **Ancho de franja:** mínimo común múltiplo entre el ancho de la máquina que aplica el tratamiento y el cabezal de la cosechadora (ej.: sembradora 10,5 m y cabezal 9 m: franja de 31,5 m o una franja con pasada de cosecha centrada y bordes descartables).  
> * **Orientación:** las franjas siguen la dirección de trabajo del lote; los bloques se ubican perpendiculares al gradiente principal de heterogeneidad (estimado de rindes históricos, ambientación o altimetría), para que cada bloque sea lo más homogéneo posible.  
> * **Ubicación:** el sistema prueba posiciones candidatas dentro del lote y elige la que minimiza la variabilidad dentro de los bloques (o, si el objetivo es respuesta por ambiente, la que cubre todos los ambientes).  
> * **Bloques completos aleatorizados (DBCA)** como diseño por defecto: cada bloque contiene todos los tratamientos en orden aleatorio. Alternativas a futuro: diseño en tablero/parcelas distribuidas en todo el lote, gradientes de dosis.  
> * **Cabeceras y transiciones:** excluir cabeceras (al menos un ancho de cabecera de siembra) y una zona de transición entre cambios de dosis según la latencia del controlador.  
> * **Largo mínimo de franja:** configurable, por defecto suficiente para tener muchos puntos de rinde limpios por franja (ej. 150 a 200 m netos).

### **6.2 Condiciones mínimas (bloquean el diseño si no se cumplen)**

> * Al menos 2 tratamientos, uno de ellos testigo o práctica habitual.  
> * Al menos 3 bloques.  
> * Al menos 3 repeticiones por tratamiento.  
> * Aleatorización dentro de cada bloque (la hace el sistema y queda registrada la semilla).  
> * Ancho de franja compatible con la máquina de aplicación y con el cabezal de cosecha.  
> * Contorno válido y el ensayo entra en el lote descontando cabeceras y exclusiones.  
> * Cosecha con monitor de rinde georreferenciado (o plan alternativo de cosecha por franja con balanza/tolva).

### **6.3 Condiciones importantes (generan advertencia, no bloquean)**

> * Sin análisis de suelo, o análisis sin georreferenciar.  
> * Sin ambientación ni rindes históricos: el bloqueo se hace "a ciegas".  
> * Alta variabilidad dentro de los bloques (CV de rinde histórico por encima de un umbral).  
> * Bloques que cruzan ambientes muy distintos.  
> * Menos de 4 repeticiones (3 es el mínimo, 4 o más da más potencia).  
> * Franjas cortas o pocos puntos de rinde por franja tras la limpieza.  
> * Monitor de rinde sin calibrar en la campaña.  
> * No se cargó el mapa as-applied o difiere del diseño.  
> * Diferencia esperada entre tratamientos menor a la diferencia mínima detectable con ese diseño (análisis de potencia simple).  
> * Autocorrelación espacial fuerte en los residuos del análisis.

## **7\. Análisis**

### **7.1 Preprocesamiento de rindes de cosechadora**

> 1. Recorte al contorno y a las franjas del ensayo, descartando cabeceras, bordes y transiciones.  
> 2. Filtros de máquina: velocidad fuera de rango, ancho de corte parcial, puntos de inicio y fin de pasada, retraso de flujo, humedad fuera de rango, superposición.  
> 3. Filtros estadísticos: valores imposibles, outliers globales (ej. media más o menos 3 desvíos o IQR) y outliers locales (vecindad espacial, ej. índice de Moran local).  
> 4. Corrección a humedad comercial.  
> 5. Reporte de cuántos puntos se eliminaron y por qué (transparencia para el productor y el asesor).

### **7.2 Modelo**

> * Modelo mixto: rinde \= tratamiento \+ covariables (ambiente, MO, P, altimetría, NDVI) \+ bloque (aleatorio) \+ error.  
> * Contemplar la estructura espacial: covariables espaciales y/o modelo con correlación espacial de residuos. Si se detecta autocorrelación, advertir y usar la versión espacial.  
> * Interacción tratamiento por ambiente cuando hay ambientación: "en loma conviene A, en bajo B".  
> * Resultados con intervalo de confianza y probabilidad de que el tratamiento supere al testigo.  
> * Resultado económico: margen por tratamiento con precio de grano y costo del insumo que carga el usuario.

### **7.3 Informe**

> * Una página para el productor: qué ganó, cuánto, qué tan confiable (semáforo).  
> * Detalle técnico para el asesor: tabla ANOVA/modelo, mapas, puntos filtrados, advertencias.  
> * Descarga de datos limpios.

## **8\. Red de expertos por zona**

> * **Perfiles:** agrónomos, operadores de drone, laboratorios de suelo, especialistas en fenotipado, raíces/calicatas, contratistas con dosis variable.  
> * **Datos de cada experto:** ubicación, radio de servicio, especialidades, equipamiento, disponibilidad, tarifa orientativa, valoraciones.  
> * **Match automático:** el sistema sugiere expertos según la ubicación del lote y la medición que el ensayo necesita (ej. "este ensayo de densidad se beneficia de un conteo de plantas a V4").  
> * **Solicitud:** el productor pide el servicio desde el ensayo; el experto sube los datos directamente al ensayo (quedan como capa o covariable).  
> * **Modelo de negocio posible:** comisión por servicio o suscripción de expertos destacados.

## **9\. Competidores y qué aprendemos**

### **Laconik Trial (Australia) \- laconik.com.au/trial**

> * Ensayos en franjas replicadas, hechos con la maquinaria del productor. "Drag and drop" del ensayo en el lote y archivo de prescripción para el controlador.  
> * Necesita contorno, línea AB y mapa de rinde. Sincroniza con John Deere Operations Center; si no, shapefile.  
> * Análisis estadístico automático, salida económica (margen, ROI), NDVI satelital en campaña, descarga de datos crudos.  
> * Producto hermano "Combine": muchos ensayos pequeños aleatorios en todo el lote, mapa de zonas donde se gana o pierde plata.  
> * Clientes: productores y empresas de insumos (Bayer, Syngenta, FMC, Nutrien, GRDC, según los logos del sitio). Acompañamiento de agrónomos propios.  
> * **Gaps observados:** no publican el método estadístico, la limpieza de rindes ni el manejo espacial; no hay red abierta de expertos; integración con marcas que no son John Deere requirió ajustes; no muestran precios; foco Australia.

### **Kultura AG \- kultura-ag.com**

> * SaaS de planificación, ejecución y análisis de ensayos a campo. Precio por ensayo, no por hectárea (según fuentes de búsqueda; el sitio no se pudo leer completo).  
> * Selección de sitio: analizan el lote y prueban ubicaciones candidatas para elegir la más uniforme.  
> * Detección de "ensayos ocultos" en datos históricos de maquinaria (cambios de híbrido, dosis, etc. que el productor hizo sin querer), cruzados con rindes. Mencionan 230 ensayos detectados en una cuenta.  
> * **Gaps observados:** poca información pública sobre métodos y mercado; sin red de expertos visible.

### **Otros a mirar**

> * AgDoIT / IsoFarmResearch, Intent FarmerTrials, TrialEdge (Agriedge).  
> * Paper académico: "A Web-Based Application Leveraging Geospatial Information to Automate On-Farm Trial Design" (arXiv 2502.17326), útil como referencia de algoritmo.

### **Ideas que tomamos para hacer la nuestra más robusta**

> * **Ubicación óptima automática** (Kultura) y **arrastrar y soltar con recálculo** (Laconik).  
> * **Ensayos ocultos en datos históricos** (Kultura): fuera del MVP, pero potente para onboarding ("ya tenés 5 ensayos sin saberlo").  
> * **Salida económica** siempre, no solo kg/ha.  
> * **Monitoreo en campaña con NDVI** para mantener al usuario enganchado entre siembra y cosecha.  
> * **Exportación compatible multimarca** (shapefile \+ ISOXML), no solo John Deere.

### **Nuestros diferenciales**

> * Reglas explícitas: mínimos que bloquean y advertencias que se muestran en el informe. Transparencia del método.  
> * Diseño adaptado a la maquinaria real del productor y a su heterogeneidad.  
> * Red de expertos locales integrada al ensayo (nadie la tiene).  
> * Foco Argentina / Latam: formatos, cultivos, ambientaciones y prácticas locales; español.

## **10\. Alcance del MVP para el hackatón**

### **Entra**

> * Carga de KMZ/KML o dibujo del lote en mapa.  
> * Formulario de tratamientos y maquinaria.  
> * Carga opcional de ambientación o rinde histórico (shapefile/GeoJSON).  
> * Generación automática de DBCA (bloques, franjas, aleatorización) con validación de mínimos y advertencias.  
> * Visualización del diseño en el mapa y exportación a shapefile/GeoJSON.  
> * Carga de rinde de cosecha (puede ser un dataset de ejemplo), limpieza básica y análisis con modelo mixto, informe simple.  
> * Base de expertos con datos de ejemplo y búsqueda por distancia y especialidad.

### **No entra (roadmap)**

> * Integración directa con John Deere / Climate FieldView / otros.  
> * ISOXML completo, ensayos ocultos, NDVI satelital automático, pagos a expertos.

### **Stack sugerido (a discutir)**

> * Frontend: Next.js \+ MapLibre o Leaflet con herramienta de dibujo; Turf.js para geometría en el navegador.  
> * Backend de análisis: Python (FastAPI) con geopandas/shapely para geometrías y KMZ, statsmodels para el modelo mixto.  
> * Base de datos: Postgres con PostGIS (ej. Supabase) para lotes, ensayos y expertos con búsqueda por distancia.

## **11\. Reparto de tareas sugerido (3 personas)**

> * **Persona 1 \- Mapa y carga de datos:** frontend, dibujo/carga de KMZ, visualización de capas y del diseño.  
> * **Persona 2 \- Motor de diseño y análisis:** algoritmo de bloques/franjas, validaciones, limpieza de rindes, modelo e informe.  
> * **Persona 3 \- Expertos, datos y pitch:** base de expertos, búsqueda por zona, datos de ejemplo, presentación y demo.

## **12\. Preguntas abiertas**

> * ¿Tenemos un lote real con rindes históricos y de cosecha para la demo?  
> * ¿Qué cultivo y tipo de ensayo mostramos en la demo (ej. dosis de N en maíz, densidad en soja)?  
> * ¿Umbrales de advertencia (CV, largo mínimo de franja, puntos mínimos por franja): los definimos con un agrónomo?  
> * ¿Modelo de negocio: por ensayo, suscripción, comisión de expertos, venta a empresas de insumos?

## **Fuentes**

> * https\://laconik.com.au/trial/ , /combine/ , /about/ , /case-studies/  
> * https\://kultura-ag.com/ (sitio dinámico, información tomada de resultados de búsqueda)  
> * https\://arxiv.org/pdf/2502.17326  
> * https\://www\.agdoit.com/ , https\://www\.trialedge.agriedge.ma/en , https\://www\.farmprogress.com/crops/ramping-up-tech-for-enhanced-field-trials