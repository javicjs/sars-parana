"""Inventario de granulos NISAR L2 GCOV sobre el AOI.

Órbita 111 (descendente, frame 105): lista fija más abajo. Otras órbitas (p. ej. 89 ascendente):
inventario en src/granules_o<orbita>.json, que se arma con `python -m src.granules --buscar`.


Obtenido de ASF SearchAPI el 23/11/2026. Se puede regenerar con `buscar_granulos()`
en nisar_io.py. Ojo: desde el 31/10 los productos pasan de PROVISIONAL (CRID P05023)
a V1 (CRID P05036): mismo sensor, calibración algo distinta → lo marcamos.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config as C

_BASE = "https://nisar.asf.earthdatacloud.nasa.gov/NISAR"

_D111 = [
    ("023", "20260621T220817_20260621T220852", "P05023", "PROVISIONAL_V1"),
    ("024", "20260703T220817_20260703T220851", "P05023", "PROVISIONAL_V1"),
    ("025", "20260715T220816_20260715T220851", "P05023", "PROVISIONAL_V1"),
    ("028", "20260820T220814_20260820T220849", "P05023", "PROVISIONAL_V1"),
    ("029", "20260901T220814_20260901T220849", "P05023", "PROVISIONAL_V1"),
    ("030", "20260913T220814_20260913T220848", "P05023", "PROVISIONAL_V1"),
    ("031", "20260925T220814_20260925T220848", "P05023", "PROVISIONAL_V1"),
    ("032", "20261007T220814_20261007T220848", "P05023", "PROVISIONAL_V1"),
    ("033", "20261019T220814_20261019T220849", "P05023", "PROVISIONAL_V1"),
    ("034", "20261031T220814_20261031T220849", "P05036", "V1"),
    ("035", "20261112T220815_20261112T220849", "P05036", "V1"),
]


def _granule(cycle, times, crid, coll):
    name = f"NISAR_L2_PR_GCOV_{cycle}_111_D_105_2005_DHDH_A_{times}_{crid}_N_F_J_001"
    return {
        "name": name,
        "date": f"{times[0:4]}-{times[4:6]}-{times[6:8]}",
        "cycle": int(cycle),
        "crid": crid,
        "url": f"{_BASE}/NISAR_L2_GCOV_{coll}/{name}/{name}.h5",
    }


def _inventario_json(orbita: str) -> Path:
    return Path(__file__).with_name(f"granules_o{orbita}.json")


def _cargar():
    if C.ORBITA == "111":
        return [_granule(*g) for g in _D111]
    p = _inventario_json(C.ORBITA)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


GRANULES = _cargar()


def _desde_nombre(r: dict) -> dict | None:
    """Convierte un resultado de ASF en una entrada del inventario. Formato del nombre:
    NISAR_L2_PR_GCOV_<ciclo>_<track>_<A|D>_<frame>_..._<inicio>_<fin>_<CRID>_..."""
    p = r["name"].split("_")
    if len(p) < 14:
        return None
    return {"name": r["name"], "date": r["date"], "cycle": int(p[4]), "track": int(p[5]),
            "direccion": p[6], "frame": int(p[7]), "crid": p[13], "url": r["url"]}


def armar_inventario(frame=None, guardar=True):
    """Busca en ASF (requiere internet) las pasadas de la órbita activa sobre el AOI.
    Si hay varios frames y no se indica cuál, solo los lista."""
    from .nisar_io import buscar_granulos

    sol = [_desde_nombre(r) for r in buscar_granulos(C.AOI_BBOX, C.START, C.END, track=C.TRACK)]
    sol = [g for g in sol if g and g["track"] == C.TRACK and g["direccion"] == C.FLIGHT_DIRECTION[0]]
    if not sol:
        print("ASF no devolvió pasadas para esta órbita/dirección sobre el AOI.")
        return []
    frames = {}
    for g in sol:
        frames.setdefault(g["frame"], set()).add(g["date"])
    print("frames encontrados (frame: nº de fechas):",
          {f: len(d) for f, d in sorted(frames.items())})
    if frame is None and len(frames) > 1:
        print("Hay más de un frame: elegí el que cubre todo el AOI y repetí con --frame <n>.")
        return []
    frame = frame or next(iter(frames))
    out = {}
    for g in sorted(sol, key=lambda g: g["date"]):
        if g["frame"] == frame:
            out[g["date"]] = g  # una pasada por fecha
    out = list(out.values())
    if guardar:
        _inventario_json(C.ORBITA).write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(f"guardado {_inventario_json(C.ORBITA).name}: {len(out)} pasadas, frame {frame}")
    return out


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Inventario de pasadas NISAR de la órbita activa")
    ap.add_argument("--buscar", action="store_true", help="consultar ASF y guardar el inventario")
    ap.add_argument("--frame", type=int, help="frame a usar si hay varios")
    a = ap.parse_args()
    if a.buscar:
        armar_inventario(a.frame)
    else:
        for g in GRANULES:
            print(g["date"], g["crid"], g["name"])
