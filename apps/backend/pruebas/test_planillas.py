"""Lectura de planillas y montos (unitario)."""

from io import BytesIO
from unittest import mock

from django.test import SimpleTestCase
from openpyxl import Workbook

from inventario import errores, planillas
from inventario.planillas import (
    leer_matriz,
    normalizar_encabezado,
    parsear_entero,
    resolver_columnas,
    verificar_tope,
)

BOM = chr(0xFEFF)


def xlsx(celdas):
    """Un .xlsx con { (fila, columna): valor }."""
    libro, salida = Workbook(), BytesIO()
    for (fila, columna), valor in celdas.items():
        libro.active.cell(fila, columna, valor)
    libro.save(salida)
    return salida.getvalue()


class Planillas(SimpleTestCase):
    def test_01_normalizar_encabezado_quita_tildes_mayusculas_y_simbolos(self):
        for texto, esperado in [
            ("  Código ", "codigo"),
            ("Precio de Venta ($)", "precio de venta"),
            ("IVA %", "iva %"),
            ("Stock_Mínimo", "stock_minimo"),
        ]:
            self.assertEqual(normalizar_encabezado(texto), esperado)

    def test_02_resolver_columnas_encuentra_alias_en_cualquier_orden_y_deja_none_las_ausentes(self):
        columnas = resolver_columnas(
            ["Rubro", "Descripción", "Código", "Precio de venta"],
            {
                "codigo": ["codigo", "sku"],
                "nombre": ["nombre", "descripcion"],
                "precioVenta": ["precio", "precio de venta"],
                "costoReposicion": ["costo"],
                "categoria": ["categoria", "rubro"],
            },
        )
        self.assertEqual(
            columnas,
            {"codigo": 2, "nombre": 1, "precioVenta": 3, "costoReposicion": None, "categoria": 0},
        )

    def test_03_parsear_entero_acepta_enteros_con_formato_y_rechaza_decimales_o_texto(self):
        for texto, esperado in [
            ("10", 10),
            ("1.000", 1000),
            ("10,0", 10),
            ("10,5", None),
            ("diez", None),
            ("", None),
        ]:
            self.assertEqual(parsear_entero(texto), esperado, texto)

    def test_04_leer_matriz_lee_csv_con_bom_y_comillas_y_rechaza_formatos_y_planillas_vacias(self):
        matriz = leer_matriz((BOM + 'a;b\n"x;y";2\n').encode(), "p.csv")
        self.assertEqual(matriz, [["a", "b"], ["x;y", "2"]])
        with self.assertRaisesRegex(errores.ErrorApi, r"xlsx o \.csv"):
            leer_matriz(b"x", "p.pdf")
        with self.assertRaisesRegex(errores.ErrorApi, "vacía"):
            leer_matriz(b"\n", "p.csv")

    def test_05_verificar_tope_rechaza_mas_de_5000_filas(self):
        verificar_tope(5000)
        with self.assertRaisesRegex(errores.ErrorApi, "5000"):
            verificar_tope(5001)

    def test_06_una_celda_en_la_ultima_fila_o_columna_no_arma_la_hoja_entera(self):
        leidas = []
        original = planillas._texto
        with mock.patch.object(planillas, "_texto", lambda v: leidas.append(v) or original(v)):
            with self.assertRaisesRegex(errores.ErrorApi, "filas vacías"):
                leer_matriz(xlsx({(1, 1): "codigo", (1_048_576, 50): "x"}), "p.xlsx")
            ancha = leer_matriz(xlsx({(1, 1): "codigo", (2, 16_384): "x"}), "p.xlsx")
        self.assertEqual(len(ancha[0]), planillas.LIMITE_COLUMNAS)
        self.assertLess(len(leidas), 1000)

    def test_07_las_filas_vacias_se_saltean_y_mas_de_5000_se_rechazan(self):
        matriz = leer_matriz(xlsx({(1, 1): "codigo", (1, 2): "costo", (900, 1): "A"}), "p.xlsx")
        self.assertEqual(matriz, [["codigo", "costo"], ["A", ""]])
        justas = xlsx({(n, 1): n for n in range(1, 5002)})
        self.assertEqual(len(leer_matriz(justas, "p.xlsx")), 5001)
        with self.assertRaisesRegex(errores.ErrorApi, "5000"):
            leer_matriz(xlsx({(n, 1): n for n in range(1, 5003)}), "p.xlsx")
