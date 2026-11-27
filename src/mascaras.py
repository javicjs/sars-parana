"""Máscaras auxiliares para corregir los 4 problemas detectados en los datos reales.

1. Cauce no detectado  -> agua permanente desde JRC Global Surface Water (ocurrencia >= 75 %)
                           + criterio HV (el agua es muy oscura en HV aunque el viento aclare HH).
2. Falsos en cultivos  -> planicie de inundación = JRC 'extent' (agua alguna vez 1984-2021),
                           con fallback solo-SAR (agua en >= 2 fechas, dilatado).
3. Halo brillante       -> zona con sesgo estático (+dB en la fecha base) donde se usa solo el
                           log-ratio, que cancela sesgos multiplicativos constantes.
JRC hay que bajarlo con internet (Colab); el resto se calcula con lo que ya tenemos.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy.ndimage import binary_closing, binary_dilation, binary_fill_holes, gaussian_filter, label

from . import config as C

MASK_DIR = C.ROOT / "data" / "masks"
JRC_URL = ("https://storage.googleapis.com/global-surface-water/downloads2021/"
           "{layer}/{layer}_70W_30Sv1_4_2021.tif")  # tile 70W-60W / 30S-40S cubre el AOI


def _grilla():
    from .pipeline import DST_CRS, DST_TRANSFORM, H, W
    return H, W, DST_TRANSFORM, DST_CRS


def _px_por_m():
    return 1.0 / C.OUT_RES_M


def descargar_jrc(capas=("occurrence", "extent")):
    """Baja las capas JRC (≈200 MB c/u), las recorta a la grilla común y guarda en data/masks/."""
    import urllib.request

    H, W, T, crs = _grilla()
    MASK_DIR.mkdir(parents=True, exist_ok=True)
    for capa in capas:
        tmp = MASK_DIR / f"_jrc_{capa}.tif"
        if not tmp.exists():
            print("bajando", capa, "...")
            urllib.request.urlretrieve(JRC_URL.format(layer=capa), tmp)
        dst = np.zeros((H, W), dtype="float32")
        with rasterio.open(tmp) as src:
            reproject(rasterio.band(src, 1), dst, dst_transform=T, dst_crs=crs,
                      resampling=Resampling.average if capa == "occurrence" else Resampling.max)
        guardar(f"jrc_{capa}", dst)
        tmp.unlink()


def guardar(nombre, arr):
    H, W, T, crs = _grilla()
    MASK_DIR.mkdir(parents=True, exist_ok=True)
    with rasterio.open(MASK_DIR / f"{nombre}.tif", "w", driver="GTiff", height=H, width=W, count=1,
                       dtype="float32", crs=crs, transform=T, compress="deflate") as d:
        d.write(arr.astype("float32"), 1)


def cargar(nombre):
    p = MASK_DIR / f"{nombre}.tif"
    return rasterio.open(p).read(1) if p.exists() else None


# ------------------------------------------------------------------ 1. cauce
def cauce_permanente():
    occ = cargar("jrc_occurrence")
    if occ is None:
        return None
    return occ >= 75  # % del tiempo con agua 1984-2021


# ------------------------------------------------------------------ 2. planicie
def planicie(hh_por_fecha: dict, umbral_db: float = -18.0):
    """Valle de inundación. JRC 'extent' si existe; si no, desde el propio SAR."""
    ext = cargar("jrc_extent")
    if ext is not None:
        m = binary_dilation(ext > 0, iterations=max(1, int(round(300 * _px_por_m()))))
        m = binary_fill_holes(binary_closing(m, iterations=5))
        return m, "JRC extent"
    from rasterio.features import rasterize
    from shapely.geometry import Polygon

    H, W, T, _ = _grilla()
    m = rasterize([Polygon(C.PLANICIE_POLY)], out_shape=(H, W), transform=T).astype(bool)
    return m, "polígono manual (config.PLANICIE_POLY)"


# ------------------------------------------------------------------ 3. halo
def zona_sesgo(hh_base_db: np.ndarray, plan: np.ndarray, umbral_db: float = 2.0):
    """Detecta regiones de brillo anómalo y suave (escala >2 km) dentro de la planicie en la
    fecha base. Ahí el umbral absoluto no sirve, pero el log-ratio sí."""
    v = np.where(np.isfinite(hh_base_db) & plan, hh_base_db, np.nan)
    med = np.nanmedian(v)
    lleno = np.where(np.isfinite(v), v, med)
    sigma = 2000 * _px_por_m()
    suave = gaussian_filter(lleno, sigma)
    return plan & ((suave - med) > umbral_db)
