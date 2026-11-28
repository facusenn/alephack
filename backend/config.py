"""Umbrales del motor. Fuente al lado de cada valor; a validar con un agrónomo."""

# Simulador (design doc, "Especificación del motor"). Valores de maíz; para otros cultivos
# gradiente y ruidos se escalan con el rinde base (misma variabilidad relativa).
BASE_YIELD_KG_HA = 9000
CROP_BASE_YIELD_KG_HA = {     # rindes de referencia de zona núcleo, orden de magnitud para la demo
    "maíz": 9000, "soja": 3500, "trigo": 4000, "girasol": 2500, "sorgo": 6000, "cebada": 4000,
}
GRADIENT_KG_HA = 500          # loma -> bajo, en maíz
POINT_NOISE_SD = 600          # ruido por punto de monitor, en maíz
STRIP_EFFECT_SD = 200         # efecto aleatorio por franja (outside voice #2, decisión D7), en maíz
HARVEST_SPEED_KMH = 6.0
LOG_INTERVAL_S = 1.0          # => ~1,67 m entre puntos
OUTLIER_SHARE = 0.02
SLOW_SHARE = 0.05

# Geometría
HEADLAND_M = 20               # cabecera descontada
FLOW_DELAY_M = 15             # guía OFN p.34: descartar los primeros ~15 m de cada pasada

# Limpieza
MIN_SPEED_KMH = 3.0
IQR_K = 1.5                   # regla por defecto (D4)
SD_K = 2.0                    # regla OFN ±2 DE (guía OFN p.35, 49)
MIN_CLEAN_POINTS = 100        # Kharel 2019

REF_GRAIN_PRICE_USD_T = {     # precio de referencia editable (nov 2026, orden de magnitud para la demo)
    "maíz": 180, "soja": 300, "trigo": 200, "girasol": 350, "sorgo": 160, "cebada": 190,
}
# Topes de la API (revisión /review D2): un pedido no puede colgar la notebook de la demo
MAX_STRIPS = 200              # franjas por pedido a /analyze
MAX_TOTAL_STRIP_M = 60_000    # largo sumado de las franjas (~36 mil puntos simulados)
MAX_ZONE_FEATURES = 50        # zonas excluidas por pedido
MAX_BODY_BYTES = 50_000_000   # 413 arriba de 50 MB (docs/SPEC.md)
MIN_MACHINE_WIDTH_M = 1.0     # un ancho menor hace que el motor recorra el lote cada pocos mm
MAX_REPS = 10
ZONE_BUFFER_M = 0.5           # la zona excluida se amplía para no dejar puntos sueltos en el borde
MIN_BLOCKS_TO_ANALYZE = 3     # con menos bloques por tratamiento el informe se bloquea (OV7)

# Semáforo (design doc D8 / 2A); a validar con un agrónomo
P_RED = 0.70                  # debajo: rojo
P_GREEN = 0.90                # desde acá, sin advertencias y con margen > 0: verde
F_ALPHA = 0.10                # prueba F "significativa" en modo A (guía OFN: p > 0,10 = sin evidencia)
OFN_NO_EVIDENCE_P = 0.10      # guía OFN p.40: desde acá, "sin evidencia"
OFN_EVIDENCE = [              # guía OFN p.40: texto según p-valor (bilateral)
    (0.05, "evidencia fuerte"),
    (OFN_NO_EVIDENCE_P, "alguna evidencia"),
    (1.01, "sin evidencia de diferencia"),
]

# Columnas de puntos: único lugar donde se definen (red flag #3 de la eng review)
POINT_COLUMNS = ["x", "y", "strip_id", "block", "treatment", "pass_id",
                 "dist_in_pass", "speed_kmh", "yield_kg_ha"]
