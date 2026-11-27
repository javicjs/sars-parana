"""Genera .h5 falsos con la estructura NISAR GCOV para probar el pipeline sin internet.
Simula: cauce permanente + islas que se inundan progresivamente (agua abierta y
vegetación inundada) a medida que avanza la crecida."""
import sys
from pathlib import Path

import h5py
import numpy as np
from rasterio.warp import transform_bounds

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config as C  # noqa: E402
from src.granules import GRANULES  # noqa: E402

EPSG = 32720
RES = 20.0


def main(out=C.RAW_DIR):
    out.mkdir(parents=True, exist_ok=True)
    xmin, ymin, xmax, ymax = transform_bounds("EPSG:4326", f"EPSG:{EPSG}", *C.AOI_BBOX)
    xmin, ymin, xmax, ymax = xmin - 3000, ymin - 3000, xmax + 3000, ymax + 3000
    x = np.arange(xmin, xmax, RES) + RES / 2
    y = np.arange(ymax, ymin, -RES) - RES / 2
    X, Y = np.meshgrid((x - x.min()) / np.ptp(x), (y - y.min()) / np.ptp(y))
    rng = np.random.default_rng(0)
    cauce = np.abs(X - 0.35 - 0.05 * np.sin(Y * 8)) < 0.03
    islas = (X > 0.4) & (X < 0.85)
    # "altura" de terreno en las islas; se inunda donde altura < nivel
    terreno = rng.random(X.shape) * 0 + (np.sin(X * 13) * np.cos(Y * 11) + 1) / 2

    n = len(GRANULES)
    for i, g in enumerate(GRANULES):
        nivel = 0.05 + 0.6 * (i / (n - 1)) ** 2  # crecida que acelera hacia nov
        hh_db = np.full(X.shape, -9.0)            # campo/tierra
        hv_db = np.full(X.shape, -16.0)
        hh_db[islas] = -8.0
        hv_db[islas] = -14.0
        inund = islas & (terreno < nivel)
        abierta = inund & (terreno < nivel * 0.5)
        hh_db[inund & ~abierta] = -2.0            # doble rebote
        hv_db[inund & ~abierta] = -15.0
        hh_db[abierta | cauce] = -23.0
        hv_db[abierta | cauce] = -30.0
        speckle = lambda: rng.gamma(4, 1 / 4, X.shape)  # noqa: E731
        hh = 10 ** (hh_db / 10) * speckle()
        hv = 10 ** (hv_db / 10) * speckle()
        with h5py.File(out / f"{g['name']}.h5", "w") as f:
            grid = f.create_group("/science/LSAR/GCOV/grids/frequencyA")
            grid["HHHH"] = hh.astype("float32")
            grid["HVHV"] = hv.astype("float32")
            grid["xCoordinates"] = x
            grid["yCoordinates"] = y
            p = grid.create_dataset("projection", data=EPSG)
            p.attrs["epsg_code"] = EPSG
            grid["mask"] = np.ones(X.shape, dtype="uint8")
        print("sintético", g["date"])


if __name__ == "__main__":
    main()
