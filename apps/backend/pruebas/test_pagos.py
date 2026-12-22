"""Cobro de los planes con Mercado Pago (pagos.py). Mercado Pago está simulado."""

import hashlib
import hmac
from datetime import timedelta
from unittest import mock

from django.test import override_settings

from inventario import tenant
from inventario.campos import ahora
from inventario.models import CambioPlan, Comercio

from .base import Prueba, persona

SECRETO = "clave-de-prueba"
CONFIG = {"MERCADOPAGO_ACCESS_TOKEN": "TEST-token", "MERCADOPAGO_WEBHOOK_SECRET": SECRETO}


class MercadoPago:
    """Guarda lo que le piden y responde la suscripción que se le cargue."""

    def __init__(self):
        self.pedidos, self.suscripcion = [], {}

    def __call__(self, metodo, url, **opciones):
        self.pedidos.append((metodo, url, opciones.get("json")))
        cuerpo = {"init_point": "https://mp.test/pagar"} if metodo == "POST" else self.suscripcion
        return mock.Mock(status_code=200, json=lambda: cuerpo, text="")


def firmar(dato_id, ts="1700000000", request_id="req-1"):
    manifiesto = f"id:{dato_id};request-id:{request_id};ts:{ts};"
    v1 = hmac.new(SECRETO.encode(), manifiesto.encode(), hashlib.sha256).hexdigest()
    return {"x-signature": f"ts={ts},v1={v1}", "x-request-id": request_id}


@override_settings(**CONFIG)
class Pagos(Prueba):
    def setUp(self):
        super().setUp()
        self.mp = MercadoPago()
        patron = mock.patch("inventario.pagos.requests.request", self.mp)
        patron.start()
        self.addCleanup(patron.stop)
        self.ana = persona("ana")
        self.id = self.comercio(self.ana)
        self.usuario_id = self.get("/me", self.ana).json()["usuario"]["id"]

    def aviso(self, estado, sus_id="sus-1", plan="PRO", **extra):
        self.mp.suscripcion = {
            "id": sus_id,
            "status": estado,
            "external_reference": f"{self.id}:{plan}:{self.usuario_id}",
            **extra,
        }
        return self.post(
            f"/billing/mercadopago/webhook?type=subscription_preapproval&data.id={sus_id}",
            datos={"type": "subscription_preapproval", "data": {"id": sus_id}},
            headers=firmar(sus_id),
        )

    def plan(self):
        return self.get("/plan", self.ana).json()

    def test_los_planes_pagos_no_se_activan_gratis(self):
        r = self.post("/plan/change", self.ana, {"plan": "PRO"}, espera=409)
        self.assertEqual(r.json()["details"]["motivo"], "REQUIERE_PAGO")
        self.assertEqual(self.plan()["plan"], "FREE")

    def test_suscribirse_con_prueba_y_aviso_firmado(self):
        r = self.post("/plan/checkout", self.ana, {"plan": "PREMIUM"})
        self.assertEqual(r.json()["url"], "https://mp.test/pagar")
        _, url, cuerpo = self.mp.pedidos[0]
        self.assertTrue(url.endswith("/preapproval"))
        self.assertEqual(cuerpo["auto_recurring"]["transaction_amount"], 49000)
        self.assertEqual(cuerpo["auto_recurring"]["free_trial"]["frequency"], 14)
        self.assertEqual(cuerpo["external_reference"], f"{self.id}:PREMIUM:{self.usuario_id}")
        self.assertEqual(self.plan()["plan"], "FREE")  # hasta que avise Mercado Pago

        # Un aviso sin firma o con firma falsa no cambia nada.
        self.post("/billing/mercadopago/webhook?data.id=sus-1", datos={}, espera=401)
        self.post(
            "/billing/mercadopago/webhook?type=subscription_preapproval&data.id=sus-1",
            datos={},
            headers={**firmar("sus-1"), "x-request-id": "otro"},
            espera=401,
        )
        self.assertEqual(self.plan()["plan"], "FREE")

        self.aviso("authorized", plan="PREMIUM")
        detalle = self.plan()
        self.assertEqual(detalle["plan"], "PREMIUM")
        self.assertTrue(detalle["suscripcionActiva"])
        self.assertEqual(detalle["pruebaDias"], 0)  # la prueba es una sola vez

    def test_cancelar_en_la_prueba_vuelve_a_free_enseguida(self):
        self.aviso("authorized")
        self.aviso("cancelled", summarized={"charged_quantity": 0})
        self.assertEqual(self.plan()["plan"], "FREE")

    def test_cancelar_lo_pagado_sigue_hasta_el_fin_del_periodo(self):
        self.aviso("authorized")
        proximo = ahora() + timedelta(days=20)
        self.mp.suscripcion = {
            **self.mp.suscripcion,
            "summarized": {"charged_quantity": 1},
            "next_payment_date": proximo.isoformat(),
        }
        detalle = self.post("/plan/change", self.ana, {"plan": "FREE"}).json()
        self.assertEqual(self.mp.pedidos[-1][0], "PUT")
        self.assertEqual(self.mp.pedidos[-1][2], {"status": "cancelled"})
        self.assertEqual(detalle["plan"], "PRO")
        self.assertIsNotNone(detalle["vence"])

        with tenant.como_sistema():
            Comercio.objects.filter(id=self.id).update(plan_vence=ahora() - timedelta(minutes=1))
        self.assertEqual(self.get("/me", self.ana).json()["plan"], "FREE")
        with tenant.como_sistema():
            planes = list(
                CambioPlan.todos.filter(comercio_id=self.id)
                .order_by("creado_en")
                .values_list("plan_nuevo", flat=True)
            )
        self.assertEqual(planes, ["PRO", "FREE"])

    def test_cambiar_de_plan_cancela_la_suscripcion_anterior(self):
        self.aviso("authorized", sus_id="sus-1")
        self.aviso("authorized", sus_id="sus-2", plan="PREMIUM")
        self.assertEqual(self.plan()["plan"], "PREMIUM")
        self.assertIn(("PUT", "https://api.mercadopago.com/preapproval/sus-1", {"status": "cancelled"}), self.mp.pedidos)

    @override_settings(MERCADOPAGO_ACCESS_TOKEN="")
    def test_sin_mercado_pago_configurado(self):
        self.post("/plan/checkout", self.ana, {"plan": "PRO"}, espera=503)
