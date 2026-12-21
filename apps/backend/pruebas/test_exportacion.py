"""Descargas en .xlsx."""

import re
from collections import Counter
from io import BytesIO

from openpyxl import load_workbook

from .base import Prueba, persona


class Exportacion(Prueba):
    @classmethod
    def preparar(cls):
        cls.duenio, cls.ajeno = persona("duenio"), persona("ajeno")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.duenio, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.ajeno)
        datos = {"precioVenta": 1210, "costoReposicion": 600, "stockInicial": 10}
        filtro = cls.producto(cls.duenio, "FA-220", nombre="Filtro Aire", **datos)
        cls.producto(cls.duenio, "AM-1L", nombre="=1+1", **datos)
        cls.producto(cls.ajeno, "AJENO", nombre="Producto ajeno", **datos)
        venta = {"tipo": "VENTA", "productoId": filtro}
        cls.post("/movements", cls.duenio, {**venta, "cantidad": 2}, espera=201)
        anulada = cls.post("/movements", cls.duenio, {**venta, "cantidad": 3}, espera=201)
        cls.post(f"/movements/{anulada.json()['id']}/anular", cls.duenio, {}, espera=201)

    def pedir_excel(self, ruta, quien=None, espera=200):
        return self.get(f"/export/{ruta}", quien or self.duenio, espera=espera)

    def leer(self, respuesta):
        """Encabezados (fila 7) y filas como diccionarios, sin el pie."""
        hoja = load_workbook(BytesIO(respuesta.content)).worksheets[0]
        titulos = [c.value for c in hoja[7] if c.value is not None]
        filas = []
        for fila in range(8, hoja.max_row + 1):
            celdas = [hoja.cell(fila, i + 1).value for i in range(len(titulos))]
            if celdas[0] == "Total":
                break
            filas.append(dict(zip(titulos, celdas, strict=True)))
        return hoja, titulos, filas

    def test_01_cp_ex_1_inventario_con_numeros_reales_totales_y_solo_el_comercio_propio(self):
        r = self.pedir_excel("products")
        self.assertIn("spreadsheetml", r["Content-Type"])
        hoja, _, filas = self.leer(r)
        self.assertEqual(sorted(f["Código"] for f in filas), ["AM-1L", "FA-220"])
        filtro = next(f for f in filas if f["Código"] == "FA-220")
        self.assertIncluye(filtro, {"Stock": 8, "Precio (con IVA)": 1210, "Stock a costo": 4800})
        # Un nombre que parece fórmula viaja como texto.
        self.assertEqual(next(f for f in filas if f["Código"] == "AM-1L")["Producto"], "=1+1")
        self.assertEqual(hoja.cell(10, 7).value, "=SUBTOTAL(109,G8:G9)")

    def test_02_cp_ex_1b_respeta_los_filtros_y_avisa_si_no_hay_datos(self):
        self.assertEqual(len(self.leer(self.pedir_excel("products?q=FA"))[2]), 1)
        hoja = self.leer(self.pedir_excel("products?estado=SIN_STOCK"))[0]
        self.assertRegex(hoja.cell(8, 1).value, "No hay datos")

    def test_03_cp_ex_2_en_movimientos_la_venta_anulada_figura_pero_no_suma(self):
        hoja, _, filas = self.leer(self.pedir_excel("movements?tipo=VENTA"))
        self.assertEqual(len(filas), 2)
        self.assertEqual(Counter(f["Total vendido"] for f in filas), Counter([2420, None]))
        self.assertEqual(sum(f["Situación"] == "Anulado" for f in filas), 1)
        self.assertEqual(hoja.cell(5, 7).value, 2420)

    def test_04_cp_ex_3_rentabilidad_del_mes(self):
        filas = self.leer(self.pedir_excel("profitability"))[2]
        self.assertIncluye(
            next(f for f in filas if f["Código"] == "FA-220"),
            {
                "Precio neto": 1000,
                "Margen bruto": 400,
                "% bruto": 0.4,
                "Unidades vendidas": 2,
                "Bruto del mes": 800,
            },
        )

    def test_05_cp_ex_4_empleado_sin_costos_ni_rentabilidad_contador_sin_inventario(self):
        titulos = self.leer(self.pedir_excel("products", self.empleada))[1]
        self.assertFalse(any(re.search("costo|margen", x, re.I) for x in titulos))
        self.pedir_excel("profitability", self.empleada, espera=403)
        self.pedir_excel("products", self.contador, espera=403)
        self.pedir_excel("movements", self.contador)
        self.pedir_excel("profitability", self.contador)
