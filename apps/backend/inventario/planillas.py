"""Lectura de planillas .xlsx y .csv: la usan la importación de productos y las listas de precios."""

import csv
import io
import re
import unicodedata
import zipfile
from datetime import datetime
from decimal import Decimal

from . import errores
from .api import iso

LIMITE_FILAS = 5000
LIMITE_BYTES = 2 * 1024 * 1024
# Un .xlsx es un zip: uno chico puede ocupar gigas al abrirlo.
LIMITE_DESCOMPRIMIDO = 100 * 1024 * 1024
# openpyxl completa las filas y columnas que faltan: una celda suelta en la última fila de Excel
# alcanza para que arme millones. Se leen de a una y se corta acá, contando las vacías.
LIMITE_FILAS_HOJA = 50_000
LIMITE_COLUMNAS = 100


def leer_archivo(request):
    archivo = request.FILES.get("archivo")
    if archivo is None:
        raise errores.validacion(
            'Adjuntá la planilla en el campo "archivo".', {"archivo": "Falta el archivo."}
        )
    if archivo.size > LIMITE_BYTES:
        raise errores.validacion("El archivo supera los 2 MB.", {"archivo": "Máximo 2 MB."})
    return leer_matriz(archivo.read(), archivo.name)


def leer_matriz(contenido, nombre):
    """La primera hoja como lista de filas de textos."""
    if nombre.lower().endswith(".xlsx") or contenido[:2] == b"PK":
        matriz = _leer_xlsx(contenido)
    elif nombre.lower().endswith((".csv", ".txt")):
        matriz = _leer_csv(contenido)
    else:
        raise errores.validacion(
            "El archivo debe ser .xlsx o .csv.",
            {"archivo": "Formato no admitido: usá .xlsx o .csv."},
        )
    if not matriz:
        raise errores.validacion(
            "La planilla está vacía.", {"archivo": "La planilla no tiene filas."}
        )
    return matriz


def _leer_xlsx(contenido):
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            if sum(f.file_size for f in z.infolist()) > LIMITE_DESCOMPRIMIDO:
                raise ValueError("demasiado grande")
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        hoja = libro.worksheets[0]
        columnas = min(hoja.max_column or LIMITE_COLUMNAS, LIMITE_COLUMNAS)
        filas = []
        for n, fila in enumerate(hoja.iter_rows(max_col=columnas, values_only=True), 1):
            if n > LIMITE_FILAS_HOJA:
                raise errores.validacion(
                    "La planilla tiene demasiadas filas vacías. Copiá los datos a una hoja nueva.",
                    {"archivo": "Demasiadas filas vacías."},
                )
            if any(v is not None for v in fila):
                textos = [_texto(v) for v in fila]
                if any(textos):
                    filas.append(textos)
            # Una más, por el encabezado.
            if len(filas) > LIMITE_FILAS + 1:
                raise errores.validacion(
                    f"La planilla tiene más de {LIMITE_FILAS} filas. Dividila en varias.",
                    {"archivo": f"Máximo {LIMITE_FILAS} filas."},
                )
        return filas
    except errores.ErrorApi:
        raise
    except Exception as exc:
        raise errores.validacion(
            "No pudimos leer el archivo. Verificá que sea un .xlsx válido."
        ) from exc


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, datetime):
        return iso(valor)
    return str(valor).strip()


def _leer_csv(contenido):
    texto = contenido.decode("utf-8-sig", errors="replace")
    primera = next((linea for linea in texto.splitlines() if linea.strip()), "")
    separador = max(";\t,", key=primera.count)
    try:
        filas = list(csv.reader(io.StringIO(texto, newline=""), delimiter=separador))
    except csv.Error as exc:
        raise errores.validacion("No pudimos leer el archivo. Verificá que sea un .csv.") from exc
    return [[c.strip() for c in fila] for fila in filas if len(fila) > 1 or "".join(fila).strip()]


def normalizar_encabezado(texto):
    """Sin tildes ni mayúsculas; sólo letras, números, guion bajo, % y espacios."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)
    )
    return " ".join(re.sub(r"[^a-z0-9_% ]", " ", sin_tildes.lower()).split())


def resolver_columnas(encabezado, definicion):
    """{ campo: posición o None }, según los alias de cada campo."""
    titulos = [normalizar_encabezado(t) for t in encabezado]
    salida = {}
    for campo, alias in definicion.items():
        buscados = {normalizar_encabezado(a) for a in alias}
        salida[campo] = next((i for i, t in enumerate(titulos) if t in buscados), None)
    return salida


def verificar_tope(cantidad):
    if cantidad > LIMITE_FILAS:
        raise errores.validacion(
            f"La planilla tiene {cantidad} filas y el máximo es {LIMITE_FILAS}. "
            "Dividila en varias.",
            {"archivo": f"Máximo {LIMITE_FILAS} filas."},
        )


def parsear_monto(texto):
    """ "$ 2.340,50" → 2340.50; "1.200" → 1200.00. None si no es un monto."""
    t = re.sub(r"^ARS", "", re.sub(r"[$\s]", "", texto), flags=re.IGNORECASE)
    if "," in t and "." in t:
        # El último separador es el decimal; el otro, de miles.
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".", 1)
        else:
            t = t.replace(",", "")
    elif t.count(",") > 1 and re.fullmatch(r"\d{1,3}(,\d{3})+", t):
        t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".", 1)
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    if not re.fullmatch(r"[0-9]{1,15}(\.[0-9]{1,15})?", t):
        return None
    return Decimal(t).quantize(Decimal("0.01"))


def parsear_entero(texto):
    """ "10", "10,0", "1.000". None si no es un entero."""
    monto = parsear_monto(texto)
    return int(monto) if monto is not None and monto == int(monto) else None
