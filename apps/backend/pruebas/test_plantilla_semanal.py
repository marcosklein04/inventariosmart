"""Correo del reporte semanal (HU-09)."""

from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings

from inventario.reportes import services

PRODUCTO = {
    "id": "6f1e2d3c-4b5a-4c6d-8e7f-90a1b2c3d4e5",
    "codigo": "FA-220",
    "nombre": "Filtro <Aire>",
}

CONTENIDO = {
    "semana": "2026-W38",
    "desde": "2026-09-14T03:00:00.000Z",
    "hasta": "2026-09-21T03:00:00.000Z",
    "mesGastos": "2026-09",
    "resumen": {
        "unidadesVendidas": 40,
        "ventasNetas": "113223.10",
        "costoVendido": "72000.00",
        "margenBruto": "41223.10",
        "margenBrutoPct": "36.41",
        "gastoPorUnidad": "2500.00",
        "gastos": "100000.00",
        "margenNeto": "-58776.90",
        "margenNetoPct": "-51.91",
        "motivo": None,
    },
    "semanaAnterior": {
        "semana": "2026-W37",
        "ventasNetas": "100000.00",
        "unidadesVendidas": 35,
        "variacionVentasPct": "13.22",
    },
    "estrellas": [
        {
            "producto": PRODUCTO,
            "unidadesVendidas": 30,
            "margenBruto": "1123.14",
            "margenBrutoPct": "34.85",
            "margenBrutoSemana": "33694.20",
        }
    ],
    "oportunidades": {
        "comprarMasBarato": {
            "items": [
                {
                    "producto": PRODUCTO,
                    "proveedorActual": "Norte",
                    "proveedorSugerido": "Sur",
                    "proveedorSugeridoId": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
                    "costoActual": "2340.00",
                    "costoSugerido": "2000.00",
                    "unidades30d": 60,
                    "ahorroEstimado": "20400.00",
                }
            ],
            "total": "20400.00",
        },
        "capitalInmovilizado": {"items": [], "total": "0.00"},
        "margenBajo": {"items": [], "total": "0.00"},
    },
    "alertasCriticas": [
        {"producto": PRODUCTO, "stock": 3, "diasCobertura": 1, "cantidadSugerida": 64}
    ],
    "generadoEn": "2026-09-21T11:00:00.000Z",
}


def armar(comercio, contenido, web, id):
    reporte = SimpleNamespace(id=id, semana=contenido["semana"], contenido=contenido)
    with override_settings(WEB_URL=web):
        return services._correo(reporte, SimpleNamespace(nombre=comercio))


class PlantillaSemanal(SimpleTestCase):
    def test_01_asunto_con_el_rango_numeros_estrellas_oportunidades_alertas_y_enlace(self):
        c = armar("Repuestos Carlos", CONTENIDO, "https://inventariosmart.example/", "rep-1")
        self.assertEqual(c["asunto"], "Tu semana en Repuestos Carlos · 14 sept al 20 sept")
        html, texto = c["html"], c["texto"]
        self.assertIn("$ 113.223,10", html)
        self.assertIn("▲ 13,22 % más que la semana anterior", html)
        self.assertIn("Filtro &lt;Aire&gt;", html)
        self.assertIn("$ 33.694,20", html)
        self.assertIn("Comprar más barato", html)
        self.assertIn("ahorro <b>$ 20.400,00</b>", html)
        self.assertIn("Reposición urgente", html)
        self.assertIn('href="https://inventariosmart.example/reportes/rep-1"', html)
        self.assertIn("Margen neto: $ -58.776,90 (-51,91 %)", texto)
        self.assertIn("- Filtro <Aire>: 30 vendidas, 34,85 % de margen, $ 33.694,20", texto)
        self.assertIn("Ver el reporte: https://inventariosmart.example/reportes/rep-1", texto)

    def test_02_sin_ventas_ni_oportunidades_lo_dice_en_lenguaje_claro(self):
        vacio = {
            **CONTENIDO,
            "resumen": {
                **CONTENIDO["resumen"],
                "unidadesVendidas": 0,
                "margenNeto": None,
                "margenNetoPct": None,
                "motivo": "SIN_VENTAS",
            },
            "semanaAnterior": {**CONTENIDO["semanaAnterior"], "variacionVentasPct": None},
            "estrellas": [],
            "oportunidades": {
                "comprarMasBarato": {"items": [], "total": "0.00"},
                "capitalInmovilizado": {"items": [], "total": "0.00"},
                "margenBajo": {"items": [], "total": "0.00"},
            },
            "alertasCriticas": [],
        }
        c = armar("Kiosco", vacio, "https://x.test", "rep-2")
        self.assertIn("Sin ventas esta semana.", c["html"])
        self.assertIn("Sin oportunidades esta semana", c["html"])
        self.assertIn("sin semana anterior para comparar", c["html"])
        self.assertNotIn("Reposición urgente", c["html"])
        self.assertIn("Margen neto: no calculable", c["texto"])
        self.assertEqual(services.etiqueta("2026-W40"), "28 sept al 4 oct")
