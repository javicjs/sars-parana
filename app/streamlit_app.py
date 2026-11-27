"""Dashboard: la crecida del Paraná vista por el radar NISAR (Dancing with the SARs)."""
import json
import sys
from pathlib import Path

import folium
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from folium.plugins import SideBySideLayers
from streamlit_folium import st_folium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.procesamiento import CLASES  # noqa: E402

ALTURAS = ROOT / "data" / "alturas_ina.csv"
VALIDACION = ROOT / "data" / "validacion"

st.set_page_config(page_title="El Paraná desde el radar", page_icon=None, layout="wide")

# Órbitas disponibles: la 111 (descendente) siempre; la 89 (ascendente) si ya se procesó.
ORBITAS = {"Órbita 111 · descendente": ROOT / "data" / "processed"}
if (ROOT / "data" / "processed_o89" / "meta.json").exists():
    ORBITAS["Órbita 89 · ascendente"] = ROOT / "data" / "processed_o89"
if len(ORBITAS) > 1:
    PROC = ORBITAS[st.sidebar.radio("Órbita NISAR", list(ORBITAS))]
    st.sidebar.caption("Dos geometrías de observación del mismo valle: si un patrón aparece en "
                       "las dos, es del terreno y no de la órbita.")
else:
    PROC = ORBITAS["Órbita 111 · descendente"]
PNG = PROC / "png"


@st.cache_data
def cargar(proc: str):
    meta = json.loads((Path(proc) / "meta.json").read_text())
    stats = pd.read_csv(Path(proc) / "stats.csv", parse_dates=["fecha"])
    alt = pd.read_csv(ALTURAS, parse_dates=["fecha"]) if ALTURAS.exists() else None
    return meta, stats, alt


if not (PROC / "meta.json").exists():
    st.error("No hay datos procesados. Corré `python -m src.pipeline ...` primero.")
    st.stop()

meta, stats, alturas = cargar(str(PROC))
fechas = [str(f.date()) for f in stats["fecha"]]
lon0, lat0, lon1, lat1 = meta["bbox"]
BOUNDS = [[lat0, lon0], [lat1, lon1]]
CAPAS = {
    "Mapa de inundación": "clases",
    "Radar en falso color (HH / HV / HH÷HV)": "falsocolor",
    "Cambio vs. junio (log-ratio)": "logratio",
}

# ---------------------------------------------------------------- encabezado
st.title("El Paraná desde el radar")
st.markdown(
    f"**{meta['aoi']}** · NISAR banda L · órbita {meta['track']}"
    f"{' / frame ' + str(meta['frame']) if meta.get('frame') else ''} · "
    f"referencia seca: {meta['baseline']}"
)
st.caption(
    "El radar ve de día, de noche y a través de las nubes. El agua abierta funciona como un "
    "espejo y se ve **oscura**; el agua debajo de los pajonales de las islas rebota dos veces "
    "(agua → tallo → satélite) y se ve **más brillante**. Con eso medimos cuánto se inunda."
)

ultima = stats.iloc[-1]
pico = stats.loc[stats["Total inundado (km²)"].idxmax()]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Área inundada (última pasada)", f"{ultima['Total inundado (km²)']:.0f} km²",
          f"{ultima['Total inundado (km²)'] - stats.iloc[-2]['Total inundado (km²)']:+.0f} km² vs. anterior")
c2.metric("Máximo registrado", f"{pico['Total inundado (km²)']:.0f} km²", str(pico["fecha"].date()))
c3.metric("Vegetación inundada", f"{ultima['Vegetación inundada']:.0f} km²",
          help="Agua debajo de la vegetación: el óptico no la ve, el radar banda L sí.")
c4.metric("Pasadas analizadas", len(fechas), f"cada ~12 días desde {fechas[0]}")

# Secciones: solo se dibuja la activa (los mapas folium dentro de st.tabs
# se renderizan colapsados cuando la pestaña no es la primera).
SECCIONES = ["Mapa en el tiempo", "Antes / después", "Evolución", "Por qué crece",
             "Validación óptica", "Cómo funciona"]
seccion = st.radio("Sección", SECCIONES, horizontal=True, label_visibility="collapsed")
st.divider()


