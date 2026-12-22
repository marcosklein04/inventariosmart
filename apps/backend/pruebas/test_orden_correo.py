"""El pedido por correo al proveedor (HU-07 criterio 2)."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from inventario import correo, errores
from inventario.calculo import en_pesos
from inventario.ordenes.services import redactar

from .base import Prueba


def item(codigo, nombre, cantidad, costo):
    producto = SimpleNamespace(codigo=codigo, nombre=nombre)
    return SimpleNamespace(producto=producto, cantidad=cantidad, costo_unitario_neto=costo)


class OrdenCorreo(Prueba):
    comercio_ = SimpleNamespace(nombre="Repuestos Carlos")
    items = [
        item("FA-220", "Filtro <Aire>", 70, Decimal("2000.00")),
        item("AM-1L", "Aceite 1L", 1, None),
    ]

    def orden(self, contacto, plazo, total):
        proveedor = SimpleNamespace(nombre="Sur", contacto=contacto, lead_time_dias=plazo)
        return SimpleNamespace(numero=1, proveedor=proveedor, total_neto=Decimal(total))

    def test_01_asunto_saludo_con_contacto_items_total_plazo_y_firma(self):
        duenio = SimpleNamespace(nombre="Carlos Pérez", email="carlos@repuestos.test")
        asunto, texto = redactar(
            self.orden("Marta", 7, "140000.00"), self.items, self.comercio_, duenio
        )
        self.assertEqual(asunto, "Orden de compra OC-0001 · Repuestos Carlos")
        for linea in [
            "Hola Marta (Sur):",
            "- FA-220 · Filtro <Aire>: 70 unidades a $ 2.000,00 c/u (neto) = $ 140.000,00",
            "- AM-1L · Aceite 1L: 1 unidad, precio a confirmar",
            "Total neto estimado (sin IVA): $ 140.000,00",
            "Plazo de entrega esperado: 7 días",
            "Carlos Pérez · Repuestos Carlos",
            "carlos@repuestos.test",
        ]:
            self.assertIn(linea, texto)

    def test_02_sin_contacto_sin_costos_el_total_queda_a_confirmar_el_html_escapa(self):
        duenio = SimpleNamespace(nombre=None, email="x@y.test")
        _, texto = redactar(self.orden(None, 1, "0.00"), self.items[1:], self.comercio_, duenio)
        for linea in [
            "Hola, equipo de Sur:",
            "Total a confirmar según su lista vigente.",
            "Plazo de entrega esperado: 1 día",
            "\nRepuestos Carlos\nx@y.test",
        ]:
            self.assertIn(linea, texto)
        cuerpo = 'a <b> & "c"'
        html = correo.armar("orden", "Asunto", cuerpo=cuerpo)["html"]
        self.assertIn("a &lt;b&gt; &amp; &quot;c&quot;", html)
        self.assertEqual(en_pesos(Decimal("1234567.5")), "$ 1.234.567,50")

    def test_03_el_cupo_diario_cuenta_destinatarios_y_es_de_cada_comercio(self):
        with mock.patch.object(correo, "LIMITE_DIARIO", 5):
            correo.usar_cupo("a", 3)
            correo.usar_cupo("a", 2)
            with self.assertRaises(errores.ErrorApi) as e:
                correo.usar_cupo("a", 1)
            self.assertEqual(e.exception.code, "LIMITE_ALCANZADO")
            correo.usar_cupo("b", 5)
