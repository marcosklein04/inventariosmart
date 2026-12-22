"""Órdenes de compra en modo copiloto (HU-07), envío por WhatsApp (HU-16) y recepción."""

import json
from datetime import datetime, timedelta, timezone
from unittest import mock
from urllib.parse import unquote
from uuid import uuid4

from django.core import mail
from django.test import Client

from inventario import correo, tenant
from inventario.models import Producto
from inventario.proveedores import whatsapp

from .base import Prueba, persona

TELEFONO = "011 15-2345-6789"
PROPIO = "Hola Marta, necesito 70 filtros FA-220 para el lunes."


def hace_dias(n):
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()


def mensaje_de(url):
    return unquote(url.split("?text=")[1])


def grupo_de(sugerencia, nombre):
    return next((g for g in sugerencia["grupos"] if g["proveedor"]["nombre"] == nombre), None)


def codigos(sugerencia):
    return [i["producto"]["codigo"] for g in sugerencia["grupos"] for i in g["items"]]


class OrdenesDeCompra(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto, cls.free = persona("duenio-a"), persona("duenio-b"), persona("free")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.id_a = cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto, plan="PRO")
        cls.comercio(cls.free)
        cls.prov, cls.prod = {}, {}

        # Proveedores (CP-07.1 / CP-07.1b): Norte lead 5, Sur lead 7 con email y contacto,
        # Oeste lead 5 y confiabilidad 5, Este lead 7 sin email.
        cls.prov["norte"] = cls.nuevo_proveedor({"nombre": "Norte", "leadTimeDias": 5})
        cls.prov["sur"] = cls.nuevo_proveedor(
            {"nombre": "Sur", "leadTimeDias": 7, "email": "compras@sur.test", "contacto": "Marta"}
        )
        cls.prov["oeste"] = cls.nuevo_proveedor(
            {"nombre": "Oeste", "leadTimeDias": 5, "confiabilidad": 5}
        )
        cls.prov["este"] = cls.nuevo_proveedor({"nombre": "Este", "leadTimeDias": 7})
        norte = cls.prov["norte"]

        # Productos en alerta CRITICA (velocidad 2 ó 1 por día, stock por debajo del punto).
        # FA-220: seguridad 4, 60 vendidas, stock 10 → velocidad 2, punto 14 (Norte), sugerido 64.
        cls.prod["FA-220"] = cls.insumo("FA-220", 10, 60, seguridad=4, principal=norte)
        # AM-1L: seguridad 2, 30 vendidas, stock 3 → velocidad 1, punto 7, sugerido 34.
        cls.prod["AM-1L"] = cls.insumo("AM-1L", 3, 30, seguridad=2, principal=norte)
        # BT-12: mismo costo en Norte y Oeste (mismo lead time): gana Oeste por confiabilidad.
        cls.prod["BT-12"] = cls.insumo("BT-12", 1, 30, principal=norte)
        # SP-1: sin precios cargados, principal Este → costo de reposición.
        cls.prod["SP-1"] = cls.insumo("SP-1", 1, 30, principal=cls.prov["este"])
        # NP-1: sin precios ni principal → "sin proveedor".
        cls.prod["NP-1"] = cls.insumo("NP-1", 1, 30)
        # PX-1: PROXIMA (stock 18, umbral 20, punto 14 con Norte) → sólo con severidad=TODAS.
        cls.prod["PX-1"] = cls.insumo("PX-1", 18, 60, seguridad=4, principal=norte)
        # PP-1 y AT-1: críticos, pero pospuesto y atendido → nunca se sugieren.
        cls.prod["PP-1"] = cls.insumo("PP-1", 1, 30, principal=norte)
        cls.prod["AT-1"] = cls.insumo("AT-1", 1, 30, principal=norte)

        cls.cargar_precio(norte, cls.prod["FA-220"], "2340.00")
        cls.cargar_precio(norte, cls.prod["AM-1L"], "900.00")
        cls.cargar_precio(cls.prov["sur"], cls.prod["FA-220"], "2000.00")
        cls.cargar_precio(norte, cls.prod["BT-12"], "2340.00")
        cls.cargar_precio(cls.prov["oeste"], cls.prod["BT-12"], "2340.00")
        cls.cargar_precio(norte, cls.prod["PX-1"], "500.00")
        cls.cargar_precio(norte, cls.prod["PP-1"], "100.00")
        cls.cargar_precio(norte, cls.prod["AT-1"], "100.00")

        cls.recalcular()
        for codigo, accion in [("PP-1", "POSPONER"), ("AT-1", "ATENDER")]:
            alerta = cls.alerta_de(cls.prod[codigo])
            cls.patch(f"/alerts/{alerta['id']}", cls.ana, {"accion": accion}, espera=200)

    # --- Datos ---

    @classmethod
    def nuevo_proveedor(cls, datos, quien=None):
        return cls.post("/suppliers", quien or cls.ana, datos, espera=201).json()["id"]

    @classmethod
    def insumo(cls, codigo, stock_final, vendidas, seguridad=0, principal=None, quien=None):
        """Producto con `vendidas` unidades en los últimos 30 días y stock final `stock_final`."""
        quien = quien or cls.ana
        id = cls.producto(
            quien, codigo, precioVenta=3900, costoReposicion=2100, alicuotaIva=21,
            stockInicial=stock_final + vendidas, stockSeguridad=seguridad,
        )
        if principal:
            cls.patch(f"/products/{id}", quien, {"proveedorPrincipalId": principal}, espera=200)
        tercio = vendidas // 3
        for cantidad, dias in [(tercio, 25), (tercio, 12), (vendidas - 2 * tercio, 2)]:
            if vendidas > 0:
                datos = {"tipo": "VENTA", "productoId": id, "cantidad": cantidad}
                cls.post("/movements", quien, {**datos, "fecha": hace_dias(dias)}, espera=201)
        return id

    @classmethod
    def cargar_precio(cls, proveedor_id, producto_id, costo):
        items = [{"productoId": producto_id, "costoNeto": costo}]
        cls.post(f"/suppliers/{proveedor_id}/prices", cls.ana, {"items": items}, espera=201)

    @classmethod
    def recalcular(cls):
        cls.post("/alerts/recalculate", cls.ana, espera=200)

    @classmethod
    def alerta_de(cls, producto_id, quien=None):
        items = cls.get("/alerts?estado=TODAS", quien or cls.ana, espera=200).json()["items"]
        return next((a for a in items if a["producto"]["id"] == producto_id), None)

    @classmethod
    def activas_de(cls, producto_id):
        items = cls.get("/alerts?estado=ACTIVA", cls.ana, espera=200).json()["items"]
        return [a for a in items if a["producto"]["id"] == producto_id]

    # --- Pedidos ---

    def sugerir(self, consulta="", quien=None, espera=200):
        ruta = f"/purchase-orders/suggest{consulta}"
        return self.get(ruta, quien or self.ana, espera=espera).json()

    def listar(self, consulta="", quien=None, espera=200):
        return self.get(f"/purchase-orders{consulta}", quien or self.ana, espera=espera).json()

    def obtener(self, id, quien=None, espera=200):
        return self.get(f"/purchase-orders/{id}", quien or self.ana, espera=espera).json()

    def crear(self, datos, quien=None, espera=201):
        return self.post("/purchase-orders", quien or self.ana, datos, espera=espera).json()

    def editar(self, id, datos, quien=None, espera=200):
        ruta = f"/purchase-orders/{id}"
        return self.patch(ruta, quien or self.ana, datos, espera=espera).json()

    def accion(self, id, nombre, quien=None, datos=None, espera=200):
        ruta = f"/purchase-orders/{id}/{nombre}"
        return self.post(ruta, quien or self.ana, datos, espera=espera).json()

    def confirmar(self, id, quien=None, datos=None, espera=200):
        return self.accion(id, "confirm", quien, datos, espera)

    def marcar_enviada(self, id, quien=None, espera=200):
        return self.accion(id, "mark-sent", quien, None, espera)

    def cancelar(self, id, quien=None, espera=200):
        return self.accion(id, "cancel", quien, None, espera)

    def recibir(self, id, datos, quien=None, espera=200):
        return self.accion(id, "receive", quien, datos, espera)

    def estado_de(self, id, nombre, datos=None):
        """El código de respuesta de una acción, sea cual sea (para los pedidos simultáneos)."""
        r = Client(raise_request_exception=False).post(
            f"/api/v1/purchase-orders/{id}/{nombre}",
            json.dumps(datos) if datos is not None else "",
            content_type="application/json",
            headers={"Authorization": f"Bearer {self.ana.token}"},
        )
        return r.status_code

    def borrador(self, proveedor_id, codigo="BT-12", cantidad=5):
        items = [{"productoId": self.prod[codigo], "cantidad": cantidad}]
        return self.crear({"proveedorId": proveedor_id, "items": items})

    def nombre_comercio(self):
        return self.get("/me", self.ana).json()["comercio"]["nombre"]

    # --- HU-07 ---

    def test_01_cp_07_1_la_sugerencia_agrupa_por_el_proveedor_mas_barato_y_no_crea_nada(self):
        s = self.sugerir()
        self.assertEqual(s["severidad"], "CRITICA")
        self.assertTrue(s["calculadasEn"])
        sur = grupo_de(s, "Sur")
        self.assertEqual(sur["proveedor"]["leadTimeDias"], 7)
        self.assertEqual(len(sur["items"]), 1)
        self.assertIncluye(
            sur["items"][0],
            {
                "producto": {"codigo": "FA-220"},
                "cantidad": 64,
                "costoUnitarioNeto": "2000.00",
                "subtotal": "128000.00",
                "motivoEleccion": "MENOR_COSTO",
            },
        )
        self.assertEqual(sur["totalNeto"], "128000.00")
        norte = grupo_de(s, "Norte")
        self.assertEqual([i["producto"]["codigo"] for i in norte["items"]], ["AM-1L"])
        self.assertIncluye(
            norte["items"][0],
            {
                "cantidad": 34,
                "costoUnitarioNeto": "900.00",
                "subtotal": "30600.00",
                "motivoEleccion": "MENOR_COSTO",
            },
        )
        self.assertEqual(norte["totalNeto"], "30600.00")
        # Los grupos vienen del mayor al menor total.
        self.assertEqual(s["grupos"][0]["proveedor"]["nombre"], "Sur")
        self.assertEqual(self.listar()["items"], [])

    def test_02_cp_07_1b_empate_por_confiabilidad_y_proveedor_principal_sin_precio(self):
        s = self.sugerir()
        oeste = grupo_de(s, "Oeste")
        self.assertEqual(len(oeste["items"]), 1)
        self.assertIncluye(
            oeste["items"][0],
            {
                "producto": {"codigo": "BT-12"},
                "costoUnitarioNeto": "2340.00",
                "motivoEleccion": "MAYOR_CONFIABILIDAD",
            },
        )
        self.assertNotIn("BT-12", [i["producto"]["codigo"] for i in grupo_de(s, "Norte")["items"]])
        self.assertIncluye(
            grupo_de(s, "Este")["items"][0],
            {
                "producto": {"codigo": "SP-1"},
                "cantidad": 36,
                "costoUnitarioNeto": "2100.00",
                "motivoEleccion": "PROVEEDOR_PRINCIPAL",
            },
        )

    def test_03_cp_07_1c_sin_proveedor_aparte_pospuestas_y_atendidas_no_se_sugieren(self):
        s = self.sugerir()
        self.assertEqual([x["producto"]["codigo"] for x in s["sinProveedor"]], ["NP-1"])
        self.assertFalse({"PX-1", "PP-1", "AT-1"} & set(codigos(s)))
        # PROXIMA sólo con TODAS.
        todas = self.sugerir("?severidad=TODAS")
        self.assertEqual(todas["severidad"], "TODAS")
        norte = [i["producto"]["codigo"] for i in grupo_de(todas, "Norte")["items"]]
        self.assertTrue({"AM-1L", "PX-1"} <= set(norte))
        self.assertFalse({"PP-1", "AT-1"} & set(codigos(todas)))
        self.sugerir("?severidad=ALTA", espera=400)

    def test_04_cp_07_2_crear_y_editar_un_borrador_numero_costo_vigente_y_total(self):
        alerta = self.alerta_de(self.prod["FA-220"])
        r = self.crear(
            {
                "proveedorId": self.prov["sur"],
                "items": [
                    {"productoId": self.prod["FA-220"], "cantidad": 64, "alertaId": alerta["id"]}
                ],
            }
        )
        type(self).orden = r["id"]
        self.assertIncluye(
            r,
            {
                "numero": "OC-0001",
                "estado": "BORRADOR",
                "proveedor": {"nombre": "Sur", "email": "compras@sur.test"},
                "totalNeto": "128000.00",
                "textoEditado": False,
                "motivoNoEnvio": None,
                "creadaPor": {"nombre": self.ana.nombre},
                "confirmadaPor": None,
                "confirmadaEn": None,
                "enviadaEn": None,
            },
        )
        self.assertIncluye(
            r["items"][0],
            {
                "producto": {"codigo": "FA-220"},
                "alertaId": alerta["id"],
                "cantidad": 64,
                "costoUnitarioNeto": "2000.00",
                "subtotal": "128000.00",
            },
        )

        e = self.editar(
            self.orden,
            {
                "items": [
                    {"productoId": self.prod["FA-220"], "cantidad": 70},
                    {"productoId": self.prod["AM-1L"], "cantidad": 10},
                ]
            },
        )
        self.assertEqual(len(e["items"]), 2)
        # Sur no tiene precio para AM-1L: costo de reposición del producto, que sigue la última
        # lista de su proveedor principal Norte (900, RN-08).
        self.assertCountEqual(
            [[i["producto"]["codigo"], i["costoUnitarioNeto"]] for i in e["items"]],
            [["FA-220", "2000.00"], ["AM-1L", "900.00"]],
        )
        self.assertEqual(e["totalNeto"], "149000.00")

    def test_05_cp_07_3_el_texto_se_redacta_con_los_datos_de_la_orden(self):
        o = self.obtener(self.orden)
        comercio = self.nombre_comercio()
        self.assertIn("Orden de compra OC-0001", o["asunto"])
        self.assertIn(comercio, o["asunto"])
        for parte in ["Marta", "FA-220", "70 unidades", "2.000,00", "149.000,00", "7 días"]:
            self.assertIn(parte, o["texto"])
        self.assertIn(comercio, o["texto"])
        self.assertIn(self.ana.email, o["texto"])
        self.assertFalse(o["textoEditado"])

    def test_06_cp_07_3b_el_texto_editado_a_mano_se_conserva_hasta_que_se_pide_regenerarlo(self):
        e1 = self.editar(self.orden, {"texto": PROPIO})
        self.assertIncluye(e1, {"texto": PROPIO, "textoEditado": True})
        e2 = self.editar(
            self.orden,
            {
                "items": [
                    {"productoId": self.prod["FA-220"], "cantidad": 75},
                    {"productoId": self.prod["AM-1L"], "cantidad": 10},
                ]
            },
        )
        self.assertIncluye(e2, {"texto": PROPIO, "textoEditado": True, "totalNeto": "159000.00"})
        e3 = self.editar(self.orden, {"regenerarTexto": True})
        self.assertFalse(e3["textoEditado"])
        self.assertIn("75 unidades", e3["texto"])
        self.assertIn("159.000,00", e3["texto"])

    def test_07_cp_07_2b_la_numeracion_es_por_comercio(self):
        prov_b = self.nuevo_proveedor({"nombre": "Proveedor B"}, self.beto)
        prod_b = self.insumo("B-1", 5, 0, quien=self.beto)
        de_b = self.crear(
            {"proveedorId": prov_b, "items": [{"productoId": prod_b, "cantidad": 1}]}, self.beto
        )
        self.assertEqual(de_b["numero"], "OC-0001")
        self.assertEqual(de_b["items"][0]["costoUnitarioNeto"], "2100.00")
        segunda = self.borrador(self.prov["este"], "SP-1", 36)
        self.assertEqual(segunda["numero"], "OC-0002")

    def test_08_cp_07_2c_datos_invalidos_y_datos_ajenos(self):
        sin_items = self.crear({"proveedorId": self.prov["sur"], "items": []}, espera=400)
        self.assertEqual(sin_items["code"], "VALIDACION")
        self.assertIn("items", sin_items["details"])
        cero = self.crear(
            {
                "proveedorId": self.prov["sur"],
                "items": [{"productoId": self.prod["FA-220"], "cantidad": 0}],
            },
            espera=400,
        )
        self.assertEqual(cero["code"], "VALIDACION")
        baja = self.nuevo_proveedor({"nombre": "Baja SA"})
        self.delete(f"/suppliers/{baja}", self.ana, espera=200)
        inactivo = self.crear(
            {"proveedorId": baja, "items": [{"productoId": self.prod["FA-220"], "cantidad": 1}]},
            espera=400,
        )
        self.assertIn("proveedorId", inactivo["details"])
        producto_baja = self.insumo("BJ-1", 0, 0)
        self.delete(f"/products/{producto_baja}", self.ana, espera=200)
        con_baja = self.crear(
            {
                "proveedorId": self.prov["sur"],
                "items": [{"productoId": producto_baja, "cantidad": 1}],
            },
            espera=400,
        )
        self.assertIn("items", con_baja["details"])
        # Proveedor y producto de otro comercio: 404.
        orden_b = self.listar("", self.beto)["items"][0]
        self.crear(
            {
                "proveedorId": orden_b["proveedor"]["id"],
                "items": [{"productoId": self.prod["FA-220"], "cantidad": 1}],
            },
            espera=404,
        )
        prod_b = self.obtener(orden_b["id"], self.beto)["items"][0]["producto"]["id"]
        self.crear(
            {"proveedorId": self.prov["sur"], "items": [{"productoId": prod_b, "cantidad": 1}]},
            espera=404,
        )

    def test_09_cp_07_4_y_07_4d_confirmar_envia_el_correo_atiende_las_alertas_y_no_se_reenvia(self):
        # Nada salió antes de confirmar.
        self.assertEqual(mail.outbox, [])
        r = self.confirmar(self.orden)
        self.assertIncluye(
            r,
            {
                "estado": "ENVIADA",
                "canal": "EMAIL",
                "whatsappUrl": None,
                "motivoNoEnvio": None,
                "confirmadaPor": {"nombre": self.ana.nombre},
                "enviadaA": "compras@sur.test",
            },
        )
        self.assertTrue(r["confirmadaEn"])
        self.assertTrue(r["enviadaEn"])
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["compras@sur.test"])
        self.assertEqual(correo.reply_to, [self.ana.email])
        self.assertEqual(correo.subject, r["asunto"])
        self.assertEqual(correo.body, r["texto"])
        self.assertIn("FA-220", correo.alternatives[0][0])
        for codigo in ["FA-220", "AM-1L"]:
            a = self.alerta_de(self.prod[codigo])
            self.assertIncluye(a, {"estado": "ATENDIDA", "ordenCompraId": self.orden})
            self.assertTrue(a["atendidaEn"])

        # Una orden enviada no se reenvía.
        self.assertEqual(self.confirmar(self.orden, espera=409)["code"], "CONFLICTO")
        self.assertEqual(len(mail.outbox), 1)

    def test_10_cp_07_2d_una_orden_confirmada_no_se_edita(self):
        self.editar(self.orden, {"notas": "x"}, espera=409)
        o = self.obtener(self.orden)
        self.assertEqual(o["estado"], "ENVIADA")
        self.assertIsNone(o["notas"])

    def test_11_cp_07_4b_sin_email_del_proveedor_queda_confirmada_con_sin_email(self):
        oc2 = next(o for o in self.listar("?estado=BORRADOR")["items"] if o["numero"] == "OC-0002")
        r = self.confirmar(oc2["id"])
        self.assertIncluye(
            r,
            {
                "estado": "CONFIRMADA",
                "canal": None,
                "whatsappUrl": None,
                "motivoNoEnvio": "SIN_EMAIL",
                "enviadaEn": None,
                "enviadaA": None,
            },
        )
        self.assertTrue(r["confirmadaEn"])
        self.assertEqual(mail.outbox, [])
        self.assertIncluye(
            self.alerta_de(self.prod["SP-1"]), {"estado": "ATENDIDA", "ordenCompraId": oc2["id"]}
        )

    def test_12_cp_07_4c_envio_rechazado_confirmada_con_envio_fallido_y_sin_error(self):
        fallo = self.nuevo_proveedor({"nombre": "Fallo SA", "email": "fallo@correo.test"})
        orden = self.borrador(fallo, "BT-12")
        with self.correo_rechazado("fallo@correo.test"):
            r = self.confirmar(orden["id"])
        self.assertIncluye(
            r, {"estado": "CONFIRMADA", "motivoNoEnvio": "ENVIO_FALLIDO", "enviadaEn": None}
        )

    def test_13_cp_07_5_y_07_5b_listado_por_estado_detalle_y_cancelacion_de_un_borrador(self):
        b1 = self.borrador(self.prov["norte"], "AM-1L", 1)
        b2 = self.crear(
            {
                "proveedorId": self.prov["norte"],
                "items": [{"productoId": self.prod["PX-1"], "cantidad": 2}],
                "notas": "Pedir con factura A",
            }
        )
        self.assertEqual(b2["notas"], "Pedir con factura A")

        todas = self.listar()
        self.assertEqual(
            [o["numero"] for o in todas["items"]],
            ["OC-0005", "OC-0004", "OC-0003", "OC-0002", "OC-0001"],
        )
        self.assertIncluye(
            todas["items"][4],
            {
                "numero": "OC-0001",
                "estado": "ENVIADA",
                "proveedor": {"nombre": "Sur"},
                "cantidadItems": 2,
                "totalNeto": "159000.00",
            },
        )
        borradores = self.listar("?estado=BORRADOR")["items"]
        self.assertCountEqual([o["id"] for o in borradores], [b1["id"], b2["id"]])
        self.assertEqual(len(self.listar("?estado=ENVIADA")["items"]), 1)
        self.assertEqual(len(self.listar("?estado=CONFIRMADA")["items"]), 2)

        # Paginación por cursor.
        p1 = self.listar("?limit=2")
        self.assertEqual(len(p1["items"]), 2)
        self.assertTrue(p1["siguienteCursor"])
        p2 = self.listar(f"?limit=2&cursor={p1['siguienteCursor']}")
        self.assertEqual(p2["items"][0]["numero"], "OC-0003")

        detalle = self.obtener(self.orden)
        self.assertEqual(len(detalle["items"]), 2)
        self.assertEqual(detalle["confirmadaPor"]["nombre"], self.ana.nombre)

        antes_alerta = self.alerta_de(self.prod["PX-1"])
        c = self.cancelar(b2["id"])
        self.assertEqual(c["estado"], "CANCELADA")
        self.assertTrue(c["canceladaEn"])
        self.assertEqual(self.listar("?estado=CANCELADA")["items"][0]["id"], b2["id"])
        self.assertEqual(self.alerta_de(self.prod["PX-1"])["estado"], antes_alerta["estado"])
        self.cancelar(b2["id"], espera=409)

    def test_14_cp_07_6_plan_free_402_en_todas_las_rutas(self):
        s = self.sugerir("", self.free, 402)
        self.assertEqual(s["code"], "PLAN_REQUERIDO")
        self.assertEqual(self.listar("", self.free, 402)["code"], "PLAN_REQUERIDO")
        self.crear({"proveedorId": self.prov["sur"], "items": []}, self.free, 402)

    def test_15_cp_07_6b_roles_contador_consulta_no_opera_empleado_no_accede(self):
        self.sugerir("", self.contador)
        self.listar("", self.contador)
        self.obtener(self.orden, self.contador)
        borrador = self.listar("?estado=BORRADOR")["items"][0]
        r = self.confirmar(borrador["id"], self.contador, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.editar(borrador["id"], {"notas": "x"}, self.contador, 403)
        self.crear({"proveedorId": self.prov["sur"], "items": []}, self.contador, 403)
        self.listar("", self.empleada, 403)
        self.sugerir("", self.empleada, 403)

    def test_16_cp_07_6c_aislamiento_b_no_ve_ni_opera_las_ordenes_de_a(self):
        de_b = self.listar("", self.beto)["items"]
        self.assertEqual([o["numero"] for o in de_b], ["OC-0001"])
        self.assertEqual(self.sugerir("", self.beto)["grupos"], [])
        self.obtener(self.orden, self.beto, 404)
        borrador = self.listar("?estado=BORRADOR")["items"][0]
        self.editar(borrador["id"], {"notas": "x"}, self.beto, 404)
        self.confirmar(borrador["id"], self.beto, espera=404)
        self.cancelar(borrador["id"], self.beto, 404)
        self.assertEqual(self.obtener(borrador["id"])["estado"], "BORRADOR")

    # --- HU-16: envío por WhatsApp ---

    def test_17_cp_16_2_confirmar_por_whatsapp_deja_el_enlace_con_el_mensaje_y_no_envia_correo(
        self,
    ):
        cls = type(self)
        cls.whats = self.nuevo_proveedor(
            {"nombre": "Whats SA", "contacto": "Marta", "telefono": TELEFONO, "leadTimeDias": 4}
        )
        cls.prod["WA-1"] = self.insumo("WA-1", 2, 30)
        self.recalcular()
        self.assertIncluye(self.alerta_de(self.prod["WA-1"]), {"estado": "ACTIVA"})
        b = self.borrador(self.whats, "WA-1", 40)
        cls.orden_wa = b["id"]
        self.assertIncluye(
            b,
            {
                "estado": "BORRADOR",
                "canal": None,
                "whatsappUrl": None,
                "proveedor": {
                    "telefono": TELEFONO,
                    "whatsapp": "5491123456789",
                    "canal": "WHATSAPP",
                },
            },
        )
        self.assertIsNone(self.obtener(self.orden_wa)["whatsappUrl"])

        antes = len(mail.outbox)
        r = self.confirmar(self.orden_wa)
        self.assertIncluye(
            r,
            {
                "estado": "CONFIRMADA",
                "canal": "WHATSAPP",
                "motivoNoEnvio": None,
                "enviadaEn": None,
                "enviadaA": None,
                "confirmadaPor": {"nombre": self.ana.nombre},
            },
        )
        cls.url_wa = r["whatsappUrl"]
        self.assertTrue(self.url_wa.startswith("https://wa.me/5491123456789?text="))
        mensaje = mensaje_de(self.url_wa)
        self.assertEqual(mensaje, f"{r['asunto']}\n\n{r['texto']}")
        for parte in [r["numero"], self.nombre_comercio(), "Marta", "WA-1", "40 unidades"]:
            self.assertIn(parte, mensaje)
        self.assertEqual(len(mail.outbox), antes)
        self.assertIncluye(
            self.alerta_de(self.prod["WA-1"]),
            {"estado": "ATENDIDA", "ordenCompraId": self.orden_wa},
        )
        # No se confirma dos veces.
        self.confirmar(self.orden_wa, espera=409)

    def test_18_cp_16_3d_el_contador_la_empleada_y_otro_comercio_no_pueden_marcarla(self):
        r = self.marcar_enviada(self.orden_wa, self.contador, 403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        r = self.marcar_enviada(self.orden_wa, self.empleada, 403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        r = self.marcar_enviada(self.orden_wa, self.beto, 404)
        self.assertEqual(r["code"], "NO_ENCONTRADO")
        r = self.marcar_enviada(self.orden_wa, self.free, 402)
        self.assertEqual(r["code"], "PLAN_REQUERIDO")
        # El contador consulta y ve el enlace, porque la orden ya está confirmada.
        visto = self.obtener(self.orden_wa, self.contador)
        self.assertIncluye(visto, {"estado": "CONFIRMADA", "whatsappUrl": self.url_wa})

    def test_19_cp_16_3_marcar_como_enviada_por_whatsapp(self):
        self.assertEqual(self.obtener(self.orden_wa)["whatsappUrl"], self.url_wa)
        r = self.marcar_enviada(self.orden_wa)
        self.assertIncluye(
            r,
            {
                "estado": "ENVIADA",
                "canal": "WHATSAPP",
                "enviadaA": TELEFONO,
                "motivoNoEnvio": None,
                "whatsappUrl": None,
            },
        )
        self.assertTrue(r["enviadaEn"])
        fila = next(o for o in self.listar("?estado=ENVIADA")["items"] if o["id"] == self.orden_wa)
        self.assertIncluye(fila, {"estado": "ENVIADA", "canal": "WHATSAPP"})

    def test_20_cp_16_2b_el_duenio_elige_whatsapp_aunque_el_proveedor_tenga_correo(self):
        doble = self.nuevo_proveedor(
            {
                "nombre": "Doble canal",
                "email": "compras@doble.test",
                "telefono": "+54 9 351 234-5678",
            }
        )
        b = self.borrador(doble)
        self.assertIncluye(b["proveedor"], {"canal": "EMAIL", "whatsapp": "5493512345678"})
        r = self.confirmar(b["id"], datos={"canal": "WHATSAPP"})
        self.assertIncluye(r, {"estado": "CONFIRMADA", "canal": "WHATSAPP"})
        self.assertTrue(r["whatsappUrl"].startswith("https://wa.me/5493512345678?text="))
        self.assertEqual(mail.outbox, [])
        # Y al revés: el canal preferido es WhatsApp y el dueño elige el correo.
        self.patch(f"/suppliers/{doble}", self.ana, {"canalPreferido": "WHATSAPP"}, espera=200)
        c = self.borrador(doble)
        self.assertEqual(c["proveedor"]["canal"], "WHATSAPP")
        por_correo = self.confirmar(c["id"], datos={"canal": "EMAIL"})
        self.assertIncluye(
            por_correo,
            {
                "estado": "ENVIADA",
                "canal": "EMAIL",
                "enviadaA": "compras@doble.test",
                "whatsappUrl": None,
            },
        )
        self.assertEqual(len(mail.outbox), 1)

    def test_21_cp_16_2c_un_canal_sin_datos_se_rechaza_y_la_orden_sigue_en_borrador(self):
        type(self).prod["WA-2"] = self.insumo("WA-2", 2, 30)
        self.recalcular()
        b = self.borrador(self.prov["sur"], "WA-2", 10)
        r = self.confirmar(b["id"], datos={"canal": "WHATSAPP"}, espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertRegex(r["details"]["canal"], "código de área")
        sin_email = self.borrador(self.whats, "WA-2", 10)
        e = self.confirmar(sin_email["id"], datos={"canal": "EMAIL"}, espera=400)
        self.assertRegex(e["details"]["canal"], "email")
        invalido = self.confirmar(b["id"], datos={"canal": "OTRO"}, espera=400)
        self.assertIn("canal", invalido["details"])
        for id in [b["id"], sin_email["id"]]:
            self.assertIncluye(
                self.obtener(id), {"estado": "BORRADOR", "canal": None, "confirmadaEn": None}
            )
        self.assertIncluye(self.alerta_de(self.prod["WA-2"]), {"estado": "ACTIVA"})
        self.cancelar(b["id"])
        self.cancelar(sin_email["id"])

    def test_22_cp_16_3b_marcar_como_enviada_una_orden_sin_canal(self):
        b = self.borrador(self.prov["este"])
        c = self.confirmar(b["id"])
        self.assertIncluye(c, {"estado": "CONFIRMADA", "motivoNoEnvio": "SIN_EMAIL"})
        r = self.marcar_enviada(b["id"])
        self.assertIncluye(
            r,
            {
                "estado": "ENVIADA",
                "canal": "OTRO",
                "motivoNoEnvio": None,
                "enviadaA": None,
                "whatsappUrl": None,
            },
        )
        self.assertTrue(r["enviadaEn"])

    def test_23_cp_16_3c_solo_se_marcan_las_confirmadas(self):
        b = self.borrador(self.whats)
        self.assertEqual(self.marcar_enviada(b["id"], espera=409)["code"], "CONFLICTO")
        self.marcar_enviada(self.orden_wa, espera=409)
        self.cancelar(b["id"])
        self.marcar_enviada(b["id"], espera=409)
        self.assertEqual(self.obtener(b["id"])["estado"], "CANCELADA")
        self.assertIncluye(self.obtener(self.orden_wa), {"estado": "ENVIADA", "enviadaA": TELEFONO})

    def test_24_cp_16_4_el_mensaje_lleva_el_texto_que_edito_el_duenio(self):
        b = self.borrador(self.whats)
        self.editar(b["id"], {"texto": PROPIO})
        r = self.confirmar(b["id"])
        self.assertEqual(mensaje_de(r["whatsappUrl"]), f"{r['asunto']}\n\n{PROPIO}")
        self.assertNotIn("unidades", mensaje_de(r["whatsappUrl"]))

    def test_25_cp_16_4b_un_mensaje_largo_se_recorta_sin_cortar_lineas(self):
        productos = [
            Producto(
                comercio_id=self.id_a,
                codigo=f"LARGO-{i:03d}",
                codigo_normalizado=f"LARGO-{i:03d}",
                nombre=f"Producto de la orden larga {i}",
                precio_venta=1210,
                alicuota_iva=21,
                costo_reposicion=700,
                stock_actual=1,
                stock_seguridad=0,
            )
            for i in range(150)
        ]
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos)
        b = self.crear(
            {
                "proveedorId": self.whats,
                "items": [{"productoId": str(p.id), "cantidad": 12} for p in productos],
            }
        )
        self.assertEqual(len(b["items"]), 150)
        self.assertGreater(len(b["texto"]), whatsapp.MENSAJE_MAX)
        r = self.confirmar(b["id"])
        mensaje = mensaje_de(r["whatsappUrl"])
        self.assertLessEqual(len(mensaje), whatsapp.MENSAJE_MAX)
        self.assertTrue(mensaje.endswith(whatsapp.NOTA_RECORTADO))
        cuerpo = mensaje[: -len(whatsapp.NOTA_RECORTADO)].split("\n")
        self.assertEqual(cuerpo[0], r["asunto"])
        self.assertIn(cuerpo[-1], r["texto"].split("\n"))
        # El texto completo sigue en la orden.
        self.assertIn("LARGO-149", r["texto"])

    # --- Recepción y cancelación después de confirmar ---

    def confirmada(self, items):
        o = self.crear({"proveedorId": self.prov["norte"], "items": items})
        return self.confirmar(o["id"])

    def ver_producto(self, id):
        return self.get(f"/products/{id}", self.ana, espera=200).json()

    def test_26_cp_07_7_y_07_7b_entrega_parcial_sin_duplicar_y_despues_el_resto(self):
        cls = type(self)
        cls.rx_a = self.insumo("RX-A", 1, 30, principal=self.prov["norte"])
        cls.rx_b = self.insumo("RX-B", 1, 30, principal=self.prov["norte"])
        a, b = self.rx_a, self.rx_b
        self.cargar_precio(self.prov["norte"], a, "750.00")
        with tenant.como_sistema():
            Producto.todos.filter(id=a).update(costo_reposicion=100)
        self.recalcular()

        o = self.confirmada([{"productoId": a, "cantidad": 10}, {"productoId": b, "cantidad": 5}])
        entrega = {
            "actualizadoEn": o["actualizadoEn"],
            "items": [{"productoId": a, "cantidad": 4}],
            "actualizarCostos": True,
        }
        # Doble clic: la segunda ve que la orden ya cambió.
        dos = self.a_la_vez(
            lambda: self.estado_de(o["id"], "receive", entrega),
            lambda: self.estado_de(o["id"], "receive", entrega),
        )
        self.assertEqual(sorted(dos), [200, 409])
        parcial = self.obtener(o["id"])
        self.assertEqual(parcial["estado"], "CONFIRMADA")

        def recibidas(orden):
            return {i["producto"]["id"]: i["cantidadRecibida"] for i in orden["items"]}

        self.assertEqual(recibidas(parcial), {a: 4, b: 0})
        self.assertIncluye(self.ver_producto(a), {"stockActual": 5, "costoReposicion": "750.00"})

        movs = self.get(f"/movements?productoId={a}&tipo=INGRESO&limit=1", self.ana).json()
        self.assertIncluye(
            movs["items"][0],
            {"cantidad": 4, "motivo": "COMPRA", "observacion": f"Recepción de {o['numero']}"},
        )

        self.cancelar(o["id"], espera=409)
        final = self.recibir(
            o["id"],
            {
                "actualizadoEn": parcial["actualizadoEn"],
                "items": [{"productoId": a, "cantidad": 6}, {"productoId": b, "cantidad": 7}],
            },
        )
        self.assertEqual(final["estado"], "RECIBIDA")
        self.assertTrue(final["recibidaEn"])
        self.assertEqual(recibidas(final), {a: 10, b: 7})
        self.assertEqual(self.ver_producto(b)["stockActual"], 8)
        self.recibir(o["id"], {**entrega, "actualizadoEn": final["actualizadoEn"]}, espera=409)

    def test_27_cp_07_7c_lo_que_falta_no_llega_se_cierra_y_el_producto_vuelve_a_alertar(self):
        c = self.insumo("RX-C", 1, 30)
        self.recalcular()
        o = self.confirmada([{"productoId": c, "cantidad": 40}])
        self.assertEqual(len(self.activas_de(c)), 0)
        cierre = {"actualizadoEn": o["actualizadoEn"], "items": [], "cerrar": True}
        r = self.recibir(o["id"], cierre)
        self.assertEqual(r["estado"], "RECIBIDA")
        self.assertEqual(self.ver_producto(c)["stockActual"], 1)
        self.assertEqual(len(self.activas_de(c)), 1)

    def test_28_cp_07_7d_datos_invalidos_y_permisos(self):
        a, b = self.rx_a, self.rx_b
        o = self.confirmada([{"productoId": a, "cantidad": 3}])
        base = {"actualizadoEn": o["actualizadoEn"]}
        self.recibir(o["id"], {**base, "items": []}, espera=400)
        self.recibir(o["id"], {**base, "items": [{"productoId": a, "cantidad": -1}]}, espera=400)
        self.recibir(o["id"], {**base, "items": [{"productoId": b, "cantidad": 1}]}, espera=400)
        uno = {**base, "items": [{"productoId": a, "cantidad": 1}]}
        self.recibir(o["id"], uno, self.contador, 403)
        self.recibir(o["id"], uno, self.empleada, 403)
        self.recibir(o["id"], uno, self.beto, 404)
        self.assertEqual(self.obtener(o["id"])["items"][0]["cantidadRecibida"], 0)

    def test_29_cp_07_7e_cancelar_una_orden_ya_confirmada_reabre_las_alertas(self):
        d = self.insumo("RX-D", 1, 30)
        self.recalcular()
        o = self.confirmada([{"productoId": d, "cantidad": 40}])
        self.assertEqual(self.cancelar(o["id"])["estado"], "CANCELADA")
        self.assertEqual(len(self.activas_de(d)), 1)

    def test_30_cp_07_7f_confirmar_y_cancelar_a_la_vez_nunca_deja_una_orden_cancelada_como_enviada(
        self,
    ):
        o = self.crear(
            {"proveedorId": self.prov["sur"], "items": [{"productoId": self.rx_a, "cantidad": 1}]}
        )
        self.a_la_vez(
            lambda: self.estado_de(o["id"], "confirm"), lambda: self.estado_de(o["id"], "cancel")
        )
        final = self.obtener(o["id"])
        self.assertEqual(final["estado"], "CANCELADA")
        self.assertTrue(final["canceladaEn"])

    def test_31_pasado_el_cupo_de_correos_la_orden_sigue_en_borrador(self):
        o = self.crear(
            {"proveedorId": self.prov["sur"], "items": [{"productoId": self.rx_a, "cantidad": 1}]}
        )
        with mock.patch.object(correo, "LIMITE_DIARIO", 0):
            r = self.confirmar(o["id"], espera=429)
        self.assertEqual(r["code"], "LIMITE_ALCANZADO")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.obtener(o["id"])["estado"], "BORRADOR")
