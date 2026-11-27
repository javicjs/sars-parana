"""Regenera clases, log-ratio y stats a partir de los *_HH_db.tif (sin los .npz ni NISAR).

Útil para recalibrar umbrales sin volver a descargar. Limitación: sin HV no se puede
aplicar la condición HH−HV > 6 dB, así que la vegetación inundada usa solo el log-ratio.
Mantiene los PNG de falso color existentes.

    python -m src.rehacer_desde_tif
"""
import json

import numpy as np
import pandas as pd
import rasterio
from PIL import Image

from . import config as C
from . import procesamiento as P
from .granules import GRANULES
from .pipeline import PX_KM2, _cmap_rdbu, guardar_tif

# Fechas con condiciones anómalas (lluvia/viento): se marcan, no se descartan
DUDOSAS = {"2026-10-07": "Campo +3-4 dB y cauce 'desaparece': probable lluvia o viento"}


def leer(f, pol="HH"):
    p = C.PROC_DIR / f"{f}_{pol}_db.tif"
    return rasterio.open(p).read(1) if p.exists() else None


def main():
    fechas = sorted(p.name[:10] for p in C.PROC_DIR.glob("*_HH_db.tif"))
    crid = {g["date"]: g["crid"] for g in GRANULES}
    from . import mascaras as M

    pre = leer(C.BASELINE_DATE)
    hv_pre = leer(C.BASELINE_DATE, "HV")
    t_pre = P.umbral_agua(pre, C.HH_WATER_DB)
    plan, fuente = M.planicie({f: leer(f) for f in fechas}, C.HH_WATER_DB)
    cauce = M.cauce_permanente()
    zona = M.zona_sesgo(pre, plan)
    M.guardar("planicie", plan)
    M.guardar("zona_sesgo", zona)
    print(f"planicie: {fuente} · cauce JRC: {'sí' if cauce is not None else 'no'} · "
          f"HV: {'sí' if hv_pre is not None else 'no'} · zona con sesgo: {zona.mean()*100:.1f}% del AOI")
    png = C.PROC_DIR / "png"
    png.mkdir(exist_ok=True)
    filas = []
    for f in fechas:
        hh = leer(f)
        lr = (hh - pre).astype("float32")
        t = P.umbral_agua(hh, C.HH_WATER_DB)
        cls = P.clasificar(hh, pre, lr, t, t_pre, C.LR_FLOODED_VEG_DB, C.LR_NEW_WATER_DB,
                           leer(f, "HV"), hv_pre, planicie=plan, cauce=cauce, zona_lr=zona)
        guardar_tif(C.PROC_DIR / f"{f}_clases.tif", cls, "uint8", 255)
        Image.fromarray(P.clases_a_rgba(cls)).save(png / f"{f}_clases.png")
        lr_vis = np.clip((np.nan_to_num(lr) + 10) / 20, 0, 1)
        Image.fromarray(_cmap_rdbu(lr_vis, np.isfinite(lr))).save(png / f"{f}_logratio.png")
        fila = {"fecha": f, "umbral_hh_db": round(t, 2), "crid": crid.get(f, "")}
        for k, (nombre, _) in P.CLASES.items():
            if k != P.SECO:
                fila[nombre] = round(int((cls == k).sum()) * PX_KM2, 2)
        fila["Total inundado (km²)"] = round(fila["Agua nueva (inundado)"] + fila["Vegetación inundada"], 2)
        fila["cobertura_valida_%"] = round(100 * float((cls != 255).mean()), 1)
        fila["nota"] = DUDOSAS.get(f, "")
        filas.append(fila)
    df = pd.DataFrame(filas)
    df.to_csv(C.PROC_DIR / "stats.csv", index=False)
    meta_p = C.PROC_DIR / "meta.json"
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
    meta.update({"bbox": C.AOI_BBOX, "aoi": C.AOI_NAME, "baseline": C.BASELINE_DATE,
                 "track": C.TRACK, "frame": C.FRAME, "res_m": C.OUT_RES_M, "fechas": fechas,
                 "veg_sin_hv": True})
    meta_p.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(df.drop(columns=["nota", "crid"]).to_string(index=False))


if __name__ == "__main__":
    main()
