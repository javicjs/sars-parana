"""Pipeline completo: granulos NISAR → recortes alineados → clases → stats + PNG para la app.

Uso (Colab o local):
    python -m src.pipeline --local data/raw          # si ya bajaste los .h5
    python -m src.pipeline --stream                  # lee en remoto con earthaccess

Órbita (por defecto la 111 descendente): NISAR_ORBITA=89 python -m src.pipeline --stream
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

from . import config as C
from . import procesamiento as P
from .granules import GRANULES

# Grilla destino común en WGS84 (todas las fechas quedan píxel a píxel alineadas)
DEG = C.OUT_RES_M / 111_320.0
W = int(round((C.AOI_BBOX[2] - C.AOI_BBOX[0]) / DEG))
H = int(round((C.AOI_BBOX[3] - C.AOI_BBOX[1]) / DEG))
DST_TRANSFORM = from_bounds(*C.AOI_BBOX, W, H)
DST_CRS = "EPSG:4326"
RES_M_EFECTIVA = C.OUT_RES_M  # aprox. (lon se achica por cos(lat); se corrige en áreas)
PX_KM2 = (DEG * 111.32) * (DEG * 111.32 * np.cos(np.radians(np.mean(C.AOI_BBOX[1::2]))))


def a_grilla_comun(arr, transform, crs):
    dst = np.full((H, W), np.nan, dtype="float32")
    reproject(arr, dst, src_transform=transform, src_crs=crs, src_nodata=np.nan,
              dst_transform=DST_TRANSFORM, dst_crs=DST_CRS, dst_nodata=np.nan,
              resampling=Resampling.average)
    return dst


def guardar_tif(path, arr, dtype="float32", nodata=np.nan):
    with rasterio.open(path, "w", driver="GTiff", height=H, width=W, count=1, dtype=dtype,
                       crs=DST_CRS, transform=DST_TRANSFORM, nodata=nodata,
                       compress="deflate") as dst:
        dst.write(arr.astype(dtype), 1)


def procesar_fecha(fuente, fecha: str):
    """Recorta, filtra speckle y lleva a la grilla común. Devuelve dict de dB."""
    from .nisar_io import leer_recorte

    rec = leer_recorte(fuente, C.AOI_BBOX, C.POLS)
    out = {}
    for pol, lin in rec["data"].items():
        lin_f = P.lee_filter(lin, 5)
        out[pol] = a_grilla_comun(lin_f, rec["transform"], rec["crs"])  # lineal
    np.savez_compressed(C.PROC_DIR / f"{fecha}_lin.npz", **out)
    return out


def cargar_fecha(fecha):
    z = np.load(C.PROC_DIR / f"{fecha}_lin.npz")
    return {k: z[k] for k in z.files}


def productos_y_stats(fechas: list[str], crid: dict[str, str]):
    from . import mascaras as M

    base = cargar_fecha(C.BASELINE_DATE)
    hh_pre_db = P.to_db(base["HHHH"])
    hv_pre_db = P.to_db(base["HVHV"]) if "HVHV" in base else None
    t_pre = P.umbral_agua(hh_pre_db, C.HH_WATER_DB)
    todas = {f: P.to_db(cargar_fecha(f)["HHHH"]) for f in fechas}
    plan, fuente = M.planicie(todas, C.HH_WATER_DB)
    cauce = M.cauce_permanente()
    zona = M.zona_sesgo(hh_pre_db, plan)
    M.guardar("planicie", plan)
    M.guardar("zona_sesgo" + C.SUFIJO, zona)  # el sesgo depende de la geometría de cada órbita
    print(f"planicie: {fuente} · cauce JRC: {'sí' if cauce is not None else 'no'} · "
          f"zona con sesgo: {zona.mean() * 100:.1f}% del AOI")
    png = C.PROC_DIR / "png"
    png.mkdir(exist_ok=True)

    filas = []
    for f in fechas:
        d = cargar_fecha(f)
        hh, hv = P.to_db(d["HHHH"]), P.to_db(d.get("HVHV", np.full_like(d["HHHH"], np.nan)))
        lr = P.log_ratio(d["HHHH"], base["HHHH"])
        t = P.umbral_agua(hh, C.HH_WATER_DB)
        hv_ok = hv if np.isfinite(hv).any() else None
        cls = P.clasificar(hh, hh_pre_db, lr, t, t_pre, C.LR_FLOODED_VEG_DB, C.LR_NEW_WATER_DB,
                           hv_ok, hv_pre_db, planicie=plan, cauce=cauce, zona_lr=zona)

        guardar_tif(C.PROC_DIR / f"{f}_HH_db.tif", hh)
        if hv_ok is not None:
            guardar_tif(C.PROC_DIR / f"{f}_HV_db.tif", hv)
        guardar_tif(C.PROC_DIR / f"{f}_clases.tif", cls, "uint8", 255)
        Image.fromarray(P.a_rgb_falso_color(hh, hv)).save(png / f"{f}_falsocolor.png")
        Image.fromarray(P.clases_a_rgba(cls)).save(png / f"{f}_clases.png")
        lr_vis = np.clip((np.nan_to_num(lr) + 10) / 20, 0, 1)
        Image.fromarray(_cmap_rdbu(lr_vis, np.isfinite(lr))).save(png / f"{f}_logratio.png")

        fila = {"fecha": f, "umbral_hh_db": round(t, 2), "crid": crid.get(f, "")}
        px = {k: int((cls == k).sum()) for k in P.CLASES}
        for k, (nombre, _) in P.CLASES.items():
            if k != P.SECO:
                fila[nombre] = round(px[k] * PX_KM2, 2)
        fila["Total inundado (km²)"] = round(
            (px[P.AGUA_NUEVA] + px[P.VEG_INUNDADA]) * PX_KM2, 2)
        fila["cobertura_valida_%"] = round(100 * float((cls != 255).mean()), 1)
        filas.append(fila)

    df = pd.DataFrame(filas)
    df.to_csv(C.PROC_DIR / "stats.csv", index=False)
    meta = {"bbox": C.AOI_BBOX, "aoi": C.AOI_NAME, "baseline": C.BASELINE_DATE,
            "track": C.TRACK, "frame": C.FRAME, "orbita": C.ORBITA,
            "direccion": C.FLIGHT_DIRECTION, "res_m": C.OUT_RES_M, "fechas": fechas}
    (C.PROC_DIR / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return df


def _cmap_rdbu(v, valid):
    """Rojo (oscureció → agua) – blanco – azul (brilló → veg. inundada)."""
    r = np.where(v < 0.5, 0.8, 0.8 - (v - 0.5) * 1.4)
    g = 1 - np.abs(v - 0.5) * 1.6
    b = np.where(v > 0.5, 0.8, 0.8 - (0.5 - v) * 1.4)
    rgb = np.clip(np.dstack([r, g, b]), 0, 1)
    a = (valid & (np.abs(v - 0.5) > 0.1)).astype("uint8") * 220
    return np.dstack([(rgb * 255).astype("uint8"), a])


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--local", help="carpeta con los .h5 descargados")
    g.add_argument("--stream", action="store_true", help="leer remoto vía earthaccess")
    g.add_argument("--solo-productos", action="store_true", help="ya hay *_lin.npz")
    a = ap.parse_args(argv)
    C.PROC_DIR.mkdir(parents=True, exist_ok=True)
    if not a.solo_productos and not GRANULES:
        raise SystemExit(f"No hay inventario para la órbita {C.ORBITA}: corré antes "
                         f"NISAR_ORBITA={C.ORBITA} python -m src.granules --buscar")

    hechas = []
    if a.solo_productos:
        hechas = sorted(p.name[:10] for p in C.PROC_DIR.glob("*_lin.npz"))
    else:
        if a.stream:
            import earthaccess
            # Reusa la sesión si ya se hizo login en el mismo kernel; si no, variables de entorno o ~/.netrc
            if not getattr(getattr(earthaccess, "__auth__", None), "authenticated", False):
                for strat in ("environment", "netrc"):
                    try:
                        if earthaccess.login(strategy=strat).authenticated:
                            break
                    except Exception:
                        pass
                else:
                    raise SystemExit("Sin login: definí EARTHDATA_USERNAME/PASSWORD o ~/.netrc")
            fs = earthaccess.get_fsspec_https_session()
        for gr in GRANULES:
            try:
                if a.stream:
                    with fs.open(gr["url"], "rb", block_size=8 * 1024 * 1024) as fobj:
                        procesar_fecha(fobj, gr["date"])
                else:
                    procesar_fecha(Path(a.local) / (gr["name"] + ".h5"), gr["date"])
                hechas.append(gr["date"])
                print("OK", gr["date"])
            except Exception as e:  # una fecha mala no frena el resto
                print("ERROR", gr["date"], e)
    if not hechas:
        raise SystemExit("No se procesó ninguna fecha; revisá los mensajes ERROR de arriba.")
    if C.ORBITA != "111":
        C.BASELINE_DATE = sorted(hechas)[0]  # la referencia seca es la primera pasada de esa órbita
    crid = {g["date"]: g["crid"] for g in GRANULES}
    print(productos_y_stats(sorted(hechas), crid))


if __name__ == "__main__":
    main()
