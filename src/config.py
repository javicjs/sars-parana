"""Configuración central del proyecto Dancing with the SARs — Paraná."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"

# Área de estudio: valle de inundación e islas entre Rosario (SF) y Victoria (ER)
# (lon_min, lat_min, lon_max, lat_max) en WGS84
AOI_BBOX = (-60.80, -33.05, -60.35, -32.55)
AOI_NAME = "Rosario – Victoria (Paraná medio-inferior)"

# Órbita NISAR a procesar. Se elige con la variable de entorno NISAR_ORBITA (por defecto "111").
#   "111": descendente, frame 105 (≈19:08 hora local) → resultados en data/processed/
#   "89" : ascendente → resultados en data/processed_o89/ (el frame se fija al armar el inventario
#          con `python -m src.granules --buscar`, ver README)
ORBITAS = {
    "111": dict(track=111, frame=105, direccion="DESCENDING", sufijo=""),
    "89": dict(track=89, frame=None, direccion="ASCENDING", sufijo="_o89"),
}
ORBITA = os.environ.get("NISAR_ORBITA", "111")
if ORBITA not in ORBITAS:
    raise SystemExit(f"NISAR_ORBITA={ORBITA!r} no válida; opciones: {', '.join(ORBITAS)}")
TRACK = ORBITAS[ORBITA]["track"]
FRAME = ORBITAS[ORBITA]["frame"]
FLIGHT_DIRECTION = ORBITAS[ORBITA]["direccion"]
SUFIJO = ORBITAS[ORBITA]["sufijo"]          # sufijo para carpetas/máscaras propias de cada órbita
PROC_DIR = ROOT / "data" / f"processed{SUFIJO}"

# Ventana temporal (los datos PROVISIONAL arrancan el 17/06/2026)
START = "2026-06-01T00:00:00Z"
END = "2026-12-31T23:59:59Z"

# Fecha de referencia "seca" para el log-ratio (primera pasada disponible).
# Para otras órbitas el pipeline usa la primera fecha de su inventario.
BASELINE_DATE = "2026-06-21"

# Polarizaciones disponibles en modo DHDH (doble pol. horizontal)
POLS = ["HHHH", "HVHV"]

# Resolución de salida para la app (m). GCOV viene a ~20 m; 40 m alcanza y pesa 4x menos.
OUT_RES_M = 40

# Umbrales de clasificación (dB) — se recalibran con Otsu, estos son los fallback
HH_WATER_DB = -18.0           # agua abierta: HH muy oscuro (reflexión especular)
LR_FLOODED_VEG_DB = 3.0       # vegetación inundada: HH sube ≥3 dB vs. baseline (doble rebote)
LR_NEW_WATER_DB = -3.0        # agua nueva: HH baja ≥3 dB vs. baseline

# Estaciones hidrométricas para cruzar con datos oficiales (INA / Prefectura)
STATIONS = {
    "Rosario": {"lat": -32.945, "lon": -60.630, "alerta": 5.00, "evacuacion": 5.25},
    "Victoria": {"lat": -32.618, "lon": -60.155, "alerta": None, "evacuacion": None},
}

# Valle de inundación (islas): desde la margen este del cauce principal hasta el borde este
# del AOI. Trazado a mano sobre el radar; se reemplaza por JRC 'extent' si está disponible.
PLANICIE_POLY = [
    (-60.716, -32.550), (-60.707, -32.634), (-60.690, -32.719), (-60.668, -32.803),
    (-60.651, -32.887), (-60.614, -32.972), (-60.592, -33.050),
    (-60.350, -33.050), (-60.350, -32.550),
]
