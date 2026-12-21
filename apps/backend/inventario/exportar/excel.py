"""Arma los .xlsx: portada, indicadores, tabla con filtros y totales, lista para imprimir."""

import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..campos import ahora
from ..tiempo import BUENOS_AIRES

# Paleta clara de la web (ADR 0022).
TINTA, AMBAR, CREMA, PAPEL, LINEA, GRIS = "1F1A14", "E0A54A", "F4EFE6", "FBF8F2", "E3DACB", "5C5244"
COLOR = {"ok": "2F7D55", "warn": "B4561F", "crit": "BF3A30"}
FORMATO = {
    "monto": '"$" #,##0.00;[Red]-"$" #,##0.00',
    "entero": "#,##0;[Red]-#,##0",
    "pct": "0.0%;[Red]-0.0%",
    "fecha": "dd/mm/yyyy hh:mm",
}
ENCABEZADO = 7


@dataclass(frozen=True)
class Columna:
    titulo: str
    ancho: int
    valor: Callable
    formato: str | None = None
    # Suma al pie; respeta los filtros que se apliquen en Excel.
    total: bool = False
    color: Callable = lambda fila: None


def _relleno(color):
    return PatternFill("solid", fgColor=color)


def _fuente(size=11, bold=False, color=TINTA):
    return Font(name="Calibri", size=size, bold=bold, color=color)


def _escribir(celda, valor):
    if isinstance(valor, datetime):
        valor = valor.astimezone(BUENOS_AIRES).replace(tzinfo=None)
    if isinstance(valor, str):
        celda.value = ILLEGAL_CHARACTERS_RE.sub("", valor)
        # Un nombre que empieza con "=" es texto: nunca se ejecuta como fórmula.
        celda.data_type = "s"
    else:
        celda.value = valor


def armar(titulo, comercio, detalle, indicadores, columnas, filas):
    """`indicadores` son hasta 4 (etiqueta, valor, formato). Devuelve los bytes del archivo."""
    # ponytail: el libro se arma entero en memoria (10.000 filas); para más, write_only.
    libro = Workbook()
    libro.properties.creator = "InventarioSmart"
    hoja = libro.active
    hoja.title = titulo
    hoja.sheet_view.showGridLines = False
    hoja.freeze_panes = f"A{ENCABEZADO + 1}"
    hoja.page_setup.paperSize = hoja.PAPERSIZE_A4
    hoja.page_setup.orientation = "landscape"
    hoja.page_setup.fitToHeight = 0
    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.print_title_rows = f"{ENCABEZADO}:{ENCABEZADO}"
    hoja.oddFooter.left.text = "InventarioSmart"
    hoja.oddFooter.right.text = "Página &P de &N"
    n = len(columnas)
    for i, c in enumerate(columnas, 1):
        hoja.column_dimensions[get_column_letter(i)].width = c.ancho

    generado = f"{ahora().astimezone(BUENOS_AIRES):%d/%m/%Y %H:%M}"
    portada = (
        (1, 34, f"{titulo} · {comercio}", _fuente(18, True, PAPEL)),
        (2, 20, f"{detalle} · Generado el {generado}", _fuente(10, color=AMBAR)),
    )
    for fila, alto, texto, fuente in portada:
        hoja.row_dimensions[fila].height = alto
        celda = hoja.cell(fila, 1)
        _escribir(celda, texto)
        celda.font, celda.fill = fuente, _relleno(TINTA)
        celda.alignment = Alignment(vertical="center", indent=1)
        hoja.merge_cells(start_row=fila, end_row=fila, start_column=1, end_column=n)

    hoja.row_dimensions[5].height = 26
    for i, (etiqueta, valor, formato) in enumerate(indicadores):
        columna = i * 2 + 1
        for fila, contenido, fuente in (
            (4, etiqueta, _fuente(9, color=GRIS)),
            (5, valor, _fuente(15, True)),
        ):
            celda = hoja.cell(fila, columna)
            _escribir(celda, contenido)
            celda.font, celda.fill = fuente, _relleno(CREMA)
            # shrink_to_fit: un monto que no entra se achica en vez de verse como ####.
            celda.alignment = Alignment("left", "center", indent=1, shrink_to_fit=True)
            celda.border = Border(left=Side("thick", AMBAR))
            hoja.merge_cells(
                start_row=fila, end_row=fila, start_column=columna, end_column=columna + 1
            )
        hoja.cell(5, columna).number_format = FORMATO[formato]

    def lado(c):
        return "right" if c.formato and c.formato != "fecha" else "left"

    hoja.row_dimensions[ENCABEZADO].height = 30
    for i, c in enumerate(columnas, 1):
        celda = hoja.cell(ENCABEZADO, i, c.titulo)
        celda.font, celda.fill = _fuente(bold=True), _relleno(AMBAR)
        celda.alignment = Alignment(lado(c), "center", indent=1, wrap_text=True)

    normal = _fuente()
    colores = {None: normal} | {k: _fuente(bold=True, color=v) for k, v in COLOR.items()}
    alineacion = [
        Alignment(lado(c), "center", indent=1, shrink_to_fit=bool(c.formato)) for c in columnas
    ]
    borde, papel = Border(bottom=Side("thin", LINEA)), _relleno(PAPEL)
    primera = ENCABEZADO + 1
    for r, fila in enumerate(filas):
        for i, c in enumerate(columnas):
            celda = hoja.cell(primera + r, i + 1)
            _escribir(celda, c.valor(fila))
            if c.formato:
                celda.number_format = FORMATO[c.formato]
            celda.font, celda.alignment, celda.border = colores[c.color(fila)], alineacion[i], borde
            if r % 2:
                celda.fill = papel

    if not filas:
        hoja.cell(primera, 1, "No hay datos con estos filtros.")
        return _bytes(libro)
    ultima = ENCABEZADO + len(filas)
    hoja.auto_filter.ref = f"A{ENCABEZADO}:{get_column_letter(n)}{ultima}"
    if any(c.total for c in columnas):
        hoja.row_dimensions[ultima + 1].height = 22
        for i, c in enumerate(columnas, 1):
            celda = hoja.cell(ultima + 1, i, "Total" if i == 1 else None)
            if c.total:
                letra = get_column_letter(i)
                # 109 = SUMA sin contar las filas que oculte un filtro.
                celda.value = f"=SUBTOTAL(109,{letra}{primera}:{letra}{ultima})"
            if c.formato:
                celda.number_format = FORMATO[c.formato]
            celda.font, celda.fill = _fuente(bold=True), _relleno(CREMA)
            celda.alignment = alineacion[i - 1]
            celda.border = Border(top=Side("medium", AMBAR))
    return _bytes(libro)


def _bytes(libro):
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def suma(valores):
    return sum((v for v in valores if v is not None), Decimal(0))
