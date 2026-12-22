"""Gestión del plan de suscripción (HU-14)."""

from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock

from django.test import override_settings

from inventario import pagos, tenant
from inventario.models import CambioPlan, Producto
from inventario.planes import FUNCIONALIDADES

from .base import Prueba, persona

# Una ruta de consulta por funcionalidad, para comprobar que el catálogo dice lo mismo que los
# bloqueos reales (CP-14.3). None: la funcionalidad no tiene una consulta sin parámetros.
RUTA = {
    "inventario": "/products",
    "panel": "/dashboard",
    "gastos": "/expenses",
    "proveedores": "/suppliers",
    "importacion": None,
    "alertas": "/alerts",
    "quiebres": "/stockouts",
    "stockParado": "/dead-stock",
    "ordenes": "/purchase-orders",
    "reportes": "/reports/weekly",
    "inflacion": "/insights/inflation",
    "remarcacion": "/repricing/batches",
    "comparador": "/supplier-comparison",
    "asistente": "/assistant/conversations",
    "tiendaNube": "/integrations",
}
RESPUESTA_MODELO = {
    "model": "modelo-de-prueba",
    "content": [{"type": "text", "text": "Respuesta de prueba."}],
    "stop_reason": "end_turn",
    "usage": {"input_tokens": 100, "output_tokens": 20},
}


