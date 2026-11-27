"""Lectura de productos NISAR L2 GCOV (HDF5) y recorte al área de estudio.

Estructura esperada (NISAR GCOV product spec):
    /science/LSAR/GCOV/grids/frequencyA/
        HHHH, HVHV      -> gamma0 (potencia lineal) por polarización
        xCoordinates    -> coordenadas X (m) del centro de píxel
        yCoordinates    -> coordenadas Y (m)
        projection      -> atributo 'epsg_code'
        mask            -> 0 = inválido / 255 = fill (según versión)
Si la ruta cambia, `explorar()` imprime el árbol para ajustarla.
"""
from __future__ import annotations

import numpy as np
import h5py
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

GRID = "/science/LSAR/GCOV/grids/frequencyA"


def explorar(h5file, max_items: int = 200):
    """Imprime el árbol del HDF5 (útil la primera vez para verificar rutas)."""
    with h5py.File(h5file, "r") as f:
        items = []
        f.visititems(lambda n, o: items.append((n, getattr(o, "shape", ""))))
        for n, s in items[:max_items]:
            print(n, s)


def _find_grid(f: h5py.File) -> str:
    if GRID in f:
        return GRID
    hits = []
    f.visit(lambda n: hits.append(n) if n.endswith("frequencyA/HHHH") else None)
    if not hits:
        raise KeyError("No encontré frequencyA/HHHH en el archivo; corré explorar().")
    return "/" + hits[0].rsplit("/", 1)[0]


def _epsg(f: h5py.File, grid: str) -> int:
    proj = f[f"{grid}/projection"]
    for key in ("epsg_code", "epsg"):
        if key in proj.attrs:
            return int(np.array(proj.attrs[key]).ravel()[0])
    return int(np.array(proj[()]).ravel()[0])


def leer_recorte(h5file, bbox_wgs84, pols=("HHHH", "HVHV")) -> dict:
    """Lee solo la ventana del AOI. `h5file` puede ser una ruta local o un
    file-like (earthaccess.open), en cuyo caso solo se bajan los chunks necesarios."""
    with h5py.File(h5file, "r") as f:
        g = _find_grid(f)
        epsg = _epsg(f, g)
        x = f[f"{g}/xCoordinates"][()]
        y = f[f"{g}/yCoordinates"][()]
        xmin, ymin, xmax, ymax = transform_bounds("EPSG:4326", f"EPSG:{epsg}", *bbox_wgs84)

        cols = np.where((x >= xmin) & (x <= xmax))[0]
        rows = np.where((y >= ymin) & (y <= ymax))[0]
        if cols.size == 0 or rows.size == 0:
            raise ValueError("El AOI no cae dentro de este frame.")
        c0, c1, r0, r1 = cols.min(), cols.max() + 1, rows.min(), rows.max() + 1

        out = {}
        for p in pols:
            if p in f[g]:
                out[p] = f[f"{g}/{p}"][r0:r1, c0:c1].astype("float32")
        if "mask" in f[g]:
            m = f[f"{g}/mask"][r0:r1, c0:c1]
            valid = (m > 0) & (m < 255)
            for p in out:
                out[p][~valid] = np.nan

    dx = float(x[1] - x[0])
    dy = float(y[1] - y[0])  # negativo si y decrece (norte arriba)
    transform = from_origin(x[c0] - dx / 2, y[r0] - dy / 2, dx, abs(dy))
    return {"data": out, "transform": transform, "crs": f"EPSG:{epsg}", "res": dx}


def buscar_granulos(bbox, start, end, track=None, frame=None):
    """Busca GCOV en ASF con asf_search (requiere internet, p. ej. en Colab)."""
    import asf_search as asf

    lon0, lat0, lon1, lat1 = bbox
    wkt = f"POLYGON(({lon0} {lat0},{lon1} {lat0},{lon1} {lat1},{lon0} {lat1},{lon0} {lat0}))"
    kw = dict(dataset="NISAR", processingLevel="GCOV", intersectsWith=wkt, start=start, end=end)
    if track:
        kw["relativeOrbit"] = track
    if frame:
        kw["frame"] = frame
    res = asf.search(**kw)
    return [
        {"name": r.properties["sceneName"], "date": r.properties["startTime"][:10],
         "url": r.properties["url"]}
        for r in res
    ]