@st.cache_data(show_spinner=False)
def _jpg_b64(png: str, ancho: int = 900) -> tuple:
    """PNG sobre fondo gris claro, reducido, en JPEG base64. Devuelve (b64, ancho, alto)."""
    import base64
    import io

    from PIL import Image
    im = Image.open(png).convert("RGBA")
    fondo = Image.new("RGBA", im.size, (235, 235, 235, 255))
    fondo.alpha_composite(im)
    rgb = fondo.convert("RGB")
    alto = round(rgb.height * ancho / rgb.width)
    rgb = rgb.resize((ancho, alto), Image.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode(), ancho, alto


def comparador(png_izq: str, png_der: str, rot_izq: str, rot_der: str):
    import streamlit.components.v1 as components
    bi, w, h = _jpg_b64(png_izq)
    bd, _, _ = _jpg_b64(png_der)
    html = f"""
<div style="font-family:sans-serif;display:flex;justify-content:center">
<div id="w" style="position:relative;width:min(100%,{round(620*w/h)}px);aspect-ratio:{w}/{h};
     overflow:hidden;border-radius:6px;user-select:none">
  <img src="data:image/jpeg;base64,{bd}" style="position:absolute;inset:0;width:100%;height:100%">
  <div id="l" style="position:absolute;inset:0;clip-path:inset(0 50% 0 0)">
    <img src="data:image/jpeg;base64,{bi}" style="position:absolute;inset:0;width:100%;height:100%">
  </div>
  <div id="b" style="position:absolute;top:0;bottom:0;left:50%;width:3px;background:#fff;
       box-shadow:0 0 4px #000"></div>
  <span style="position:absolute;top:8px;left:8px;background:#000a;color:#fff;padding:2px 8px;
        border-radius:4px;font-size:13px">{rot_izq}</span>
  <span style="position:absolute;top:8px;right:8px;background:#000a;color:#fff;padding:2px 8px;
        border-radius:4px;font-size:13px">{rot_der}</span>
  <input id="r" type="range" min="0" max="100" value="50"
     style="position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:ew-resize;margin:0">
</div></div>
<script>
const r=document.getElementById('r'),l=document.getElementById('l'),b=document.getElementById('b');
function u(){{l.style.clipPath='inset(0 '+(100-r.value)+'% 0 0)';b.style.left=r.value+'%';}}
r.addEventListener('input',u);u();
</script>"""
    components.html(html, height=640 + 10)


def mapa_base():
    m = folium.Map(location=[(lat0 + lat1) / 2, (lon0 + lon1) / 2], zoom_start=11,
                   tiles=None, control_scale=True)
    folium.TileLayer("OpenStreetMap", name="Mapa").add_to(m)
    folium.TileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri", name="Satélite óptico").add_to(m)
    return m


def overlay(fecha, capa, opacidad, nombre=None):
    return folium.raster_layers.ImageOverlay(
        str(PNG / f"{fecha}_{capa}.png"), bounds=BOUNDS, opacity=opacidad,
        name=nombre or f"{fecha}", interactive=False)


def leyenda(capa):
    if capa == "clases":
        cols = st.columns(len(CLASES) - 1)
        for col, (k, (nombre, hexc)) in zip(cols, list(CLASES.items())[1:]):
            col.markdown(f"<span style='color:{hexc[:7]}'>■</span> {nombre}", unsafe_allow_html=True)
    elif capa == "logratio":
        st.markdown("<span style='color:#cc3333'>■</span> se oscureció (apareció agua) · "
                    "<span style='color:#3355cc'>■</span> se aclaró (vegetación inundada)",
                    unsafe_allow_html=True)
    else:
        st.caption("Rojo/rosa: HH fuerte (doble rebote, urbano) · Verde: HV (volumen de "
                   "vegetación) · Azul oscuro/negro: agua abierta.")


# ---------------------------------------------------------------- tab mapa
if seccion == SECCIONES[0]:
    a, b = st.columns([3, 1])
    with b:
        capa_nom = st.radio("Capa", list(CAPAS), index=0)
        opac = st.slider("Opacidad", 0.2, 1.0, 0.8, 0.05)
    with a:
        fecha = st.select_slider("Fecha de la pasada", options=fechas, value=fechas[-1])
    capa = CAPAS[capa_nom]
    m = mapa_base()
    overlay(fecha, capa, opac, capa_nom).add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    st_folium(m, height=560, use_container_width=True, returned_objects=[], key=f"m_{fecha}_{capa}")
    leyenda(capa)
    fila = stats[stats["fecha"].dt.strftime("%Y-%m-%d") == fecha].iloc[0]
    st.markdown(f"**{fecha}** — inundado: **{fila['Total inundado (km²)']:.0f} km²** "
                f"(agua nueva {fila['Agua nueva (inundado)']:.0f} · veg. inundada "
                f"{fila['Vegetación inundada']:.0f}) · umbral de agua Otsu: {fila['umbral_hh_db']} dB")
    if isinstance(fila.get("nota"), str) and fila["nota"]:
        st.warning(f"Fecha dudosa: {fila['nota']}")

# ---------------------------------------------------------------- antes / después
if seccion == SECCIONES[1]:
    a, b, c = st.columns(3)
    antes = a.selectbox("Antes", fechas, index=0)
    despues = b.selectbox("Después", fechas, index=len(fechas) - 1)
    capa_ab = CAPAS[c.selectbox("Capa ", list(CAPAS), index=1)]
    pi, pd_ = PNG / f"{antes}_{capa_ab}.png", PNG / f"{despues}_{capa_ab}.png"
    if pi.exists() and pd_.exists():
        comparador(str(pi), str(pd_), f"Antes {antes}", f"Después {despues}")
    else:
        st.warning("Falta la imagen de alguna de las dos fechas.")
    st.caption("Arrastrá la barra del centro. Izquierda = antes, derecha = después.")
    leyenda(capa_ab)

# ---------------------------------------------------------------- serie
if seccion == SECCIONES[2]:
    fig = go.Figure()
    for k, (nombre, hexc) in CLASES.items():
        if k in (0, 1):
            continue
        fig.add_trace(go.Scatter(x=stats["fecha"], y=stats[nombre], name=nombre, stackgroup="a",
                                 mode="lines+markers", line=dict(color=hexc[:7])))
    if alturas is not None:
        for est, df in alturas.groupby("estacion"):
            fig.add_trace(go.Scatter(x=df["fecha"], y=df["altura_m"], name=f"Altura {est} (m)",
                                     yaxis="y2", line=dict(dash="dot", width=2)))
        fig.update_layout(yaxis2=dict(title="Altura del río (m)", overlaying="y", side="right"))
    fig.update_layout(height=450, yaxis_title="Área inundada (km²)", hovermode="x unified",
                      legend=dict(orientation="h", y=-0.2), margin=dict(t=20))
    st.plotly_chart(fig, width="stretch")
    if alturas is None:
        st.info("Agregá `data/alturas_ina.csv` (fecha, estacion, altura_m) con datos del INA / "
                "Prefectura para comparar el área inundada con la altura del río.")
    else:
        st.subheader("¿Cuánto se inunda por cada metro que sube el río?")
        sc = go.Figure()
        corr = []
        for est in alturas["estacion"].unique():
            h = alturas[alturas["estacion"] == est].set_index("fecha")["altura_m"].sort_index()
            j = stats.set_index("fecha")[["Total inundado (km²)"]].join(
                h.reindex(stats["fecha"], method="nearest", tolerance=pd.Timedelta("2D")))
            j = j.dropna()
            if len(j) < 3:
                continue
            sc.add_trace(go.Scatter(x=j["altura_m"], y=j["Total inundado (km²)"], name=est,
                                    mode="markers+text", text=j.index.strftime("%d/%m"),
                                    textposition="top center"))
            corr.append(f"**{est}**: {j['altura_m'].corr(j['Total inundado (km²)'], method='spearman'):.2f}"
                        f" (n={len(j)})")
        if corr:
            sc.update_layout(height=380, xaxis_title="Altura del río (m)",
                             yaxis_title="Área inundada (km²)", margin=dict(t=20),
                             legend=dict(orientation="h", y=-0.25))
            st.plotly_chart(sc, width="stretch")
            st.caption("Correlación de orden (Spearman) entre altura y área inundada — "
                       + " · ".join(corr)
                       + ". Cada punto asocia la pasada NISAR con la altura del INA más cercana "
                         "(hasta 2 días de diferencia).")
    with st.expander("Tabla"):
        st.dataframe(stats, width="stretch", hide_index=True)
        st.caption("Desde el 31/10 los productos son NISAR V1 (CRID P05036); antes, PROVISIONAL "
                   "(P05023). Pequeños saltos de calibración son posibles.")

# ---------------------------------------------------------------- causas
if seccion == SECCIONES[3]:
    st.subheader("¿Por qué crece tanto el agua en las islas?")
    st.markdown(
        """
**1. Un Súper Niño sobre la cuenca.** 2026 viene con un episodio de El Niño de intensidad
excepcional. En los eventos intensos llueve bastante más de lo normal sobre el sur de Brasil,
Paraguay y el noreste argentino: justo la cuenca que alimenta al Paraná. Las grandes crecidas de
1982/83 y 1997/98 coincidieron con El Niño fuertes. Aun así, El Niño cambia probabilidades y no
decide por sí solo: importan cómo se reparten las lluvias, los afluentes y el manejo de las
represas de Itaipú y Yacyretá. En octubre, la afluencia media a Yacyretá fue la más alta para ese
mes desde que existe la serie (1971).

**2. Una crecida que viene del norte.** El agua que llega a Rosario cayó días antes, muy
aguas arriba (Iguazú, Alto Paraná, Paraguay). Una estimación técnica calcula unos **18 días**
de viaje de la onda de crecida entre Puerto Iguazú y San Fernando, así que el nivel sube de a
poco y sostenido. Eso es lo que muestran las alturas del INA: Victoria pasó de 2,92 m (19/06)
a 4,25 m (12/11) y Rosario de 1,81 m a 4,47 m, un nivel que la prensa describió como el más alto
desde 1997.

**3. Islas bajas y planas.** El valle de inundación es un terreno muy llano, con lagunas y
brazos secundarios. Con poco desnivel, una subida chica del río cubre mucha superficie. En
nuestras 11 pasadas, entre el 15/07 y el 12/11 Victoria subió unos **0,97 m** y el área
inundada pasó de **101 a 838 km²**. Es una relación entre dos puntos, no una ley lineal.
"""
    )
    st.info(
        "**El pico de agosto (247 km²) es real.** Con Rosario no se explicaba: ese día marcaba "
        "2,97 m, menos que el 07/10 (3,10 m), cuando el área fue menor. Con **Victoria**, que "
        "está al lado del valle de islas, sí: el 20/08 marcó 3,64 m, el máximo de junio a octubre "
        "hasta el 19/10. La correlación de orden (Spearman) entre área y altura es 0,99 con "
        "Victoria y 0,91 con Rosario (11 pasadas).")
    st.markdown(
        """
**4. Lo que no mide el radar.** El radar muestra *dónde hay agua*, no *por qué*. Las causas de
arriba salen de las alturas oficiales y de informes del INA y de la Entidad Binacional
Yacyretá, y son una lectura del equipo, no el resultado de un modelo hidrológico.
"""
    )

    st.subheader("NISAR hacia adelante")
    st.markdown(
        """
NISAR (NASA-ISRO) se lanzó el 30 de julio de 2025 con dos radares: banda **L** (24 cm) y banda
**S** (10 cm). Según la NASA, la banda L atraviesa la copa de los árboles y sirve para mirar
bosques, humedales y cultivos; cubre casi toda la tierra emergida dos veces cada 12 días y,
combinando órbitas ascendentes y descendentes, da una cobertura media de unos **6 días**. Los
datos son libres. Lo que esto abre para el Paraná:

- **Alerta rápida de inundación bajo vegetación.** La NASA incluye el agua bajo la vegetación
  entre las aplicaciones de respuesta a desastres. Con una pasada cada ~6 días (dos órbitas) se
  puede seguir una crecida casi en tiempo real. Por eso este proyecto suma la **órbita 89**.
- **Curva altura–área.** Con más pasadas y las alturas del INA se puede ajustar cuántos km²
  se inundan por cada metro de río, y estimar el área anegada a partir del pronóstico de nivel
  *(idea del equipo; hoy tenemos 11 puntos)*.
- **Humedad del suelo.** El producto de humedad de suelo de NISAR (nivel 3, global) permitiría
  saber cuán saturadas están las islas *antes* de una crecida *(idea del equipo)*.
- **Humedales y vegetación.** Seguir cómo cambian pajonales y humedales año a año.
- **Mejor calibración.** Desde el 31/10 los productos son V1 y no provisionales: con series más
  largas se reducen los saltos entre fechas.
"""
    )
    with st.expander("Fuentes"):
        st.markdown(
            """
- Alturas: [Reportes diarios del INA](https://alerta.ina.gob.ar) (Rosario y Victoria).
- El Niño y la cuenca: [Canal 26](https://www.canal26.com/planeta/2026/09/23/advierten-que-las-lluvias-del-super-nino-podrian-duplicar-el-caudal-del-rio-parana-yacyreta-esta-en-alerta/),
  [Tiempo Argentino](https://www.tiempoar.com.ar/ta_article/super-nino-2026-alertan-por-crecidas-historicas-del-rio-parana/),
  [iProfesional](https://www.iprofesional.com/actualidad/468196-super-nino-cuando-llegara-el-pico-maximo-en-2027).
- Tiempo de viaje de la onda de crecida: [Diario Jornada](https://diariojornada.com.ar/423579/sapiens/super_nino_2026_alertan_por_crecidas_historicas_del_rio_parana).
- Afluencia a Yacyretá en octubre: [Elonce](https://www.elonce.com/uid-892855).
- Rosario 4,47 m: [Perfil](https://perfil.com/clima/supernino-el-rio-parana-supero-los-4-metros-de-altura-en-rosario-y-alcanzo-su-nivel-mas-alto-en-30-anos-a50-jsm-ao6q87b3Z1mA).
- NISAR: [NASA Earthdata](https://www.earthdata.nasa.gov/news/now-nisar-launched-heres-what-you-can-expect-from-data),
  [NASA](https://www.nasa.gov/missions/nisar/5-things-to-know-about-powerful-new-u-s-india-satellite-nisar/),
  [NASA WWAO 2025](https://wwao.jpl.nasa.gov/documents/169/NASA_WWAO_2025_KA.pdf).
"""
        )

# ---------------------------------------------------------------- validación óptica
if seccion == SECCIONES[4]:
    st.subheader("Validación con Sentinel-2 (óptico)")
    st.markdown(
        "Dos imágenes de color verdadero con pocas nubes, junto al radar de la pasada NISAR "
        "más cercana. Es una **comparación visual**, no una medición de coincidencia."
    )
    PARES = {
        "Junio": dict(s2="s2_2026-06-19.jpg", s2_txt="Sentinel-2C · 19/06/2026 · nubes 0,01 %",
                      nisar="2026-06-21"),
        "Noviembre": dict(s2="s2_2026-11-08.jpg", s2_txt="Sentinel-2A · 08/11/2026 · nubes 0,7–7,8 %",
                          nisar="2026-11-12"),
    }
    capa_val = st.radio("Capa de radar", ["Mapa de inundación", "Radar en falso color"],
                        horizontal=True, key="capa_val")
    sufijo_val = "clases" if capa_val == "Mapa de inundación" else "falsocolor"
    png_111 = ROOT / "data" / "processed" / "png"
    stats_111 = pd.read_csv(ROOT / "data" / "processed" / "stats.csv", parse_dates=["fecha"])
    for col, (nombre, d) in zip(st.columns(2), PARES.items()):
        with col:
            st.markdown(f"**{nombre}**")
            if (VALIDACION / d["s2"]).exists():
                st.image(str(VALIDACION / d["s2"]), caption=d["s2_txt"], width="stretch")
            f = stats_111[stats_111["fecha"].dt.strftime("%Y-%m-%d") == d["nisar"]]
            png = png_111 / f"{d['nisar']}_{sufijo_val}.png"
            if png.exists():
                from PIL import Image
                im = Image.open(png).convert("RGBA")
                fondo = Image.new("RGBA", im.size, (235, 235, 235, 255))
                fondo.alpha_composite(im)
                tx = f" · inundado {f.iloc[0]['Total inundado (km²)']:.0f} km²" if len(f) else ""
                st.image(fondo.convert("RGB"), caption=f"NISAR (órbita 111) · {d['nisar']}{tx}",
                         width="stretch")
    st.markdown(
        """
**Qué se ve**
- **Cauce:** marrón por los sedimentos en las dos fechas. En junio, con el río bajo, se ven bancos
  de arena a lo largo de la costa; en noviembre el agua los cubre.
- **Islas:** en junio, pardas y secas, con una laguna grande de agua barrosa arriba a la derecha.
  En noviembre, mucho más verdes y con manchas oscuras, compatibles con agua entre la vegetación.
- **Campos** (izquierda, lado de Rosario): se ven como parcelas rectangulares y el mapa de radar
  no los marca como inundados.

**Límites de esta comparación**
- El óptico **no ve el agua bajo la vegetación densa**; justo eso es lo que detecta el radar
  banda L, así que acá no se puede confirmar con el óptico.
- Las imágenes ópticas son de **2 y 4 días antes** de la pasada de radar. Entre el 08/11 y el
  12/11 el río siguió subiendo, así que el mapa de radar tiene algo más de agua.
- El 08/11 hay cúmulos y sombras sueltos en el sector sureste y sobre el puente: esa zona no
  sirve para validar.
- El cauce "permanente" del mapa viene de JRC y es fijo. En las imágenes el río cambia de ancho
  con el nivel, así que parte del "agua nueva" de noviembre puede ser el propio cauce ensanchándose.
"""
    )
    st.caption("Contiene datos de Copernicus Sentinel modificados (catálogo público Earth Search, "
               "AWS). Nubosidad: porcentaje por tile completo, no del recorte.")

# ---------------------------------------------------------------- cómo funciona
if seccion == SECCIONES[5]:
    st.markdown(
        """
**1. Qué mide NISAR.** Es un radar de apertura sintética (SAR) de NASA e ISRO. Emite pulsos de
microondas en **banda L (≈24 cm)** y mide cuánta energía vuelve (*retrodispersión*). Depende de la
**rugosidad** de la superficie y de su **constante dieléctrica**: el agua tiene una muy alta.

**2. Las dos polarizaciones.**
- **HH** (emite y recibe horizontal): muy sensible al agua. El agua abierta se ve casi negra y el
  agua bajo la vegetación se ve brillante por **doble rebote**.
- **HV** (emite horizontal, recibe vertical): responde al **volumen** de la vegetación. Ayuda a
  distinguir monte o pajonal seco del inundado.

**3. Detección de agua.**
- *Umbral de agua*: el método de **Otsu** busca automáticamente el corte en dB que separa agua y
  tierra en el histograma de HH.
- *Log-ratio*: **10·log10(HH ahora / HH junio)**. Si baja 3 dB o más, apareció agua. Si sube
  3 dB o más (y HH supera a HV por más de 6 dB), hay vegetación inundada.
- Antes se aplica un filtro de **Lee** para reducir el *speckle* (el "granulado" del radar).

**4. Por qué el radar y no una foto satelital.** En plena crecida casi siempre está nublado, y
el óptico no ve el agua debajo del pajonal de las islas. El radar ve las dos cosas.

**5. Limitaciones.** El viento puede hacer rugosa la superficie del agua y aclararla. Las
ciudades tienen doble rebote propio (edificios) y no las clasificamos. Los productos NISAR son
recientes y su calibración todavía se está ajustando. El cauce permanente se toma de JRC
(agua ≥ 75 % del tiempo, 1984-2021) y es el mismo en todas las fechas, aunque el río real ensancha
y angosta con el nivel. La pasada del **07/10** es dudosa (campo +3-4 dB y cauce que "desaparece":
probable lluvia o viento) y su vegetación inundada (45 km²) conviene leerla con cautela.

**6. Dos órbitas, un mismo resultado.** Procesamos también la órbita **89 (ascendente)**, que
mira el valle desde otro ángulo (selector en la barra lateral). En las 9 fechas en que las dos
pasan con un día de diferencia, las áreas inundadas casi coinciden: correlación 0,995 y
diferencia mediana de 8,5 %. El pico de agosto aparece en ambas (247 y 245 km²) y el 12/11
también (838 y 846 km²). Dos diferencias importantes: (a) el halo brillante y la franja "seca"
pegada al cauce que se ven en la órbita 111 **no aparecen en la 89**, así que son un efecto de
la geometría de esa órbita y no del terreno; (b) el 06/10 la 89 da 283 km² contra 207 km² del
07/10 en la 111, lo que apoya que esa pasada tuvo viento o lluvia. La órbita 89 suma además
pasadas que la 111 no tiene: la última (23/11) llega a **1.120 km²**.
"""
    )

st.divider()
st.caption("Datos: NASA-ISRO NISAR L2 GCOV vía ASF DAAC · Alturas: INA / Prefectura Naval Argentina · "
           "NASA Space Apps Challenge 2026 — Dancing with the SARs")
