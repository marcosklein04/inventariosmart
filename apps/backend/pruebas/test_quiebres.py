"""Pérdidas por falta de stock (HU-18)."""

import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from inventario import tenant
from inventario.models import Movimiento, Producto

from .base import Prueba, persona

# La hora de la consulta queda fija: un quiebre en curso cambia de cifra con cada segundo.
_ahora = datetime.now(timezone.utc)
AHORA = _ahora.replace(microsecond=_ahora.microsecond // 1000 * 1000)
HORA = timedelta(hours=1)


def hace(dias):
    return AHORA - timedelta(days=dias)


def iso(momento):
    return momento.strftime("%Y-%m-%dT%H:%M:%S.") + f"{momento.microsecond // 1000:03d}Z"


def de(items, codigo):
    return next((i for i in items if i["producto"]["codigo"] == codigo), None)


class Quiebres(Prueba):
    @classmethod
    def preparar(cls):
        claves = ["a", "b", "d", "e", "free", "carga"]
        cls.duenio = {c: persona(f"duenio-{c}") for c in claves}
        cls.contador, cls.empleada = persona("contador"), persona("empleada")
        cls.comercio_id, cls.usuario_id = {}, {}
        for c, p in cls.duenio.items():
            equipo = {"CONTADOR": cls.contador, "EMPLEADO": cls.empleada} if c == "a" else {}
            cls.comercio(p, plan="FREE" if c == "free" else "PRO", **equipo)
            me = cls.get("/me", p).json()
            cls.comercio_id[c], cls.usuario_id[c] = me["comercio"]["id"], me["usuario"]["id"]

        # Comercio A: los casos de RN-14. Cada paso es [días atrás, tipo, stock que deja].
        cls.armar("a", "Q-CERRADO", [[60, "INGRESO", 20], [12, "VENTA", 0], [7, "INGRESO", 30]])
        cls.armar("a", "Q-CURSO", [[30, "INGRESO", 10], [4, "VENTA", 0]])
        cls.armar(
            "a",
            "Q-VARIOS",
            [
                [60, "INGRESO", 5],
                [14, "VENTA", 0],
                [11, "INGRESO", 8],
                [7, "VENTA", 0],
                [5, "INGRESO", 3],
            ],
        )
        cls.armar("a", "Q-ANTES", [[120, "INGRESO", 2], [40, "VENTA", 0], [25, "INGRESO", 10]])
        cls.armar("a", "Q-DEMANDA", [[35, "INGRESO", 60], [5, "VENTA", 0]])
        cls.armar("a", "Q-POCOS", [[10, "INGRESO", 3], [7, "VENTA", 0]])
        cls.armar("a", "Q-SINVENTAS", [[25, "INGRESO", 5], [5, "AJUSTE", 0]])
        # Nunca tuvo stock, nunca quedó en cero, y uno dado de baja: no aparecen.
        cls.armar("a", "Q-NUNCA", [])
        cls.armar("a", "Q-OK", [[50, "INGRESO", 40], [10, "VENTA", 30]])
        cls.armar("a", "Q-BAJA", [[20, "INGRESO", 4], [3, "VENTA", 0]], activo=False)
        cls.armar_anulada()

        # Comercio B: un producto que nunca se quedó sin stock.
        cls.armar("b", "B-OK", [[40, "INGRESO", 10], [2, "VENTA", 8]])

        # Comercio D (CP-18.3, CP-18.7): ganancias perdidas de 4.000, 9.000 y una no calculable.
        cls.armar("d", "D-4000", [[35, "INGRESO", 60], [5, "VENTA", 0]])
        # 150 unidades en 30 días con stock = 5 por día; 4,5 días sin stock = 22,5 × 400 = 9.000.
        cls.armar("d", "D-9000", [[34.5, "INGRESO", 150], [4.5, "VENTA", 0]])
        cls.armar("d", "D-NC", [[6, "INGRESO", 2], [2, "VENTA", 0]])

        # Comercio E (CP-18.3b): 30 productos con quiebres.
        for i in range(30):
            cls.armar("e", f"E-{i:02d}", [[40, "INGRESO", 30], [10 + i * 0.1, "VENTA", 0]])

        # Comercio FREE, con un producto que estuvo sin stock.
        cls.armar("free", "F-01", [[20, "INGRESO", 3], [2, "VENTA", 0]])

    @classmethod
    def movimiento(
        cls, clave, producto, tipo, cantidad, efecto, resultante, instante, motivo=None, **mas
    ):
        precio = 1210 if tipo == "VENTA" else None
        return Movimiento(
            comercio_id=cls.comercio_id[clave],
            producto_id=producto,
            usuario_id=cls.usuario_id[clave],
            tipo=tipo,
            cantidad=cantidad,
            efecto_stock=efecto,
            stock_resultante=resultante,
            precio_unitario=precio,
            fecha=instante,
            creado_en=instante,
            motivo=motivo,
            **mas,
        )

    @classmethod
    def producto_de(cls, clave, codigo, stock, **mas):
        return Producto(
            id=uuid4(),
            comercio_id=cls.comercio_id[clave],
            codigo=codigo,
            codigo_normalizado=codigo,
            precio_venta=1210,
            alicuota_iva=21,
            costo_reposicion=600,
            stock_actual=stock,
            **{"nombre": f"Producto {codigo}", **mas},
        )

    @classmethod
    def armar(cls, clave, codigo, pasos, activo=True):
        """Crea el producto con su historia de stock, con las fechas de registro de cada paso."""
        producto = cls.producto_de(clave, codigo, pasos[-1][2] if pasos else 0, stock_seguridad=2)
        producto.activo = activo
        stock, movimientos = 0, []
        for i, (dias, tipo, resultante) in enumerate(pasos):
            efecto, stock = resultante - stock, resultante
            cantidad = efecto if tipo == "AJUSTE" else abs(efecto)
            motivo = "STOCK_INICIAL" if i == 0 and tipo == "INGRESO" else None
            movimientos.append(
                cls.movimiento(
                    clave, producto.id, tipo, cantidad, efecto, resultante, hace(dias), motivo
                )
            )
        with tenant.como_sistema():
            producto.save(force_insert=True)
            Movimiento.todos.bulk_create(movimientos)

    @classmethod
    def armar_anulada(cls):
        """CP-18.1d: una venta que dejó el stock en 0 y se anuló una hora después."""
        p = cls.producto_de("a", "Q-ANULADA", 4, stock_seguridad=1)
        venta_hecha = hace(3)
        ingreso = cls.movimiento("a", p.id, "INGRESO", 4, 4, 4, hace(30), motivo="STOCK_INICIAL")
        venta = cls.movimiento("a", p.id, "VENTA", 4, -4, 0, venta_hecha)
        ajuste = cls.movimiento(
            "a", p.id, "AJUSTE", 4, 4, 4, venta_hecha + HORA, motivo="ANULACION", corrige_a=venta
        )
        with tenant.como_sistema():
            p.save(force_insert=True)
            for m in (ingreso, venta, ajuste):
                m.save(force_insert=True)
            Movimiento.todos.filter(id=venta.id).update(anulado_por_id=ajuste.id)

    def setUp(self):
        super().setUp()
        self.enterContext(self.a_las(AHORA.isoformat()))

    def quiebres(self, consulta="", quien="a", **opciones):
        persona = self.duenio.get(quien) or quien
        return self.get(f"/stockouts{consulta}", persona, **opciones).json()

    # --- Detección de quiebres (RN-14) ---

    def test_01_cp_18_1_un_quiebre_cerrado(self):
        r = self.quiebres("?dias=30")
        self.assertIsNone(r["siguienteCursor"])
        self.assertIncluye(
            de(r["items"], "Q-CERRADO"),
            {
                "quiebres": 1,
                "diasSinStock": 5,
                "enCurso": False,
                "inicioUltimo": iso(hace(12)),
            },
        )

    def test_02_cp_18_1b_un_quiebre_en_curso_cuenta_hasta_ahora(self):
        r = self.quiebres("?dias=30")
        self.assertIncluye(
            de(r["items"], "Q-CURSO"),
            {"quiebres": 1, "diasSinStock": 4, "enCurso": True, "inicioUltimo": iso(hace(4))},
        )
        self.assertEqual(r["totales"]["enCurso"], sum(i["enCurso"] for i in r["items"]))

    def test_03_cp_18_1c_varios_quiebres_y_solo_la_parte_del_periodo_de_uno_que_empezo_antes(self):
        items = self.quiebres("?dias=30")["items"]
        self.assertIncluye(de(items, "Q-VARIOS"), {"quiebres": 2, "diasSinStock": 5})
        self.assertIncluye(
            de(items, "Q-ANTES"), {"quiebres": 1, "diasSinStock": 5, "enCurso": False}
        )

    def test_04_cp_18_1d_una_venta_anulada_deja_un_quiebre_de_una_hora_y_no_cuenta_demanda(self):
        p = de(self.quiebres("?dias=30")["items"], "Q-ANULADA")
        self.assertIncluye(p, {"quiebres": 1, "diasSinStock": 0, "enCurso": False})
        # Sin la venta anulada no hay ventas: no se estima.
        self.assertEqual(p["motivo"], "SIN_HISTORIAL")

    def test_05_no_aparecen_los_que_nunca_tuvieron_stock_ni_quedaron_en_cero_ni_las_bajas(self):
        items = self.quiebres("?dias=30")["items"]
        for codigo in ["Q-NUNCA", "Q-OK", "Q-BAJA"]:
            self.assertIsNone(de(items, codigo), codigo)

    # --- Estimación de la pérdida (RN-14) ---

    def test_06_cp_18_2_la_demanda_sale_de_los_dias_con_stock(self):
        self.assertIncluye(
            de(self.quiebres("?dias=30")["items"], "Q-DEMANDA"),
            {
                "diasSinStock": 5,
                "enCurso": True,
                "demandaDiaria": "2.0",
                "unidadesPerdidas": "10.0",
                "ventaPerdida": "10000.00",
                "gananciaPerdida": "4000.00",
                "motivo": None,
            },
        )

    def test_07_cp_18_2b_sin_historial_suficiente_no_se_estima_ni_suma(self):
        r = self.quiebres("?dias=30")
        for codigo in ["Q-POCOS", "Q-SINVENTAS"]:
            self.assertIncluye(
                de(r["items"], codigo),
                {
                    "motivo": "SIN_HISTORIAL",
                    "demandaDiaria": None,
                    "unidadesPerdidas": None,
                    "ventaPerdida": None,
                    "gananciaPerdida": None,
                },
            )
        self.assertEqual(de(r["items"], "Q-POCOS")["diasSinStock"], 7)
        suma = sum(Decimal(i["gananciaPerdida"] or 0) for i in r["items"])
        self.assertAlmostEqual(float(r["totales"]["gananciaPerdida"]), float(suma), places=2)
        self.assertEqual(r["totales"]["productosAfectados"], len(r["items"]))

    # --- Consulta ---

    def test_08_cp_18_3_totales_y_orden_por_ganancia_perdida_con_los_no_calculables_al_final(self):
        r = self.quiebres("", "d")
        self.assertEqual(r["dias"], 30)
        self.assertEqual(r["hasta"], iso(AHORA))
        self.assertEqual(r["desde"], iso(hace(30)))
        self.assertIncluye(
            r["totales"], {"gananciaPerdida": "13000.00", "productosAfectados": 3, "enCurso": 3}
        )
        self.assertEqual(
            [[i["producto"]["codigo"], i["gananciaPerdida"]] for i in r["items"]],
            [["D-9000", "9000.00"], ["D-4000", "4000.00"], ["D-NC", None]],
        )

    def test_09_cp_18_3b_paginacion_por_cursor_con_los_mismos_totales(self):
        primera = self.quiebres("?limit=25", "e")
        self.assertEqual(len(primera["items"]), 25)
        self.assertIsInstance(primera["siguienteCursor"], str)
        segunda = self.quiebres(f"?limit=25&cursor={primera['siguienteCursor']}", "e")
        self.assertEqual(len(segunda["items"]), 5)
        self.assertIsNone(segunda["siguienteCursor"])
        ids = [i["producto"]["id"] for i in primera["items"] + segunda["items"]]
        self.assertEqual(len(set(ids)), 30)
        self.assertEqual(segunda["totales"], primera["totales"])
        self.assertEqual(primera["totales"]["productosAfectados"], 30)

    def test_10_cp_18_3c_un_periodo_o_un_cursor_invalidos_responden_400(self):
        r = self.quiebres("?dias=45", espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertIn("dias", r["details"])
        self.quiebres("?cursor=nada", espera=400)

    def test_11_cp_18_3d_sin_quiebres_totales_en_cero_y_lista_vacia(self):
        r = self.quiebres("", "b")
        self.assertIncluye(
            r,
            {
                "totales": {
                    "gananciaPerdida": "0.00",
                    "ventaPerdida": "0.00",
                    "unidadesPerdidas": "0.0",
                    "productosAfectados": 0,
                    "enCurso": 0,
                },
                "items": [],
                "siguienteCursor": None,
            },
        )

    def test_12_con_90_dias_entra_tambien_el_quiebre_de_hace_40_dias_entero(self):
        r = self.quiebres("?dias=90")
        self.assertIncluye(de(r["items"], "Q-ANTES"), {"diasSinStock": 15})

    # --- Plan, permisos y aislamiento ---

    def test_13_cp_18_4_el_plan_free_recibe_402_con_el_plan_minimo(self):
        r = self.quiebres("", "free", espera=402)
        self.assertIncluye(r, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})

    def test_14_cp_18_4b_el_contador_consulta_y_la_empleada_recibe_403(self):
        self.quiebres("", self.contador)
        r = self.quiebres("", self.empleada, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")

    def test_15_cp_18_4c_cada_comercio_ve_solo_sus_productos(self):
        de_a = self.quiebres("?dias=90")["items"]
        de_d = self.quiebres("?dias=90", "d")["items"]
        ids_d = {i["producto"]["id"] for i in de_d}
        self.assertFalse(any(i["producto"]["id"] in ids_d for i in de_a))
        self.assertEqual(
            sorted(i["producto"]["codigo"] for i in de_d), ["D-4000", "D-9000", "D-NC"]
        )

    # --- Panel ---

    def test_16_cp_18_7_el_panel_trae_los_totales_de_los_ultimos_30_dias_sin_importar_el_mes(
        self,
    ):
        lista = self.quiebres("", "d")["totales"]
        mes_pasado = hace(40).isoformat()[:7]
        panel = self.get(f"/dashboard?periodo={mes_pasado}", self.duenio["d"]).json()
        self.assertEqual(
            panel["quiebres"],
            {
                "gananciaPerdida": "13000.00",
                "ventaPerdida": lista["ventaPerdida"],
                "productosAfectados": 3,
            },
        )
        free = self.get("/dashboard", self.duenio["free"]).json()
        self.assertIsNone(free["quiebres"])

    def test_17_cp_18_5_carga_sintetica_5000_productos_y_50000_movimientos_en_menos_de_3_s(self):
        productos = [
            self.producto_de(
                "carga",
                f"PERF-{i}",
                # Los primeros 500 terminan en 0: un quiebre en curso cada uno.
                0 if i < 500 else 1,
                nombre=f"Producto de carga {i:04d}",
                stock_seguridad=1,
            )
            for i in range(5000)
        ]
        # 10 movimientos por producto en los últimos 80 días: un ingreso de 10 y nueve ventas.
        movimientos = []
        for i, p in enumerate(productos):
            final = p.stock_actual
            for k in range(10):
                # La última venta de los que terminan en 0 es de 2 unidades.
                vendidas = 2 if k == 9 and final == 0 else 1
                efecto = 10 if k == 0 else -vendidas
                resultante = 10 if k == 0 else 10 - k - (vendidas - 1)
                instante = hace(80 - k * 8 - (i % 7) * 0.01)
                tipo = "INGRESO" if k == 0 else "VENTA"
                movimientos.append(
                    self.movimiento(
                        "carga", p.id, tipo, abs(efecto), efecto, resultante, instante
                    )
                )
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos)
            Movimiento.todos.bulk_create(movimientos, batch_size=5000)

        duenio = self.duenio["carga"]
        self.quiebres("?dias=90", "carga")  # calentamiento
        inicio = time.monotonic()
        r = self.quiebres("?dias=90", "carga")
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertEqual(r["totales"]["productosAfectados"], 500)

        # El panel, que ahora incluye el bloque de quiebres, también.
        self.get("/dashboard", duenio)
        inicio = time.monotonic()
        panel = self.get("/dashboard", duenio).json()
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertEqual(panel["quiebres"]["productosAfectados"], 500)
