"""Umbrales del motor. Fuente al lado de cada valor; a validar con un agrónomo."""

# Simulador (design doc, "Especificación del motor")
BASE_YIELD_KG_HA = 9000
GRADIENT_KG_HA = 500          # loma (bloque 1) -> bajo (último bloque)
POINT_NOISE_SD = 600          # ruido por punto de monitor
STRIP_EFFECT_SD = 200         # efecto aleatorio por franja (outside voice #2, decisión D7)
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

# Columnas de puntos: único lugar donde se definen (red flag #3 de la eng review)
POINT_COLUMNS = ["x", "y", "strip_id", "block", "treatment", "pass_id",
                 "dist_in_pass", "speed_kmh", "yield_kg_ha"]
