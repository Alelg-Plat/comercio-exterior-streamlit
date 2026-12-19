import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from api_comercio import (
    buscar_dataset_csv,
    cargar_csv_desde_url,
    cargar_csv_local,
)

st.set_page_config(page_title="Comercio Exterior Chile", layout="wide")
st.title("Informe Mensual de Comercio Exterior — datos.gob.cl")
st.caption("Consulta REST GET (requests + json), análisis con pandas, gráficos con matplotlib y UI en Streamlit.")

with st.sidebar:
    st.header("Fuente de datos")
    termino = st.text_input("Búsqueda en API", value="Informe mensual de comercio exterior")
    url_manual = st.text_input("URL CSV manual (opcional)", value="")
    usar_respaldo = st.checkbox("Usar data/comercio_exterior.csv si falla la red", value=True)


@st.cache_data(ttl=3600)
def obtener_datos(query: str, url_forzada: str, permitir_local: bool):
    dataset, recurso = buscar_dataset_csv(query)
    url_objetivo = url_forzada.strip() or recurso.get("url", "")

    if url_objetivo:
        try:
            df_remoto = cargar_csv_desde_url(url_objetivo)
            return dataset, recurso, url_objetivo, df_remoto, "API / URL directa"
        except Exception as exc:
            if permitir_local:
                df_local = cargar_csv_local()
                if not df_local.empty:
                    return dataset, recurso, url_objetivo, df_local, f"Respaldo local ({exc})"
            raise

    if permitir_local:
        df_local = cargar_csv_local()
        if not df_local.empty:
            return dataset, recurso, "", df_local, "Respaldo local"

    return dataset, recurso, "", pd.DataFrame(), "Sin datos"


with st.spinner("Consultando API y cargando datos..."):
    try:
        dataset, recurso, url_usada, df, origen = obtener_datos(termino, url_manual, usar_respaldo)
    except Exception as e:
        st.error(f"No fue posible obtener los datos: {e}")
        st.stop()

if df.empty:
    st.warning("No se cargaron registros. Verifica la URL del CSV o guarda una copia en data/comercio_exterior.csv.")
    st.stop()

with st.expander("Trazabilidad de la API REST (JSON)"):
    st.write("**Origen efectivo:**", origen)
    st.write("**Dataset:**", dataset.get("title", "N/D"))
    st.write("**Recurso detectado:**", recurso.get("name", "N/D"))
    st.write("**URL utilizada:**", url_usada or "N/D")

# --- Filtros ---
df_filtrado = df.copy()
with st.sidebar:
    st.header("Filtros")
    col_filtro = st.selectbox("Columna", ["(Sin filtro)"] + list(df.columns))
    if col_filtro != "(Sin filtro)":
        valores = sorted(df[col_filtro].dropna().astype(str).unique().tolist())
        seleccion = st.multiselect("Valores", valores[:200])
        if seleccion:
            df_filtrado = df_filtrado[df_filtrado[col_filtro].astype(str).isin(seleccion)]

# --- KPIs y tabla ---
c1, c2, c3 = st.columns(3)
c1.metric("Filas totales", f"{len(df):,}")
c2.metric("Filas filtradas", f"{len(df_filtrado):,}")
c3.metric("Columnas", len(df_filtrado.columns))

st.subheader("Tabla de datos")
st.dataframe(df_filtrado, use_container_width=True)

# --- Gráfico Matplotlib ---
st.subheader("Gráfico con Matplotlib")
cols_num = []
for col in df_filtrado.columns:
    serie = pd.to_numeric(df_filtrado[col].astype(str).str.replace(",", "."), errors="coerce")
    if serie.notna().sum() > max(3, int(0.3 * len(df_filtrado))):
        df_filtrado[col] = serie
        cols_num.append(col)

if cols_num:
    col_x = st.selectbox("Eje X", list(df_filtrado.columns))
    col_y = st.selectbox("Eje Y", cols_num)
    tipo = st.radio("Tipo", ["Barras", "Línea"], horizontal=True)

    resumen = df_filtrado.groupby(col_x, dropna=True)[col_y].sum().head(20)
    fig, ax = plt.subplots(figsize=(10, 4))
    if tipo == "Barras":
        resumen.plot(kind="bar", ax=ax)
    else:
        resumen.plot(kind="line", marker="o", ax=ax)
    ax.set_title(f"{col_y} por {col_x}")
    ax.grid(True, linestyle="--", alpha=0.4)
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    st.pyplot(fig)
else:
    st.info("No se encontraron columnas numéricas suficientes para graficar.")

st.download_button(
    "Descargar CSV filtrado",
    data=df_filtrado.to_csv(index=False).encode("utf-8"),
    file_name="comercio_exterior_filtrado.csv",
    mime="text/csv",
)
