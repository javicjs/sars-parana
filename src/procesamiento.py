"""Detección de inundación con SAR banda L: log-ratio + umbral de agua.

Física en dos líneas:
- Agua abierta = espejo: el pulso rebota lejos del satélite → HH muy oscuro.
- Vegetación inundada (pajonales/monte de las islas) = doble rebote agua-tallo →
  HH se pone MÁS brillante que en seco. En banda L (24 cm) la señal atraviesa el
  dosel, por eso NISAR ve el agua debajo de la vegetación, cosa que el óptico no.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import uniform_filter
from skimage.filters import threshold_otsu

# Códigos de clase del mapa de inundación
SECO, AGUA_PERMANENTE, AGUA_NUEVA, VEG_INUNDADA = 0, 1, 2, 3
CLASES = {
    SECO: ("Seco / sin cambio", "#00000000"),
    AGUA_PERMANENTE: ("Agua permanente (cauce)", "#1f4e9c"),
    AGUA_NUEVA: ("Agua nueva (inundado)", "#36a2eb"),
    VEG_INUNDADA: ("Vegetación inundada", "#f28e2b"),
}


def to_db(lin: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10.0 * np.log10(np.where(lin > 0, lin, np.nan))


def lee_filter(img: np.ndarray, size: int = 5) -> np.ndarray:
    """Filtro de Lee para speckle (sobre potencia lineal, NaN-safe)."""
    valid = np.isfinite(img)
    x = np.where(valid, img, 0.0)
    w = uniform_filter(valid.astype("float32"), size)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = uniform_filter(x, size) / w
        sq = uniform_filter(x * x, size) / w
        var = np.maximum(sq - mean**2, 0)
        noise = np.nanmean(var) if np.isfinite(var).any() else 0
        k = var / (var + noise)
        out = mean + k * (x - mean)
    out[~valid] = np.nan
    return out.astype("float32")


def remuestrear(img: np.ndarray, factor: int) -> np.ndarray:
    """Promedio por bloques (en lineal) para bajar resolución, NaN-safe."""
    if factor <= 1:
        return img
    h, w = (img.shape[0] // factor) * factor, (img.shape[1] // factor) * factor
    b = img[:h, :w].reshape(h // factor, factor, w // factor, factor)
    with np.errstate(invalid="ignore"):
        return np.nanmean(b, axis=(1, 3)).astype("float32")


def umbral_agua(hh_db: np.ndarray, fallback: float = -18.0) -> float:
    """Otsu sobre el histograma de HH (dB). Si la imagen casi no tiene agua y el
    umbral sale absurdo, usa el valor físico de referencia."""
    v = hh_db[np.isfinite(hh_db)]
    if v.size < 1000:
        return fallback
    v = np.clip(v, -35, 5)
    t = float(threshold_otsu(v))
    # En escenas con poca agua el histograma es unimodal y Otsu corta tierra vs. tierra
    # (pasó con NISAR V1: -12 dB → duplicaba el área). Solo aceptamos cortes físicamente plausibles.
    return t if -24.0 <= t <= -16.0 else fallback


def log_ratio(post_lin: np.ndarray, pre_lin: np.ndarray) -> np.ndarray:
    """LR = 10·log10(post/pre) en dB. >0 más brillante, <0 más oscuro."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return (10.0 * np.log10(post_lin / pre_lin)).astype("float32")


HV_WATER_DB = -26.0  # en HV el agua queda muy oscura aunque el viento aclare HH


def clasificar(hh_post_db, hh_pre_db, lr_db, t_post, t_pre,
               lr_veg=3.0, lr_new=-3.0, hv_post_db=None, hv_pre_db=None,
               planicie=None, cauce=None, zona_lr=None) -> np.ndarray:
    """Mapa de clases combinando umbral de agua, log-ratio y máscaras auxiliares.

    planicie: bool, solo se clasifica inundación adentro (evita falsos en cultivos).
    cauce:    bool, agua permanente conocida (JRC) aunque el radar no la vea oscura.
    zona_lr:  bool, zona con sesgo radiométrico estático: ahí manda el log-ratio.
    """
    water_post = hh_post_db < t_post
    water_pre = hh_pre_db < t_pre
    if hv_post_db is not None:
        water_post |= (hv_post_db < HV_WATER_DB) & (hh_post_db < t_post + 6)
    if hv_pre_db is not None:
        water_pre |= (hv_pre_db < HV_WATER_DB) & (hh_pre_db < t_pre + 6)
    if cauce is not None:
        water_pre |= cauce
        water_post |= cauce

    cls = np.zeros(hh_post_db.shape, dtype="uint8")
    cls[water_post & water_pre] = AGUA_PERMANENTE
    cls[water_post & ~water_pre] = AGUA_NUEVA
    # Agua nueva marginal: oscureció fuerte aunque no cruce el umbral absoluto
    cls[(cls == SECO) & (lr_db <= lr_new) & (hh_post_db < t_post + 3)] = AGUA_NUEVA
    if zona_lr is not None:
        cls[(cls == SECO) & zona_lr & (lr_db <= lr_new)] = AGUA_NUEVA
    veg = (lr_db >= lr_veg) & ~water_post
    if hv_post_db is not None:
        # Doble rebote: HH sube mucho más que HV → razón HH/HV alta
        veg &= (hh_post_db - hv_post_db) > 6.0
    cls[(cls == SECO) & veg] = VEG_INUNDADA
    if planicie is not None:
        cls[~planicie & np.isin(cls, [AGUA_NUEVA, VEG_INUNDADA])] = SECO
    cls[~np.isfinite(hh_post_db) | ~np.isfinite(hh_pre_db)] = 255  # sin dato
    return cls


def areas_km2(cls: np.ndarray, res_m: float) -> dict:
    px = (res_m / 1000.0) ** 2
    return {nombre: float((cls == k).sum() * px) for k, (nombre, _) in CLASES.items() if k != SECO}


def a_rgb_falso_color(hh_db, hv_db) -> np.ndarray:
    """Composición R=HH, G=HV, B=HH/HV para visualizar (uint8 RGBA)."""
    def esc(a, lo, hi):
        return np.clip((a - lo) / (hi - lo), 0, 1)
    r = esc(hh_db, -25, 0)
    g = esc(hv_db, -32, -8)
    b = esc(hh_db - hv_db, 0, 15)
    rgb = np.dstack([r, g, b])
    alpha = np.isfinite(hh_db) & np.isfinite(hv_db)
    rgb = np.nan_to_num(rgb)
    return np.dstack([(rgb * 255).astype("uint8"), (alpha * 255).astype("uint8")])


def clases_a_rgba(cls: np.ndarray) -> np.ndarray:
    out = np.zeros(cls.shape + (4,), dtype="uint8")
    for k, (_, hexc) in CLASES.items():
        h = hexc.lstrip("#")
        rgba = [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [int(h[6:8], 16) if len(h) == 8 else 210]
        out[cls == k] = rgba
    return out
