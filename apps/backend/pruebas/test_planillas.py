"""Lectura de planillas y montos (unitario)."""

from django.test import SimpleTestCase

from inventario import errores
from inventario.planillas import (
    leer_matriz,
    normalizar_encabezado,
    parsear_entero,
    resolver_columnas,
    verificar_tope,
)

BOM = chr(0xFEFF)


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
