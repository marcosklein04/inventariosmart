"""Lectura de listas de precios y de montos (unitario)."""

import re
import zipfile
from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import Workbook

from inventario import errores
from inventario.planillas import leer_matriz, parsear_monto
from inventario.proveedores import listas

BOM = chr(0xFEFF)


def leer(texto, nombre="lista.csv"):
    return listas.leer(leer_matriz(texto.encode(), nombre))


def xlsx_con_formula():
    """Un .xlsx con la fórmula 800+80 y su resultado guardado, como lo deja Excel."""
    libro = Workbook()
    hoja = libro.active
    hoja.append(["Código", "Costo neto"])
    hoja.append(["FA-220", 2340.5])
    hoja.append(["AM-1L", "=800+80"])
    hoja.append(["BI-09", "1.200"])
    original = BytesIO()
    libro.save(original)
    salida = BytesIO()
    with zipfile.ZipFile(original) as e, zipfile.ZipFile(salida, "w") as s:
        for nombre in e.namelist():
            contenido = e.read(nombre)
            if nombre == "xl/worksheets/sheet1.xml":
                xml, n = re.subn(
                    r"(<f>800\+80</f>)(<v\s*/>|<v></v>)", r"\1<v>880</v>", contenido.decode()
                )
                assert n == 1, "no se pudo guardar el resultado de la fórmula"
                contenido = xml.encode()
            s.writestr(nombre, contenido)
    return salida.getvalue()


class ListaDePrecios(SimpleTestCase):
    def test_01_parsear_monto_entiende_coma_decimal_punto_de_miles_y_simbolos_cp_02_4g(self):
        for texto, esperado in [
            ("2.340,50", "2340.50"),
            ("2340,5", "2340.50"),
            ("2,340.50", "2340.50"),
            ("2.340", "2340.00"),
            ("2.5", "2.50"),
            ("$ 1.200", "1200.00"),
            ("880", "880.00"),
            ("abc", None),
            ("-5", None),
            ("", None),
        ]:
            monto = parsear_monto(texto)
            self.assertEqual(None if monto is None else str(monto), esperado, texto)

    def test_02_csv_con_encabezados_reconocibles_y_separador_punto_y_coma(self):
        filas = leer("Código;Costo\nFA-220;2.340,50\nAM-1L;880\n")
        self.assertEqual(filas, [("FA-220", "2.340,50"), ("AM-1L", "880")])

    def test_03_csv_con_columnas_en_otro_orden_comas_y_comillas(self):
        filas = leer(BOM + '"precio neto","descripcion","sku"\n"1,50","Filtro, aire","FA-220"\n')
        self.assertEqual(filas, [("FA-220", "1,50")])

    def test_04_sin_encabezados_usa_las_dos_primeras_columnas_y_la_primera_fila_es_dato(self):
        con_datos = leer("FA-220;2100\nAM-1L;880\n")
        self.assertEqual([codigo for codigo, _ in con_datos], ["FA-220", "AM-1L"])
        self.assertEqual(leer("Producto;Valor\nFA-220;2100\n"), [("FA-220", "2100")])

    def test_05_rechaza_formatos_no_admitidos_planillas_vacias_y_de_una_sola_columna(self):
        with self.assertRaisesRegex(errores.ErrorApi, r"xlsx o \.csv"):
            leer("x", "lista.pdf")
        with self.assertRaisesRegex(errores.ErrorApi, "vacía"):
            leer("\n\n")
        with self.assertRaisesRegex(errores.ErrorApi, "columnas"):
            leer("FA-220\nAM-1L\n")

    def test_06_rechaza_mas_de_5000_filas_de_datos(self):
        lineas = ["codigo;costo", *(f"P-{i};10" for i in range(5001))]
        with self.assertRaisesRegex(errores.ErrorApi, "5000"):
            leer("\n".join(lineas))

    def test_07_lee_un_xlsx_incluidas_celdas_numericas_y_formulas(self):
        filas = listas.leer(leer_matriz(xlsx_con_formula(), "lista.xlsx"))
        self.assertEqual(filas, [("FA-220", "2340.5"), ("AM-1L", "880"), ("BI-09", "1.200")])
