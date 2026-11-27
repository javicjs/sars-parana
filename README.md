# El Paraná desde el radar — Dancing with the SARs

Proyecto para el **NASA Space Apps Challenge 2026 · Dancing with the SARs**. Usa datos de radar
**NISAR (NASA-ISRO, banda L)** para seguir la crecida del río Paraná de 2026 en el valle de
inundación y las islas entre **Rosario y Victoria**. Cubre dos cosas:

1. **Estacionalidad:** cómo cambia el agua desde junio (aguas medias) hasta noviembre.
2. **La crecida de oct–nov 2026** (Súper Niño): cuánto se inunda y dónde, incluida el agua
   **debajo de la vegetación**, que el óptico no ve.

## Datos
| Qué | Fuente |
|---|---|
| NISAR L2 GCOV, órbita descendente 111 / frame 105, HH + HV, 11 pasadas (21/06 → 12/11/2026) | ASF DAAC / NASA Earthdata |
| Altura del río (Rosario, Victoria) | INA / Prefectura Naval Argentina |
| Validación óptica | Sentinel-2 (días despejados) |

## Método
1. Recorte del AOI leyendo solo la ventana necesaria del HDF5 (streaming con `earthaccess`).
2. Filtro de **Lee** (speckle) y reproyección a una grilla común WGS84 de ~40 m.
3. **Umbral de agua** con Otsu sobre HH (dB), reforzado con **HV** (el agua es muy oscura en HV aunque el viento aclare HH), y **log-ratio** contra la pasada de junio.
4. Clases: agua permanente · agua nueva · **vegetación inundada** (HH sube ≥3 dB por doble rebote y HH supera a HV por más de 6 dB).
   El **cauce** sale de JRC Global Surface Water (ocurrencia ≥ 75 %) y el **valle de inundación** de JRC `extent`.
5. Áreas en km² por fecha, cruzadas con la altura del río.

## Resultados incluidos en el repo
`data/processed/` trae lo que usa la app: `stats.csv`, `meta.json` y `png/` (comprimidos, ~13 MB).
Los `.tif` y `.npz` no se versionan (ver `.gitignore`); se regeneran con el pipeline.
`data/masks/` guarda las máscaras (JRC y sesgo) para poder reproducir los resultados.

## Despliegue (Streamlit Community Cloud)
share.streamlit.io → *New app* → repo de GitHub, rama `main`, archivo principal `app/streamlit_app.py`.

## Estructura
```
src/config.py         AOI, órbita, umbrales
src/granules.py       inventario de pasadas NISAR (URLs)
src/nisar_io.py       lectura/recorte de GCOV + búsqueda en ASF
src/procesamiento.py  Lee, Otsu, log-ratio, clasificación
src/pipeline.py       todo junto → data/processed/ (o processed_o89/ con NISAR_ORBITA=89)
app/streamlit_app.py  dashboard
notebooks/01_pipeline_colab.ipynb
tests/sintetico.py    datos falsos para probar sin internet
```

## Cómo correrlo
```bash
pip install -r requirements.txt
# Opción A (Colab): abrir notebooks/01_pipeline_colab.ipynb
# Opción B (local, con cuenta Earthdata):
python -m src.pipeline --stream
streamlit run app/streamlit_app.py
```
Las alturas del río (INA, Rosario y Victoria) están en `data/alturas_ina.csv` (columnas `fecha,estacion,altura_m`; son los reportes diarios del INA; para las pasadas que cayeron en fin de semana, 21/06 y 31/10, se usó el reporte del 19/06 y del 30/10).
Prueba sin internet: `python tests/sintetico.py && python -m src.pipeline --local data/raw`.

**Credenciales:** nunca en el código. Usá Colab Secrets, variables de entorno
`EARTHDATA_USERNAME`/`EARTHDATA_PASSWORD` o `~/.netrc`.

## Segunda órbita (89, ascendente)
Mismo AOI desde otro ángulo, para ver si patrones como el halo junto al cauce son del terreno o de la
geometría de la órbita 111. Se elige con la variable `NISAR_ORBITA` (por defecto `111`); los resultados
van a `data/processed_o89/` y la app muestra un selector si esa carpeta existe.
```bash
NISAR_ORBITA=89 python -m src.granules --buscar            # arma src/granules_o89.json desde ASF
NISAR_ORBITA=89 python -m src.granules --buscar --frame N  # si hay varios frames, elegir el que cubre el AOI
NISAR_ORBITA=89 python -m src.pipeline --stream
```
En Colab: sección 7 del notebook. La referencia seca de esa órbita es su primera pasada.
Resultado (12 pasadas, 20/06 al 23/11, frame 161): en las 9 fechas comparables con la órbita 111 (un día de
diferencia) las áreas inundadas tienen correlación 0,995 y diferencia mediana de 8,5 %; el halo brillante
y la franja seca de la 111 no aparecen en la 89 (zona con sesgo 0,0 % contra 6,5 %).

## Validación óptica
`data/validacion/` tiene dos recortes Sentinel-2 (19/06 y 08/11) que la app muestra junto a NISAR
(ver `data/validacion/README.md`).

## Limitaciones
- Viento sobre el agua → superficie rugosa → puede subestimar el agua abierta.
- Zonas urbanas: doble rebote propio de los edificios, no se clasifican como inundación.
- El cauce permanente (JRC) es fijo en todas las fechas, aunque el río real cambia de ancho con el nivel.
- La pasada del 07/10 es dudosa (probable lluvia o viento).
- Antes del 31/10 los productos son PROVISIONAL (CRID P05023) y desde esa fecha son V1 (P05036): puede haber pequeños saltos de calibración.

Licencia MIT.
