"""Stock parado (HU-19)."""

import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from inventario import tenant
from inventario.models import Movimiento, Producto

from .base import Prueba, persona

# La hora de la consulta queda fija: así los días sin vender son exactos.
_ahora = datetime.now(timezone.utc)
AHORA = _ahora.replace(microsecond=_ahora.microsecond // 1000 * 1000)


def hace(dias):
    return AHORA - timedelta(days=dias)


def iso(momento):
    return momento.strftime("%Y-%m-%dT%H:%M:%S.") + f"{momento.microsecond // 1000:03d}Z"


def de(items, codigo):
    return next((i for i in items if i["producto"]["codigo"] == codigo), None)


class StockParado(Prueba):
    @classmethod
    def preparar(cls):
        claves = ["a", "b", "c", "d", "e", "free", "carga"]
        cls.duenio = {c: persona(f"duenio-{c}") for c in claves}
        cls.contador, cls.empleada = persona("contador"), persona("empleada")
        cls.comercio_id, cls.usuario_id = {}, {}
        for c, p in cls.duenio.items():
            equipo = {"CONTADOR": cls.contador, "EMPLEADO": cls.empleada} if c == "a" else {}
            cls.comercio(p, plan="FREE" if c == "free" else "PRO", **equipo)
            me = cls.get("/me", p).json()
            cls.comercio_id[c], cls.usuario_id[c] = me["comercio"]["id"], me["usuario"]["id"]

        # Comercio A: los casos de RN-15.
        cls.armar("a", "S-PARADO", alta=200, stock=10, costo=2100, ventas=[120])
        cls.armar("a", "S-NUNCA", alta=200, stock=5, costo=100)
        cls.armar("a", "S-VENDIO", alta=200, stock=4, costo=100, ventas=[10])
        cls.armar("a", "S-SINSTOCK", alta=200, stock=0, costo=100, ventas=[120])
        cls.armar("a", "S-BAJA", alta=200, stock=3, costo=100, activo=False)
        cls.armar("a", "S-NUEVO", alta=20, stock=6, costo=100)
        cls.armar("a", "S-ANULADA", alta=200, stock=7, costo=100, ventas=[150], anuladas=[5])
        cls.armar("a", "S-45", alta=200, stock=2, costo=100, ventas=[45])

        # Comercio B (CP-19.6): un solo producto parado de 21.000.
        cls.armar("b", "B-PARADO", alta=200, stock=10, costo=2100, ventas=[100])
        # Comercio C (CP-19.2d): todo lo que tiene stock vendió.
        cls.armar("c", "C-OK", alta=200, stock=8, costo=500, ventas=[3])
        # Comercio D (CP-19.2): stock valorizado de 100.000, con 34.000 parados.
        cls.armar("d", "D-21000", alta=200, stock=10, costo=2100, ventas=[100])
        cls.armar("d", "D-9000", alta=200, stock=3, costo=3000)
        cls.armar("d", "D-4000", alta=200, stock=2, costo=2000, ventas=[95])
        cls.armar("d", "D-OK", alta=200, stock=66, costo=1000, ventas=[5])
        # Comercio E (CP-19.2b): 30 productos parados.
        for i in range(30):
            cls.armar("e", f"E-{i:02d}", alta=200, stock=1, costo=100 + i)
        cls.armar("free", "F-01", alta=200, stock=3, costo=100)

    @classmethod
    def movimiento(cls, clave, producto, dias, tipo, efecto, resultante, **mas):
        return Movimiento(
            comercio_id=cls.comercio_id[clave],
            producto_id=producto.id,
            usuario_id=cls.usuario_id[clave],
            tipo=tipo,
            cantidad=abs(efecto),
            efecto_stock=efecto,
            stock_resultante=resultante,
            precio_unitario=producto.precio_venta if tipo == "VENTA" else None,
            fecha=hace(dias),
            creado_en=hace(dias),
            **mas,
        )

    @classmethod
    def producto_de(cls, clave, codigo, alta, stock, costo, activo=True, nombre=None):
        return Producto(
            id=uuid4(),
            comercio_id=cls.comercio_id[clave],
            codigo=codigo,
            codigo_normalizado=codigo,
            nombre=nombre or f"Producto {codigo}",
            precio_venta=costo * 2,
            alicuota_iva=21,
            costo_reposicion=costo,
            stock_actual=stock,
            stock_seguridad=1,
            activo=activo,
            creado_en=hace(alta),
        )

    @classmethod
    def armar(cls, clave, codigo, alta, stock, costo, ventas=(), anuladas=(), activo=True):
        """Crea el producto con su fecha de alta y sus ventas (días atrás, por fecha de venta)."""
        p = cls.producto_de(clave, codigo, alta, stock, costo, activo)
        movimientos = [cls.movimiento(clave, p, d, "VENTA", -1, stock) for d in ventas]
        pares = []
        for dias in anuladas:
            venta = cls.movimiento(clave, p, dias, "VENTA", -1, stock - 1)
            ajuste = cls.movimiento(
                clave, p, dias, "AJUSTE", 1, stock, motivo="ANULACION", corrige_a=venta
            )
            pares.append((venta, ajuste))
        with tenant.como_sistema():
            p.save(force_insert=True)
            Movimiento.todos.bulk_create(movimientos)
            for venta, ajuste in pares:
                venta.save(force_insert=True)
                ajuste.save(force_insert=True)
                Movimiento.todos.filter(id=venta.id).update(anulado_por_id=ajuste.id)

    def setUp(self):
        super().setUp()
        self.enterContext(self.a_las(AHORA.isoformat()))

    def parado(self, consulta="", quien="a", **opciones):
        quien = self.duenio.get(quien) or quien
        return self.get(f"/dead-stock{consulta}", quien, **opciones).json()

    # --- Detección (RN-15) ---

    def test_01_cp_19_1_producto_sin_ventas_en_el_periodo(self):
        items = self.parado("?dias=90")["items"]
        self.assertIncluye(
            de(items, "S-PARADO"),
            {
                "stock": 10,
                "costoReposicion": "2100.00",
                "capitalParado": "21000.00",
                "ultimaVenta": iso(hace(120)),
                "diasSinVender": 120,
            },
        )

    def test_02_cp_19_1b_producto_que_nunca_se_vendio(self):
        items = self.parado("?dias=90")["items"]
        self.assertIncluye(de(items, "S-NUNCA"), {"ultimaVenta": None, "diasSinVender": 200})

    def test_03_cp_19_1c_lo_que_no_es_stock_parado_y_una_venta_anulada_no_cuenta(self):
        items = self.parado("?dias=90")["items"]
        for codigo in ["S-VENDIO", "S-SINSTOCK", "S-BAJA", "S-NUEVO"]:
            self.assertIsNone(de(items, codigo), codigo)
        self.assertIncluye(
            de(items, "S-ANULADA"), {"ultimaVenta": iso(hace(150)), "diasSinVender": 150}
        )
        # S-45 vendió hace 45 días: con 90 no está parado.
        self.assertEqual(
            sorted(i["producto"]["codigo"] for i in items), ["S-ANULADA", "S-NUNCA", "S-PARADO"]
        )

    def test_04_cp_19_1d_el_periodo_cambia_el_resultado(self):
        de_30 = self.parado("?dias=30")["items"]
        de_60 = self.parado("?dias=60")["items"]
        self.assertIncluye(de(de_30, "S-45"), {"diasSinVender": 45})
        self.assertIsNone(de(de_60, "S-45"))
        # Con 30 días, el producto dado de alta hace 20 sigue afuera.
        self.assertIsNone(de(de_30, "S-NUEVO"))

    # --- Consulta ---

    def test_05_cp_19_2_totales_y_orden_por_capital_parado(self):
        r = self.parado("", "d")
        self.assertIncluye(
            r,
            {
                "dias": 90,
                "desde": iso(hace(90)),
                "hasta": iso(AHORA),
                "totales": {
                    "capitalParado": "34000.00",
                    "productos": 3,
                    "unidades": 15,
                    "porcentajeDelStock": "34.00",
                },
                "siguienteCursor": None,
            },
        )
        self.assertEqual(
            [[i["producto"]["codigo"], i["capitalParado"]] for i in r["items"]],
            [["D-21000", "21000.00"], ["D-9000", "9000.00"], ["D-4000", "4000.00"]],
        )
        # El porcentaje se calcula sobre el mismo stock valorizado que muestra el panel.
        panel = self.get("/dashboard", self.duenio["d"]).json()
        self.assertEqual(panel["stock"]["valorizacion"], "100000.00")

    def test_06_cp_19_2b_paginacion_por_cursor_con_los_mismos_totales(self):
        primera = self.parado("?limit=25", "e")
        self.assertEqual(len(primera["items"]), 25)
        segunda = self.parado(f"?limit=25&cursor={primera['siguienteCursor']}", "e")
        self.assertEqual(len(segunda["items"]), 5)
        self.assertIsNone(segunda["siguienteCursor"])
        ids = [i["producto"]["id"] for i in primera["items"] + segunda["items"]]
        self.assertEqual(len(set(ids)), 30)
        self.assertEqual(segunda["totales"], primera["totales"])

    def test_07_cp_19_2c_un_periodo_o_un_cursor_invalidos_responden_400(self):
        r = self.parado("?dias=45", espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertIn("dias", r["details"])
        self.parado("?cursor=nada", espera=400)

    def test_08_cp_19_2d_sin_stock_parado(self):
        r = self.parado("", "c")
        self.assertIncluye(
            r,
            {
                "totales": {
                    "capitalParado": "0.00",
                    "productos": 0,
                    "unidades": 0,
                    "porcentajeDelStock": "0.00",
                },
                "items": [],
            },
        )

    # --- Plan, permisos y aislamiento ---

    def test_09_cp_19_3_el_plan_free_recibe_402_con_el_plan_minimo(self):
        r = self.parado("", "free", espera=402)
        self.assertIncluye(r, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})

    def test_10_cp_19_3b_el_contador_consulta_y_la_empleada_recibe_403(self):
        self.parado("", self.contador)
        self.assertEqual(self.parado("", self.empleada, espera=403)["code"], "SIN_PERMISO")

    def test_11_cp_19_3c_cada_comercio_ve_solo_sus_productos(self):
        de_a = self.parado("?dias=180")["items"]
        de_d = self.parado("?dias=180", "d")["items"]
        self.assertTrue(all(i["producto"]["codigo"].startswith("S-") for i in de_a))
        self.assertTrue(all(i["producto"]["codigo"].startswith("D-") for i in de_d))

    def test_12_cp_19_6_el_panel_trae_el_capital_parado_de_90_dias_sin_importar_el_mes(self):
        mes_pasado = hace(40).isoformat()[:7]
        panel = self.get(f"/dashboard?periodo={mes_pasado}", self.duenio["b"]).json()
        self.assertEqual(panel["stockParado"], {"capitalParado": "21000.00", "productos": 1})
        lista = self.parado("?dias=90", "b")["totales"]
        self.assertIncluye(lista, {"capitalParado": "21000.00", "productos": 1})
        free = self.get("/dashboard", self.duenio["free"]).json()
        self.assertIsNone(free["stockParado"])

    def test_13_cp_19_4_carga_sintetica_5000_productos_y_50000_movimientos_en_menos_de_3_s(self):
        productos = [
            self.producto_de("carga", f"PERF-{i}", 300, 5, 600, nombre=f"Producto de carga {i:04d}")
            for i in range(5000)
        ]
        # 10 ventas por producto; los primeros 1.000 vendieron hace más de 90 días.
        movimientos = [
            self.movimiento("carga", p, 100 + k * 10 if i < 1000 else 5 + k * 8, "VENTA", -1, 5)
            for i, p in enumerate(productos)
            for k in range(10)
        ]
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos)
            Movimiento.todos.bulk_create(movimientos, batch_size=5000)

        self.parado("", "carga")  # calentamiento
        inicio = time.monotonic()
        r = self.parado("", "carga")
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertEqual(r["totales"]["productos"], 1000)
        self.assertEqual(r["items"][0]["diasSinVender"], 100)
