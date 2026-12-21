"""Alertas predictivas de reposición (HU-06)."""

import time
from datetime import datetime, timedelta
from uuid import uuid4

from django.core import mail

from inventario import tenant
from inventario.campos import ahora
from inventario.models import Alerta, Comercio, Movimiento, Producto

from .base import Prueba, persona

DIA = timedelta(days=1)


def hace_dias(n):
    return (ahora() - n * DIA).isoformat()


def instante(texto):
    return datetime.fromisoformat(texto)


class Alertas(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto = persona("duenio-a"), persona("duenio-b")
        cls.libre, cls.empleada, cls.contador = (
            persona("duenio-free"), persona("empleada"), persona("contador")
        )  # fmt: skip
        cls.comercio_a = cls.comercio(
            cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador
        )
        cls.comercio(cls.beto, plan="PRO")
        cls.comercio(cls.libre)
        # CP-06.1: proveedor Norte (lead time 5), FA-220 con seguridad 4, 60 unidades vendidas en
        # 30 días (stock inicial 78 → 18) y anticipación 3 (default).
        norte = cls.post("/suppliers", cls.ana, {"nombre": "Norte", "leadTimeDias": 5}, espera=201)
        cls.filtro = cls.crear("FA-220", "Filtro Aire FA-220", 108, stockSeguridad=4)
        principal = {"proveedorPrincipalId": norte.json()["id"]}
        cls.patch(f"/products/{cls.filtro}", cls.ana, principal, espera=200)
        # Fuera de la ventana de 30 días: no cuenta para la velocidad (RN-04).
        cls.vender(cls.filtro, 30, 40)
        for cantidad, dias in [(20, 25), (20, 12), (20, 2)]:
            cls.vender(cls.filtro, cantidad, dias)

    @classmethod
    def crear(cls, codigo, nombre, stock, **mas):
        return cls.producto(
            cls.ana, codigo, nombre=nombre, precioVenta=3900, costoReposicion=2100,
            alicuotaIva=21, stockInicial=stock, **mas
        )  # fmt: skip

    @classmethod
    def mover(cls, producto, tipo, cantidad, **mas):
        datos = {"tipo": tipo, "productoId": producto, "cantidad": cantidad, **mas}
        return cls.post("/movements", cls.ana, datos, espera=201).json()

    @classmethod
    def vender(cls, producto, cantidad, dias):
        return cls.mover(producto, "VENTA", cantidad, fecha=hace_dias(dias))

    def recalcular(self, quien=None, espera=200):
        return self.post("/alerts/recalculate", quien or self.ana, espera=espera).json()

    def listar(self, consulta="estado=ACTIVA", quien=None, espera=200):
        return self.get(f"/alerts?{consulta}", quien or self.ana, espera=espera).json()

    def resumen(self, quien=None):
        return self.get("/alerts/summary", quien or self.ana, espera=200).json()

    def accion(self, id, accion, quien=None, espera=200):
        datos = {"accion": accion}
        return self.patch(f"/alerts/{id}", quien or self.ana, datos, espera=espera).json()

    def de(self, producto, consulta="estado=TODAS"):
        return [a for a in self.listar(consulta)["items"] if a["producto"]["id"] == producto]

    def test_01_cp_06_1_cp_06_2_punto_de_reposicion_umbral_y_alerta_antes_del_quiebre(self):
        r = self.recalcular()
        self.assertIncluye(r, {"creadas": 1, "actualizadas": 0, "resueltas": 0})
        items = self.listar()["items"]
        self.assertEqual(len(items), 1)
        a = items[0]
        type(self).alerta = a["id"]
        self.assertIncluye(
            a,
            {
                "producto": {
                    "id": self.filtro,
                    "codigo": "FA-220",
                    "stockActual": 18,
                    "estadoStock": "OK",
                },
                "proveedor": {"nombre": "Norte", "leadTimeDias": 5},
                "estado": "ACTIVA",
                "severidad": "PROXIMA",
                "stock": 18,
                "velocidadDiaria": "2.000",
                "diasCobertura": 9,
                "puntoReposicion": 14,
                "umbral": 20,
                "leadTimeDias": 5,
                "diasAnticipacion": 3,
                "cantidadSugerida": 56,
                "pospuestaHasta": None,
                "atendidaEn": None,
                "resueltaEn": None,
            },
        )
        self.assertIsNotNone(a["notificadaEn"])
        type(self).correos = list(mail.outbox)

    def test_02_cp_06_3b_el_resumen_por_correo_llega_una_sola_vez_a_los_duenios(self):
        enviados = [c for c in self.correos if self.ana.email in c.to]
        self.assertEqual(len(enviados), 1)
        c = enviados[0]
        self.assertIn("1 producto para reponer", c.subject)
        for texto in ["FA-220", "cobertura 9 días", "sugerido 56"]:
            self.assertIn(texto, c.body)
        self.assertIn("/alertas", c.alternatives[0][0])

        # Un recálculo sin alertas nuevas no vuelve a escribir (CP-06.2d: no duplica la alerta).
        r = self.recalcular()
        self.assertIncluye(r, {"creadas": 0, "actualizadas": 1, "resueltas": 0})
        self.assertEqual(mail.outbox, [])
        self.assertEqual(len(self.listar()["items"]), 1)

    def test_03_cp_06_4_la_anticipacion_por_producto_cambia_el_umbral(self):
        def anticipar(dias):
            datos = {"diasAnticipacionAlerta": dias}
            self.patch(f"/products/{self.filtro}", self.ana, datos, espera=200)
            return self.recalcular()

        self.assertIncluye(anticipar(0), {"creadas": 0, "resueltas": 1})
        resuelta = self.de(self.filtro, "estado=RESUELTA")[0]
        self.assertIncluye(resuelta, {"estado": "RESUELTA", "umbral": 14})
        self.assertIsNotNone(resuelta["resueltaEn"])

        self.assertIncluye(anticipar(10), {"creadas": 1})
        activa = self.de(self.filtro, "estado=ACTIVA")[0]
        self.assertIncluye(activa, {"estado": "ACTIVA", "umbral": 34, "diasAnticipacion": 10})
        type(self).alerta = activa["id"]

        self.assertIncluye(anticipar(3), {"creadas": 0, "actualizadas": 1, "resueltas": 0})
        self.assertIncluye(
            self.de(self.filtro, "estado=ACTIVA")[0], {"id": self.alerta, "umbral": 20}
        )

    def test_04_cp_06_2b_por_debajo_del_punto_de_reposicion_la_alerta_es_critica(self):
        self.mover(self.filtro, "AJUSTE", -8, motivo="INVENTARIO")
        self.recalcular()
        self.assertIncluye(
            self.de(self.filtro, "estado=ACTIVA")[0],
            {"id": self.alerta, "severidad": "CRITICA", "stock": 10, "diasCobertura": 5},
        )

    def test_05_cp_06_5b_posponer_7_dias_y_reactivacion_al_vencer(self):
        r = self.accion(self.alerta, "POSPONER")
        self.assertEqual(r["estado"], "POSPUESTA")
        falta = instante(r["pospuestaHasta"]) - ahora()
        self.assertTrue(timedelta(days=6.9) < falta < timedelta(days=7.1), falta)
        self.assertIncluye(self.resumen(), {"activas": 0, "pospuestas": 1})
        self.recalcular()
        self.assertIncluye(self.de(self.filtro, "estado=POSPUESTA")[0], {"id": self.alerta})

        with tenant.como_sistema():
            Alerta.todos.filter(id=self.alerta).update(pospuesta_hasta=ahora() - DIA)
        self.recalcular()
        self.assertIncluye(
            self.de(self.filtro, "estado=ACTIVA")[0],
            {"id": self.alerta, "estado": "ACTIVA", "pospuestaHasta": None},
        )

    def test_06_cp_06_5_atender_no_se_vuelve_a_generar_hasta_que_entre_mercaderia(self):
        r = self.accion(self.alerta, "ATENDER")
        self.assertEqual(r["estado"], "ATENDIDA")
        self.assertIsNotNone(r["atendidaEn"])
        self.assertEqual(self.recalcular()["creadas"], 0)
        self.assertEqual(self.de(self.filtro, "estado=ACTIVA"), [])

    def test_07_cp_06_5f_vencido_el_plazo_de_entrega_sin_ingreso_se_vuelve_a_alertar(self):
        id = self.crear("VENC-1", "Vencido", 31)
        self.vender(id, 30, 3)
        self.recalcular()
        (a,) = self.de(id, "estado=ACTIVA")
        self.accion(a["id"], "ATENDER")

        def atrasar(dias):
            # El último ingreso (stock inicial) tiene que ser anterior a la atención: se atrasan.
            Movimiento.todos.using("duenio").filter(producto_id=id).update(
                creado_en=ahora() - 30 * DIA
            )
            Alerta.todos.using("duenio").filter(id=a["id"]).update(atendida_en=ahora() - dias * DIA)

        atrasar(6)
        self.recalcular()
        self.assertEqual(self.de(id, "estado=ACTIVA"), [])
        atrasar(8)
        self.recalcular()
        nuevas = self.de(id, "estado=ACTIVA")
        self.assertEqual(len(nuevas), 1)
        self.accion(nuevas[0]["id"], "ATENDER")

    def test_08_cp_06_5c_un_ingreso_posterior_a_la_atencion_habilita_una_alerta_nueva(self):
        self.mover(self.filtro, "INGRESO", 2, motivo="COMPRA")
        self.assertEqual(self.recalcular()["creadas"], 1)
        activa = self.de(self.filtro, "estado=ACTIVA")[0]
        self.assertIncluye(activa, {"estado": "ACTIVA", "stock": 12, "severidad": "CRITICA"})
        type(self).alerta = activa["id"]

    def test_09_cp_06_2c_se_resuelve_sola_al_reponer_por_encima_del_umbral(self):
        self.mover(self.filtro, "INGRESO", 30, motivo="COMPRA")
        self.assertEqual(self.recalcular()["resueltas"], 1)
        self.assertEqual(self.de(self.filtro, "estado=ACTIVA"), [])
        cerrada = next(a for a in self.de(self.filtro, "estado=RESUELTA") if a["id"] == self.alerta)
        self.assertIsNotNone(cerrada["resueltaEn"])

    def test_10_cp_06_5d_una_alerta_cerrada_no_se_atiende_accion_desconocida_es_400(self):
        self.assertEqual(self.accion(self.alerta, "ATENDER", espera=409)["code"], "CONFLICTO")
        self.assertEqual(self.accion(self.alerta, "BORRAR", espera=400)["code"], "VALIDACION")
        self.accion(uuid4(), "ATENDER", espera=404)

    def test_11_cp_06_1c_cp_06_1d_ventas_anuladas_no_cuentan_y_sin_proveedor_el_plazo_es_7(self):
        b = self.crear("B-ANUL", "Producto B", 66, diasAnticipacionAlerta=90)
        self.vender(b, 30, 10)
        anulada = self.vender(b, 30, 5)
        self.post(f"/movements/{anulada['id']}/anular", self.ana, espera=201)
        self.recalcular()
        self.assertIncluye(
            self.de(b, "estado=ACTIVA")[0],
            {
                "proveedor": None,
                "velocidadDiaria": "1.000",
                "leadTimeDias": 7,
                "puntoReposicion": 7,
                "umbral": 97,
                "stock": 36,
                "severidad": "PROXIMA",
            },
        )

    def test_12_cp_06_1b_sin_ventas_en_30_dias_no_hay_alerta_predictiva(self):
        c = self.crear("C-QUIETO", "Producto C", 2, stockSeguridad=5)
        self.recalcular()
        self.assertEqual(self.de(c), [])

    def test_13_cp_06_3_resumen_y_listado_ordenado_por_dias_de_cobertura(self):
        d = self.crear("D-CRIT", "Producto D", 35)
        self.vender(d, 30, 3)
        antes = len(mail.outbox)
        self.recalcular()
        res = self.resumen()
        self.assertIncluye(res, {"activas": 2, "criticas": 1, "pospuestas": 0})
        self.assertLess(ahora() - instante(res["calculadasEn"]), timedelta(seconds=60))
        lista = self.listar()
        self.assertEqual([a["producto"]["codigo"] for a in lista["items"]], ["D-CRIT", "B-ANUL"])
        self.assertIncluye(
            lista["items"][0], {"severidad": "CRITICA", "diasCobertura": 5, "cantidadSugerida": 32}
        )
        self.assertIsNone(lista["siguienteCursor"])
        # Paginación por cursor.
        p1 = self.listar("estado=ACTIVA&limit=1")
        self.assertEqual(p1["items"][0]["producto"]["codigo"], "D-CRIT")
        p2 = self.listar(f"estado=ACTIVA&limit=1&cursor={p1['siguienteCursor']}")
        self.assertEqual(p2["items"][0]["producto"]["codigo"], "B-ANUL")
        self.assertIsNone(p2["siguienteCursor"])
        # La alerta nueva de D se notificó (un correo más).
        self.assertEqual(len(mail.outbox), antes + 1)
        self.assertIn("D-CRIT", mail.outbox[-1].body)

    def test_14_cp_06_2e_la_lectura_recalcula_solo_si_el_ultimo_calculo_tiene_mas_de_una_hora(self):
        e = self.crear("E-DEMANDA", "Producto E", 8)
        self.vender(e, 6, 1)
        # Cálculo fresco: la lectura no recalcula y E todavía no figura.
        self.assertEqual(self.de(e), [])
        fresco = instante(self.resumen()["calculadasEn"])
        with tenant.como_sistema():
            Comercio.objects.filter(id=self.comercio_a).update(
                alertas_calculadas_en=ahora() - timedelta(hours=2)
            )
        self.assertEqual(len(self.de(e)), 1)
        nuevo = self.resumen()["calculadasEn"]
        self.assertGreaterEqual(instante(nuevo), fresco - timedelta(milliseconds=1))
        self.assertLess(ahora() - instante(nuevo), timedelta(seconds=60))
        # La segunda lectura inmediata no vuelve a calcular.
        self.assertEqual(self.resumen()["calculadasEn"], nuevo)

    def test_15_cp_06_6_plan_free_402_en_alertas_y_reposicion_null_en_el_panel(self):
        r = self.listar("estado=ACTIVA", self.libre, espera=402)
        self.assertEqual(r["code"], "PLAN_REQUERIDO")
        self.recalcular(self.libre, espera=402)
        panel = self.get("/dashboard", self.libre, espera=200).json()
        self.assertIsNone(panel["alertas"]["reposicion"])

    def test_16_cp_06_6b_roles_el_contador_consulta_no_gestiona_el_empleado_no_accede(self):
        lista = self.listar("estado=ACTIVA", self.contador)
        self.assertGreater(len(lista["items"]), 0)
        self.resumen(self.contador)
        self.accion(lista["items"][0]["id"], "ATENDER", self.contador, espera=403)
        self.recalcular(self.contador, espera=403)
        self.listar("estado=ACTIVA", self.empleada, espera=403)

    def test_17_cp_06_6c_aislamiento_b_no_ve_ni_toca_las_alertas_de_a(self):
        self.assertEqual(self.listar("estado=TODAS", self.beto)["items"], [])
        de_a = self.listar()["items"][0]
        self.accion(de_a["id"], "ATENDER", self.beto, espera=404)
        self.get(f"/alerts/{de_a['id']}", self.beto, espera=404)

    def test_18_cp_06_5e_confirmar_una_orden_de_compra_atiende_las_alertas_abiertas(self):
        # Dos productos críticos (velocidad 1, stock 1, lead time 7 por defecto), uno pospuesto.
        ids = []
        for codigo in ["OC-A", "OC-B"]:
            ids.append(self.crear(codigo, f"Producto {codigo}", 31))
            self.vender(ids[-1], 30, 3)
        self.recalcular()
        (alerta_a,) = self.de(ids[0], "estado=ACTIVA")
        (alerta_b,) = self.de(ids[1], "estado=ACTIVA")
        self.accion(alerta_b["id"], "POSPONER")
        proveedor = self.post("/suppliers", self.ana, {"nombre": "Proveedor OC"}, espera=201)
        items = [
            {"productoId": ids[0], "cantidad": 30, "alertaId": alerta_a["id"]},
            {"productoId": ids[1], "cantidad": 30},
        ]
        datos = {"proveedorId": proveedor.json()["id"], "items": items}
        orden = self.post("/purchase-orders", self.ana, datos, espera=201).json()
        self.post(f"/purchase-orders/{orden['id']}/confirm", self.ana, espera=200)
        atendidas = self.listar("estado=ATENDIDA")["items"]
        for id in ids:
            a = next(x for x in atendidas if x["producto"]["id"] == id)
            self.assertIncluye(a, {"estado": "ATENDIDA", "ordenCompraId": orden["id"]})
            self.assertTrue(a["atendidaEn"])
            self.assertIsNone(a["pospuestaHasta"])
        # Sin ingreso posterior, el recálculo no vuelve a abrir alertas para esos productos.
        self.recalcular()
        for id in ids:
            self.assertEqual([a["estado"] for a in self.de(id)], ["ATENDIDA"])

    def test_19_cp_06_7_carga_sintetica_5000_productos_y_50000_movimientos_en_menos_de_3_s(self):
        duenio = persona("duenio-perf")
        usuario = self.get("/me", duenio, espera=200).json()["usuario"]["id"]
        comercio = self.comercio(duenio, plan="PRO")
        productos = [
            Producto(
                id=uuid4(),
                comercio_id=comercio,
                codigo=f"PERF-{i}",
                codigo_normalizado=f"PERF-{i}",
                nombre=f"Producto de carga {i:04d}",
                precio_venta=121,
                alicuota_iva=21,
                costo_reposicion=70,
                stock_actual=2 if i % 3 == 0 else 100,
                stock_seguridad=1,
            )
            for i in range(5000)
        ]
        momento = ahora()
        movimientos = (
            Movimiento(
                comercio_id=comercio,
                producto_id=productos[n % len(productos)].id,
                usuario_id=usuario,
                tipo="VENTA",
                cantidad=1,
                efecto_stock=-1,
                stock_resultante=99,
                precio_unitario=121,
                fecha=momento - (n % 28) * DIA,
            )
            for n in range(50000)
        )
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos, batch_size=5000)
            Movimiento.todos.bulk_create(movimientos, batch_size=5000)

        primero = self.recalcular(duenio)  # calentamiento, como CP-04.3
        self.assertGreater(primero["creadas"], 1000)
        inicio = time.perf_counter()
        res = self.recalcular(duenio)
        ms = (time.perf_counter() - inicio) * 1000
        self.assertIncluye(
            res, {"creadas": 0, "actualizadas": primero["creadas"], "resueltas": 0}
        )
        self.assertLess(ms, 3000)
        self.assertEqual(self.resumen(duenio)["activas"], primero["creadas"])
