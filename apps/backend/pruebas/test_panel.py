"""Panel financiero (HU-04)."""

import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from inventario import tenant
from inventario.models import Movimiento, Producto

from .base import Prueba, persona

MES = "2026-08"
ANTERIOR = "2026-07"


class Panel(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto, cls.carla = persona("duenio-a"), persona("duenio-b"), persona("duenio-c")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto)
        cls.comercio_c = cls.comercio(cls.carla)
        cls.usuario_c = cls.get("/me", cls.carla).json()["usuario"]["id"]
        # CP-04.1: A (stock final 10, costo 100, precio 121 → neto 100), B (sin stock),
        # C (bajo: 3 de 5).
        cls.a = cls.alta(cls.ana, "A", 121, 100, 26)
        cls.b = cls.alta(cls.ana, "B", 60.5, 50, 0)
        cls.c = cls.alta(cls.ana, "C", 24.2, 20, 3, stockSeguridad=5)
        cls.venta(cls.a, 12, f"{MES}-10T12:00:00-03:00")
        cls.venta(cls.a, 4, f"{ANTERIOR}-10T12:00:00-03:00")
        gasto = {"concepto": "Comisiones", "tipo": "VARIABLE", "importe": 60, "periodo": MES}
        cls.post("/expenses", cls.ana, {**gasto, "periodicidad": "UNICO"}, espera=201)

    @classmethod
    def alta(cls, quien, codigo, precio, costo, stock, nombre=None, **datos):
        return cls.producto(
            quien,
            codigo,
            nombre=nombre or f"Producto {codigo}",
            precioVenta=precio,
            costoReposicion=costo,
            stockInicial=stock,
            alicuotaIva=21,
            **datos,
        )

    @classmethod
    def venta(cls, producto, cantidad, fecha, quien=None):
        datos = {"tipo": "VENTA", "productoId": producto, "cantidad": cantidad, "fecha": fecha}
        return cls.post("/movements", quien or cls.ana, datos, espera=201)

    def panel(self, periodo=MES, quien=None, **opciones):
        return self.get(f"/dashboard?periodo={periodo}", quien or self.ana, **opciones).json()

    def test_01_cp_04_1_panel_con_datos_del_mes(self):
        r = self.panel()
        self.assertEqual(r["periodo"], MES)
        self.assertEqual(
            r["stock"],
            {
                "productosActivos": 3,
                "unidades": 13,
                "valorizacion": "1060.00",
                "sinStock": 1,
                "stockBajo": 1,
            },
        )
        self.assertEqual(
            r["ventas"],
            {
                "unidadesVendidas": 12,
                "ventasNetas": "1200.00",
                "costoVendido": "1200.00",
                "margenBruto": "0.00",
                "margenBrutoPct": "0.00",
                "gastos": "60.00",
                "margenNeto": "-60.00",
                "margenNetoPct": "-5.00",
                "motivo": None,
            },
        )
        self.assertEqual(
            r["mesAnterior"],
            {
                "periodo": ANTERIOR,
                "unidadesVendidas": 4,
                "ventasNetas": "400.00",
                "variacionVentasPct": "200.00",
            },
        )
        self.assertEqual(
            r["topRentables"],
            [
                {
                    "producto": {"id": self.a, "codigo": "A", "nombre": "Producto A"},
                    "unidadesVendidas": 12,
                    "margenBruto": "0.00",
                    "margenBrutoPct": "0.00",
                    "margenBrutoMes": "0.00",
                }
            ],
        )
        sin_stock = {"id": self.b, "codigo": "B", "nombre": "Producto B"}
        bajo = {"id": self.c, "codigo": "C", "nombre": "Producto C"}
        self.assertEqual(
            r["alertas"],
            {
                "sinStock": {
                    "total": 1,
                    "items": [{**sin_stock, "stockActual": 0, "stockSeguridad": 0}],
                },
                "stockBajo": {
                    "total": 1,
                    "items": [{**bajo, "stockActual": 3, "stockSeguridad": 5}],
                },
                "faltanGastos": False,
                # Plan PRO sin productos en alerta de reposición todavía (HU-06).
                "reposicion": {"total": 0, "criticas": 0, "items": []},
            },
        )

    def test_02_cp_04_2_una_venta_nueva_se_refleja_en_la_siguiente_consulta(self):
        self.venta(self.a, 3, f"{MES}-20T12:00:00-03:00")
        r = self.panel()
        self.assertEqual(r["ventas"]["unidadesVendidas"], 15)
        self.assertEqual(r["stock"]["unidades"], 10)

    def test_03_cp_04_1c_mes_sin_ventas_ni_gastos(self):
        r = self.panel("2026-05")
        self.assertIncluye(
            r["ventas"], {"unidadesVendidas": 0, "margenNeto": None, "motivo": "SIN_GASTOS"}
        )
        self.assertEqual(r["topRentables"], [])
        self.assertIsNone(r["mesAnterior"]["variacionVentasPct"])
        self.assertIs(r["alertas"]["faltanGastos"], True)
        self.assertEqual(r["stock"]["productosActivos"], 3)

    def test_04_cp_04_1d_mes_invalido(self):
        self.assertIn("periodo", self.panel("2026-13", espera=400)["details"])

    def test_05_cp_04_1b_top_rentables_ordenado_por_margen_generado_solo_con_ventas(self):
        # Comercio B: márgenes unitarios 50, 90 y 10 con 10 ventas cada uno → 500, 900, 100;
        # uno sin ventas.
        p500 = self.alta(self.beto, "P500", 121, 50, 20, "Medio")
        p900 = self.alta(self.beto, "P900", 242, 110, 20, "Estrella")
        p100 = self.alta(self.beto, "P100", 121, 90, 20, "Flojo")
        self.alta(self.beto, "P0", 121, 10, 20, "Sin ventas")
        for id in [p500, p900, p100]:
            self.venta(id, 10, f"{MES}-05T12:00:00-03:00", self.beto)
        r = self.panel(MES, self.beto)
        self.assertEqual(
            [[x["producto"]["codigo"], x["margenBrutoMes"]] for x in r["topRentables"]],
            [["P900", "900.00"], ["P500", "500.00"], ["P100", "100.00"]],
        )
        self.assertIncluye(
            r["topRentables"][0],
            {"unidadesVendidas": 10, "margenBruto": "90.00", "margenBrutoPct": "45.00"},
        )

    def test_06_cp_04_5_duenio_y_contador_acceden_el_empleado_no(self):
        self.panel(MES, self.contador)
        r = self.panel(MES, self.empleada, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")

    def test_07_cp_04_5b_aislamiento_el_panel_de_a_no_incluye_nada_de_b(self):
        r = self.panel()
        self.assertEqual(r["stock"]["productosActivos"], 3)
        self.assertEqual(r["ventas"]["unidadesVendidas"], 15)
        self.assertEqual([x["producto"]["codigo"] for x in r["topRentables"]], ["A"])

    def test_08_cp_04_1e_alertas_de_reposicion_en_el_panel_pro_y_null_en_free(self):
        # Dos productos con ventas recientes que dejan el stock por debajo del umbral (RN-04):
        # D cobertura 3 días, E cobertura 9 días.
        d = self.alta(self.ana, "D", 121, 100, 33)
        e = self.alta(self.ana, "E", 121, 100, 39)
        reciente = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.venta(d, 30, reciente)
        self.venta(e, 30, reciente)
        self.post("/alerts/recalculate", self.ana)

        r = self.panel(MES, self.ana)
        self.assertIncluye(r["alertas"]["reposicion"], {"total": 2, "criticas": 1})
        items = r["alertas"]["reposicion"]["items"]
        self.assertEqual([i["producto"]["codigo"] for i in items], ["D", "E"])
        self.assertIncluye(
            items[0],
            {"severidad": "CRITICA", "stock": 3, "diasCobertura": 3, "cantidadSugerida": 34},
        )
        self.assertIsNone(self.panel(MES, self.beto)["alertas"]["reposicion"])

    def test_09_cp_04_3_carga_sintetica_5000_productos_y_50000_movimientos_en_menos_de_3_s(self):
        productos = [
            Producto(
                id=uuid4(),
                comercio_id=self.comercio_c,
                codigo=f"PERF-{i}",
                codigo_normalizado=f"PERF-{i}",
                nombre=f"Producto de carga {i:04d}",
                precio_venta=121,
                alicuota_iva=21,
                costo_reposicion=70,
                stock_actual=100,
                stock_seguridad=10,
            )
            for i in range(5000)
        ]
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos)
            Movimiento.todos.bulk_create(
                (
                    Movimiento(
                        comercio_id=self.comercio_c,
                        producto_id=productos[n % 5000].id,
                        usuario_id=self.usuario_c,
                        tipo="VENTA",
                        cantidad=1,
                        efecto_stock=-1,
                        stock_resultante=99,
                        precio_unitario=121,
                        fecha=datetime.fromisoformat(f"{MES}-{n % 28 + 1:02d}T12:00:00-03:00"),
                    )
                    for n in range(50000)
                ),
                batch_size=5000,
            )

        self.panel(MES, self.carla)  # calentamiento
        inicio = time.monotonic()
        r = self.panel(MES, self.carla)
        segundos = time.monotonic() - inicio
        self.assertEqual(r["stock"]["productosActivos"], 5000)
        self.assertEqual(r["ventas"]["unidadesVendidas"], 50000)
        self.assertEqual(len(r["topRentables"]), 5)
        self.assertLess(segundos, 3)