@override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token")
class Planes(Prueba):
    @classmethod
    def preparar(cls):
        cls.a, cls.b, cls.c = persona("duenio-a"), persona("duenio-b"), persona("duenio-c")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercios, cls.usuarios = {}, {}
        for clave, quien in [("a", cls.a), ("b", cls.b), ("c", cls.c)]:
            me = cls.get("/me", quien, espera=200).json()
            cls.comercios[clave], cls.usuarios[clave] = me["comercio"]["id"], me["usuario"]["id"]

    def plan(self, quien=None):
        return self.get("/plan", quien or self.a, espera=200).json()

    def cambiar(self, a, quien=None, espera=200):
        """Los planes pagos se suben pagando: acá, el aviso de Mercado Pago simulado (test_pagos)."""
        quien = quien or self.a
        if a in ("PRO", "PREMIUM") and espera == 200:
            me = self.get("/me", quien).json()
            ref = f"{me['comercio']['id']}:{a}:{me['usuario']['id']}"
            respuesta = mock.Mock(status_code=200, json=lambda: {})
            with mock.patch("inventario.pagos.requests.request", return_value=respuesta):
                pagos.aplicar({"id": f"sus-{a}-{ref}"[:64], "status": "authorized", "external_reference": ref})
            return self.plan(quien)
        with mock.patch("inventario.pagos.requests.request", return_value=mock.Mock(status_code=200, json=lambda: {})):
            return self.post("/plan/change", quien, {"plan": a}, espera=espera).json()

    def historial(self, consulta="", quien=None, espera=200):
        return self.get(f"/plan/history{consulta}", quien or self.b, espera=espera).json()

    def consultar(self, ruta, espera=200, quien=None):
        return self.get(ruta, quien or self.a, espera=espera).json()

    def cambios_de(self, clave):
        with tenant.como_sistema():
            return CambioPlan.todos.filter(comercio_id=self.comercios[clave]).count()

    def cargar_productos(self, clave, cantidad, prefijo):
        """Cargados directo en la base: los límites se prueban con la API en el borde."""
        with tenant.como_sistema():
            Producto.todos.bulk_create(
                Producto(
                    comercio_id=self.comercios[clave],
                    codigo=f"{prefijo}-{i}",
                    codigo_normalizado=f"{prefijo}-{i}",
                    nombre=f"Producto {prefijo} {i}",
                    precio_venta=1000,
                    alicuota_iva=21,
                    costo_reposicion=600,
                    stock_actual=5,
                    stock_seguridad=1,
                )
                for i in range(cantidad)
            )

    def test_01_cp_14_1_el_comercio_nace_en_free_y_sin_cambios_registrados(self):
        r = self.plan()
        self.assertIncluye(
            r,
            {
                "plan": "FREE",
                "limites": {"productos": 50, "usuarios": 1},
                "uso": {"productos": 0, "usuarios": 1},
            },
        )
        self.assertEqual(
            [f["clave"] for f in r["funcionalidades"]], [f[0] for f in FUNCIONALIDADES]
        )
        self.assertEqual(self.historial(), {"items": [], "siguienteCursor": None})
        self.get("/plan", espera=401)

    def test_02_cp_14_3_el_catalogo_coincide_con_los_bloqueos_reales(self):
        detalle = self.plan()
        # Toda funcionalidad paga tiene una ruta para comprobarla.
        for clave, _, _, minimo in FUNCIONALIDADES:
            if minimo != "FREE":
                self.assertIsNotNone(RUTA[clave], clave)
        for f in detalle["funcionalidades"]:
            ruta = RUTA[f["clave"]]
            if ruta is None:
                continue
            if f["incluida"]:
                self.consultar(ruta)
            else:
                r = self.consultar(ruta, espera=402)
                self.assertEqual(r["code"], "PLAN_REQUERIDO", f["clave"])
                self.assertEqual(r["details"]["planMinimo"], f["planMinimo"], f["clave"])
        self.assertEqual(sum(not f["incluida"] for f in detalle["funcionalidades"]), 10)

    def test_03_cp_14_2b_y_14_4_el_plan_free_en_el_limite(self):
        self.cargar_productos("c", 50, "LIM")
        self.assertIncluye(
            self.plan(self.c),
            {
                "plan": "FREE",
                "limites": {"productos": 50, "usuarios": 1},
                "uso": {"productos": 50, "usuarios": 1},
            },
        )
        producto = {
            "codigo": "UNO-MAS",
            "nombre": "Uno más",
            "precioVenta": 1000,
            "costoReposicion": 600,
            "alicuotaIva": 21,
            "stockInicial": 0,
        }
        r = self.post("/products", self.c, producto, espera=402).json()
        self.assertIncluye(r, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})
        invitacion = {"email": persona("sobra").email, "rol": "EMPLEADO"}
        r = self.post("/users", self.c, invitacion, espera=402).json()
        self.assertEqual(r["details"]["planMinimo"], "PRO")
        self.assertEqual(self.plan(self.c)["uso"], {"productos": 50, "usuarios": 1})

    def test_04_cp_14_5_subir_de_plan_habilita_de_inmediato_con_la_misma_sesion(self):
        self.consultar("/alerts", espera=402)
        r = self.cambiar("PRO")
        self.assertIncluye(r, {"plan": "PRO", "limites": {"productos": None, "usuarios": None}})
        sin_incluir = [f["clave"] for f in r["funcionalidades"] if not f["incluida"]]
        self.assertEqual(sin_incluir, ["comparador", "asistente"])
        self.consultar("/alerts")
        comparador = self.consultar("/supplier-comparison", espera=402)
        self.assertEqual(comparador["details"]["planMinimo"], "PREMIUM")
        self.assertEqual(self.get("/me", self.a, espera=200).json()["plan"], "PRO")

    def test_05_cp_14_2_y_14_2c_plan_pro_con_su_uso_visible_para_todos_los_roles(self):
        self.cargar_productos("a", 12, "PRO")
        for quien, rol in [(self.empleada, "EMPLEADO"), (self.contador, "CONTADOR")]:
            invitado = self.post("/users", self.a, {"email": quien.email, "rol": rol}, espera=201)
            self.usuarios[rol] = invitado.json()["id"]
        # Los invitados cuentan aunque todavía no hayan ingresado.
        self.assertIncluye(
            self.plan(),
            {
                "plan": "PRO",
                "limites": {"productos": None, "usuarios": None},
                "uso": {"productos": 12, "usuarios": 3},
            },
        )
        quiebres = next(f for f in self.plan()["funcionalidades"] if f["clave"] == "quiebres")
        self.assertIncluye(quiebres, {"incluida": True, "planMinimo": "PRO"})
        for quien in [self.empleada, self.contador]:
            self.get("/me", quien, espera=200)
            r = self.plan(quien)
            self.assertEqual(r["plan"], "PRO")
            self.assertEqual(len(r["funcionalidades"]), len(FUNCIONALIDADES))

    def test_06_cp_14_5d_pedidos_invalidos_y_permisos_el_plan_no_cambia(self):
        antes = self.cambios_de("a")
        mismo = self.post("/plan/checkout", self.a, {"plan": "PRO"}, espera=409).json()
        self.assertIncluye(
            mismo,
            {
                "code": "CONFLICTO",
                "message": "Ya pagás el plan Pro.",
                "details": {"motivo": "MISMO_PLAN", "excesos": []},
            },
        )
        gratis = self.cambiar("PREMIUM", espera=409)
        self.assertEqual(gratis["details"]["motivo"], "REQUIERE_PAGO")
        for invalido in ["GOLD", "pro", "", None]:
            r = self.cambiar(invalido, espera=400)
            self.assertEqual(r["code"], "VALIDACION")
            self.assertIn("plan", r["details"])
        self.post("/plan/change", self.a, {}, espera=400)
        for quien in [self.empleada, self.contador]:
            self.assertEqual(self.cambiar("PREMIUM", quien, espera=403)["code"], "SIN_PERMISO")
            self.assertEqual(self.historial("", quien, espera=403)["code"], "SIN_PERMISO")
        self.post("/plan/change", datos={"plan": "PREMIUM"}, espera=401)

        self.assertEqual(self.plan()["plan"], "PRO")
        self.assertEqual(self.cambios_de("a"), antes)

    def test_07_cp_14_5c_bajar_a_free_por_encima_de_los_limites_informa_cuanto_sobra(self):
        self.cargar_productos("a", 48, "MAS")
        antes = self.cambios_de("a")

        r = self.cambiar("FREE", espera=409)
        self.assertIncluye(
            r,
            {
                "code": "CONFLICTO",
                "details": {
                    "motivo": "SUPERA_LIMITES",
                    "excesos": [
                        {"recurso": "productos", "cantidad": 60, "limite": 50},
                        {"recurso": "usuarios", "cantidad": 3, "limite": 1},
                    ],
                },
            },
        )
        self.assertEqual(
            r["message"],
            "No se puede pasar al plan Free: tenés 60 productos activos y el plan admite 50; "
            "tenés 3 usuarios activos y el plan admite 1. "
            "Dá de baja lo que sobra y volvé a intentar.",
        )
        self.assertEqual(self.plan()["plan"], "PRO")
        self.assertEqual(self.cambios_de("a"), antes)

        # Con los usuarios en regla todavía sobran productos.
        for rol in ["EMPLEADO", "CONTADOR"]:
            self.patch(f"/users/{self.usuarios[rol]}", self.a, {"activo": False}, espera=200)
        solo_productos = self.cambiar("FREE", espera=409)
        self.assertEqual(
            solo_productos["details"]["excesos"],
            [{"recurso": "productos", "cantidad": 60, "limite": 50}],
        )

        # Dar de baja no borra: los productos quedan inactivos.
        with tenant.como_sistema():
            Producto.todos.filter(
                comercio_id=self.comercios["a"],
                codigo_normalizado__in=[f"MAS-{i}" for i in range(10)],
            ).update(activo=False)
        ok = self.cambiar("FREE")
        self.assertIncluye(
            ok,
            {
                "plan": "FREE",
                "limites": {"productos": 50, "usuarios": 1},
                "uso": {"productos": 50, "usuarios": 1},
            },
        )
        self.assertEqual(self.cambios_de("a"), antes + 1)
        self.consultar("/alerts", espera=402)

    def test_08_cp_14_5b_bajar_de_plan_restringe_de_inmediato_y_conserva_los_datos(self):
        modelo = mock.patch.multiple(
            "inventario.asistente.modelo",
            disponible=lambda: True,
            responder=lambda *_: RESPUESTA_MODELO,
        )
        self.cambiar("PREMIUM")
        productos = self.consultar("/products?limit=1")
        proveedor = self.post(
            "/suppliers", self.a, {"nombre": "Distribuidora Norte", "email": "ventas@norte.test"}
        ).json()
        orden = self.post(
            "/purchase-orders",
            self.a,
            {
                "proveedorId": proveedor["id"],
                "items": [{"productoId": productos["items"][0]["id"], "cantidad": 5}],
            },
            espera=201,
        ).json()
        with modelo:
            conversacion = self.post(
                "/assistant/messages", self.a, {"mensaje": "¿Qué tengo que reponer?"}, espera=201
            ).json()
        asistente = f"/assistant/conversations/{conversacion['conversacionId']}"

        self.assertEqual(self.cambiar("FREE")["plan"], "FREE")
        for ruta in [f"/purchase-orders/{orden['id']}", "/purchase-orders", asistente]:
            self.assertEqual(self.consultar(ruta, espera=402)["code"], "PLAN_REQUERIDO")
        with modelo:
            hola = {"mensaje": "hola"}
            sin_asistente = self.post("/assistant/messages", self.a, hola, espera=402).json()
        self.assertEqual(sin_asistente["details"]["planMinimo"], "PREMIUM")
        # Lo que es de FREE sigue funcionando.
        self.consultar("/products")
        self.consultar("/suppliers")

        self.cambiar("PREMIUM")
        despues = self.consultar(f"/purchase-orders/{orden['id']}")
        self.assertIncluye(despues, {"numero": orden["numero"], "estado": "BORRADOR"})
        self.assertEqual(len(self.consultar(asistente)["mensajes"]), 2)

    def test_09_cp_14_5e_historial_con_quien_y_cuando_del_mas_reciente_al_mas_antiguo(self):
        self.cambiar("PRO", self.b)
        self.cambiar("PREMIUM", self.b)

        r = self.historial()
        self.assertEqual(
            [[c["planAnterior"], c["planNuevo"]] for c in r["items"]],
            [["PRO", "PREMIUM"], ["FREE", "PRO"]],
        )
        ahora = datetime.now(timezone.utc)
        for c in r["items"]:
            self.assertEqual(c["usuario"], {"id": self.usuarios["b"], "nombre": self.b.nombre})
            creado = datetime.fromisoformat(c["creadoEn"].replace("Z", "+00:00"))
            self.assertLess((ahora - creado).total_seconds(), 120)
        self.assertIsNone(r["siguienteCursor"])

        primera = self.historial("?limit=1")
        self.assertEqual([c["planNuevo"] for c in primera["items"]], ["PREMIUM"])
        cursor = primera["siguienteCursor"]
        segunda = self.historial(f"?limit=1&cursor={cursor}")
        self.assertEqual([c["planNuevo"] for c in segunda["items"]], ["PRO"])
        self.assertIsNone(segunda["siguienteCursor"])
        self.historial("?cursor=xx", espera=400)

    def test_10_cp_14_5f_el_cambio_de_un_comercio_no_toca_a_otro(self):
        de_a = self.historial(quien=self.a)
        self.assertEqual(
            [[c["planAnterior"], c["planNuevo"]] for c in de_a["items"]],
            [
                ["FREE", "PREMIUM"],
                ["PREMIUM", "FREE"],
                ["FREE", "PREMIUM"],
                ["PRO", "FREE"],
                ["FREE", "PRO"],
            ],
        )
        self.assertTrue(all(c["usuario"]["id"] == self.usuarios["a"] for c in de_a["items"]))
        self.assertEqual(self.plan()["plan"], "PREMIUM")
        self.assertEqual(self.plan(self.b)["plan"], "PREMIUM")
        # C nunca cambió de plan.
        self.assertEqual(self.plan(self.c)["plan"], "FREE")
        self.assertEqual(self.historial(quien=self.c)["items"], [])
