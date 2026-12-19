from io import StringIO
import json
from pathlib import Path
import pandas as pd
import requests
import re

def _limpiar_texto_celda(val):
    if pd.isna(val):
        return pd.NA
    s = str(val).strip()
    if s == "" or s.lower() in {"none", "nan", "null"}:
        return pd.NA
    return re.sub(r"\s+", " ", s)

def _a_numero_cl(val):
    if pd.isna(val):
        return pd.NA
    s = str(val).strip().replace("%", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return pd.NA
    
def limpiar_dataframe_comercio(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()

    raw = df.copy()
    raw = raw.map(_limpiar_texto_celda)
    raw = raw.dropna(how="all").reset_index(drop=True)

    fila_encabezado = None
    for i in range(min(6, len(raw))):
        fila_txt = " ".join(raw.iloc[i].dropna().astype(str)).lower()
        if any(k in fila_txt for k in ("2011", "2012", "variación", "variacion", "enero")):
            fila_encabezado = i
            break

    fila_periodo = raw.iloc[0] if (fila_encabezado is not None and fila_encabezado >= 1) else None
    encabezados_fila = raw.iloc[fila_encabezado] if fila_encabezado is not None else None

    cols_originales = list(raw.columns)
    nuevos_nombres = []
    vistos = {}

    for idx, col in enumerate(cols_originales):
        base = _limpiar_texto_celda(col)
        es_unnamed = pd.isna(base) or str(base).startswith("Unnamed:")

        if idx == 0 and (es_unnamed or "comercio exterior" in str(base).lower()):
            nombre = "rubro_principal"
        else:
            partes = []
            if fila_periodo is not None and pd.notna(fila_periodo.iloc[idx]):
                p = str(fila_periodo.iloc[idx])
                if not p.lower().startswith("unnamed:"):
                    partes.append(p)
            if encabezados_fila is not None and pd.notna(encabezados_fila.iloc[idx]):
                e = str(encabezados_fila.iloc[idx])
                if not e.lower().startswith("unnamed:"):
                    partes.append(e)

            if partes:
                nombre = " - ".join(dict.fromkeys(partes))
            elif not es_unnamed:
                nombre = str(base)
            else:
                nombre = f"detalle_{idx}"

        nombre = re.sub(r"\s+", " ", nombre).strip()
        if nombre in vistos:
            vistos[nombre] += 1
            nombre = f"{nombre} ({vistos[nombre]})"
        else:
            vistos[nombre] = 1
        nuevos_nombres.append(nombre)

    inicio_datos = (fila_encabezado + 1) if fila_encabezado is not None else 0
    datos = raw.iloc[inicio_datos:].copy()
    datos.columns = nuevos_nombres
    datos = datos.dropna(how="all").reset_index(drop=True)

    col_rubro = datos.columns[0]
    if "detalle_1" in datos.columns:
        datos["concepto"] = datos[col_rubro].combine_first(datos["detalle_1"])
    else:
        datos["concepto"] = datos[col_rubro]

    patron_nota = re.compile(r"^\s*(\*|fuente\s*:|nota\s*:)", re.IGNORECASE)
    datos = datos[~datos["concepto"].fillna("").astype(str).str.match(patron_nota)].copy()
    datos = datos.dropna(axis=1, how="all")

    cols = ["concepto"] + [c for c in datos.columns if c != "concepto"]
    datos = datos[cols].reset_index(drop=True)

    for c in datos.columns:
        if c in {"concepto", "rubro_principal"}:
            continue
        convertida = datos[c].map(_a_numero_cl)
        no_nulos = datos[c].notna().sum()
        if no_nulos > 0 and (convertida.notna().sum() / no_nulos) >= 0.4:
            datos[c] = convertida

    return datos

API_URL = "https://datos.gob.cl/api/3/action/package_search"
HEADERS = {"User-Agent": "Streamlit-ComercioExterior/1.0"}


def buscar_dataset_csv(termino: str = "Informe mensual de comercio exterior") -> tuple[dict, dict]:
    """Consulta la API CKAN vía GET y devuelve (dataset, recurso_csv)."""
    resp = requests.get(API_URL, params={"q": termino, "rows": 5}, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    payload = json.loads(resp.text)

    if not payload.get("success"):
        return {}, {}

    datasets = payload.get("result", {}).get("results", [])
    for ds in datasets:
        for rec in ds.get("resources", []):
            if str(rec.get("format", "")).lower() == "csv" and rec.get("url"):
                return ds, rec

    return (datasets[0], {}) if datasets else ({}, {})


def cargar_csv_desde_url(url_csv: str) -> pd.DataFrame:
    """Descarga un CSV por URL directa y lo convierte en DataFrame."""
    resp = requests.get(url_csv, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    for enc in ("utf-8", "latin-1"):
        try:
            texto = resp.content.decode(enc)
            df = pd.read_csv(StringIO(texto), sep=None, engine="python")
            df.columns = [str(c).strip() for c in df.columns]
            return limpiar_dataframe_comercio(df)
        except UnicodeDecodeError:
            continue

    raise ValueError("No se pudo decodificar el archivo CSV.")


def cargar_csv_local(ruta: str = "data/comercio_exterior.csv") -> pd.DataFrame:
    """Respaldo local si el servidor externo rechaza la descarga automática."""
    archivo = Path(ruta)
    if not archivo.exists():
        return pd.DataFrame()

    for enc in ("utf-8", "latin-1"):
        try:
            df = pd.read_csv(archivo, sep=None, engine="python", encoding=enc)
            df.columns = [str(c).strip() for c in df.columns]
            return limpiar_dataframe_comercio(df)
        except UnicodeDecodeError:
            continue

    return pd.DataFrame()
