"""Tienda Nube (HU-20): ventas y stock contra una tienda simulada."""

import hashlib
import hmac
import json
import time
from copy import deepcopy
from datetime import datetime, timezone
from io import BytesIO
from itertools import count
from unittest import mock
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import requests
from cryptography.exceptions import InvalidTag
from django.test import override_settings

from inventario import tenant
from inventario.errores import ErrorApi
from inventario.models import Tienda, Usuario
from inventario.tiendas import services, tiendanube

from .base import Prueba, persona

SECRETO = "secreto-de-la-app-de-prueba"
RUTA = "/integrations/tiendanube"
numeros = count(9_000_000_000)


class Simulador:
    """Tienda Nube de mentira: contesta lo que la integración usa de su API."""

    def __init__(self):
        self.tiendas = {}
        self.caido = False
        self.limitar = 0  # respuestas 429 antes de contestar bien
        self.sin_agente = []

    def agregar(self, id, *productos):
        """`productos` son (id, [(variante, sku, stock)])."""
        self.tiendas[id] = {
            "viva": True,
            "avisos": [],
            "pedidos": [],
            "productos": [
                {
                    "id": producto,
                    "variants": [
                        {"id": v, "sku": sku, "stock": s, "inventory_levels": [{"stock": s}]}
                        for v, sku, s in variantes
                    ],
                }
                for producto, variantes in productos
            ],
        }

    def variante(self, id, variante):
        productos = self.tiendas[id]["productos"]
        return next(v for p in productos for v in p["variants"] if v["id"] == variante)

    def pedir(self, metodo, url, json=None, headers=None, **_):
        if not headers["User-Agent"].startswith("InventarioSmart ("):
            self.sin_agente.append(url)
        # Copiado: lo que ya se respondió no cambia si después cambia la tienda.
        estado, cuerpo, *cabeceras = deepcopy(self.atender(metodo, urlparse(url), json, headers))
        r = requests.Response()
        r.status_code, r.raw = estado, BytesIO(_json(cuerpo))
        r.headers.update(*cabeceras)
        return r

    def atender(self, metodo, url, cuerpo, headers):
        if self.caido:
            return 503, {}
        if self.limitar:
            self.limitar -= 1
            return 429, {}, {"x-rate-limit-reset": "20"}
        if url.path == "/apps/authorize/token":
            tienda = cuerpo["code"].removeprefix("code-")
            if cuerpo["client_secret"] != SECRETO or tienda not in self.tiendas:
                return 200, {"error": "invalid_grant"}
            self.tiendas[tienda]["viva"] = True
            return 200, {"access_token": f"tok-{tienda}", "user_id": int(tienda)}
        _, _, tienda, recurso, *id = url.path.split("/")
        t = self.tiendas.get(tienda)
        if not t or not t["viva"] or headers["Authorization"] != f"Bearer tok-{tienda}":
            return 401, {}
        consulta = {k: v[0] for k, v in parse_qs(url.query).items()}
        match metodo, recurso:
            case "GET", "store":
                return 200, {"name": {"es": f"Tienda {tienda}"}}
            case "GET", "webhooks":
                return 200, t["avisos"]
            case "POST", "webhooks":
                t["avisos"].append(cuerpo)
                return 201, cuerpo
            case "GET", "products":
                return self.pagina(consulta, t["productos"])
            case "PATCH", "products":
                for v in (v for p in cuerpo for v in p["variants"]):
                    self.variante(tienda, v["id"])["stock"] = v["inventory_levels"][0]["stock"]
                hechas = [
                    {"id": p["id"], "variants": [{**v, "success": True} for v in p["variants"]]}
                    for p in cuerpo
                ]
                return 200, hechas
            case "GET", "orders" if id:
                p = next((p for p in t["pedidos"] if str(p["id"]) == id[0]), None)
                return (200, p) if p else (404, {})
            case "GET", "orders":
                desde = datetime.fromisoformat(consulta.get("updated_at_min", "2000-01-01T00:00Z"))
                pago = consulta.get("payment_status")
                pedidos = [
                    p
                    for p in t["pedidos"]
                    if datetime.fromisoformat(p["updated_at"]) >= desde
                    and pago in (None, p["payment_status"])
                ]
                return self.pagina(consulta, pedidos)
        return 404, {}

    def pagina(self, consulta, filas):
        """De a dos: así cada recorrido prueba la paginación."""
        n = int(consulta["page"])
        corte = filas[(n - 1) * 2 : n * 2]
        if not corte:
            return 404, {"description": "Last page"}
        return 200, corte, {"Link": '<http://x>; rel="next"'} if len(filas) > n * 2 else {}


def de_tienda_nube(respuesta):
    """Las rutas devuelven el estado de todas las plataformas."""
    if isinstance(respuesta, list):
        return next(e for e in respuesta if e["plataforma"] == "tiendanube")
    return respuesta


def _json(datos):
    return json.dumps(datos).encode()


def ahora():
    # Tienda Nube manda "+0000", sin los dos puntos.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "+0000")


def cambiar(pedido, **cambios):
    pedido.update({"updated_at": ahora(), **cambios})
    return pedido


def pagar(pedido):
    return cambiar(pedido, payment_status="paid", paid_at=ahora())


class TiendaNubeRecorrido(Prueba):
    @classmethod
    def setUpClass(cls):
        cls.sim = Simulador()
        cls.enterClassContext(mock.patch("requests.Session.request", cls.sim.pedir))
        cls.enterClassContext(
            override_settings(
                TIENDANUBE_APP_ID="123",
                TIENDANUBE_CLIENT_SECRET=SECRETO,
                TOKENS_KEY="k" * 40,
                TIENDANUBE_API_URL="https://api.tienda.test/2026-11",
                TIENDANUBE_APPS_URL="https://api.tienda.test/apps",
            )
        )
        super().setUpClass()

    @classmethod
    def preparar(cls):
        cls.ana, cls.beto, cls.gratis = persona("ana"), persona("beto"), persona("gratis")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto, plan="PRO")
        cls.comercio(cls.gratis)
        cls.fa = cls.producto(cls.ana, "FA-220", stockInicial=10)
        cls.producto(cls.ana, "AM-1L", stockInicial=5)
        cls.bu = cls.producto(cls.ana, "BU-9", stockInicial=3)
        cls.fa_de_beto = cls.producto(cls.beto, "FA-220", stockInicial=10)
        cls.sim.agregar(
            "1001",
            (11, [(101, "fa-220", 99)]),
            (12, [(102, "ZZ-9", 1), (103, "AM-1L", 1)]),
            (13, [(104, "am-1l", 1), (105, None, 1)]),
            (14, [(106, "BU-9", None)]),
        )
        cls.sim.agregar("2002", (21, [(201, "FA-220", 10)]))

    # --- Ayudas ---

    def estado(self, quien=None):
        return de_tienda_nube(self.get("/integrations", quien or self.ana).json())

    def hacer(self, ruta, quien=None, datos=None, **opciones):
        r = self.post(f"{RUTA}/{ruta}", quien or self.ana, datos or {}, **opciones)
        return de_tienda_nube(r.json())

    def firma_de_vuelta(self, quien=None):
        return parse_qs(urlparse(self.hacer("connect", quien)["url"]).query)["state"][0]

    def conectar(self, tienda, quien=None, **opciones):
        datos = {"code": f"code-{tienda}", "state": self.firma_de_vuelta(quien)}
        return self.hacer("callback", quien, datos, **opciones)

    def avisar(self, cuerpo, ruta="webhook", firma=None, espera=200):
        crudo = json.dumps(cuerpo)
        firma = firma or hmac.new(SECRETO.encode(), crudo.encode(), hashlib.sha256).hexdigest()
        return self.pedir(
            "POST",
            f"{RUTA}/{ruta}",
            datos=crudo,
            content_type="application/json",
            headers={"x-linkedstore-hmac-sha256": firma},
            espera=espera,
        )

    def avisar_pedido(self, pedido, tienda="1001"):
        return self.avisar({"store_id": int(tienda), "event": "order/updated", "id": pedido["id"]})

    def pedido(self, *lineas, tienda="1001", **datos):
        """Pedido sin pagar. `lineas` son (variante, sku, cantidad[, precio])."""
        pedidos = self.sim.tiendas[tienda]["pedidos"]
        momento = ahora()
        p = {
            "id": next(numeros),
            "number": 300 + len(pedidos),
            "status": "open",
            "payment_status": "pending",
            "paid_at": None,
            "created_at": momento,
            "updated_at": momento,
            "discount": "0.00",
            "products": [
                {
                    "id": next(numeros),
                    "product_id": 1,
                    "variant_id": str(variante),
                    "name": f"Artículo {sku}",
                    "sku": sku,
                    "price": precio[0] if precio else "3500.00",
                    "quantity": str(cantidad),
                }
                for variante, sku, cantidad, *precio in lineas
            ],
            **datos,
        }
        pedidos.append(p)
        return p

    def stock(self, producto, quien=None):
        return self.get(f"/products/{producto}", quien or self.ana).json()["stockActual"]

    def ventas(self, producto):
        ruta = f"/movements?productoId={producto}&tipo=VENTA&limit=100"
        return self.get(ruta, self.ana).json()["items"]

    def vender(self, producto, cantidad):
        datos = {"tipo": "VENTA", "productoId": producto, "cantidad": cantidad}
        self.post("/movements", self.ana, datos, espera=201)

    def enviar_stock(self):
        """La tarea periódica."""
        with tenant.como_sistema():
            u = Usuario.todos.get(email=self.ana.email)
        with tenant.en_nombre_de(tenant.Tenant(u.comercio_id, u.id, "DUENIO", "PRO")):
            services.enviar_stock(tiendanube)

    def en_tienda(self, variante):
        return self.sim.variante("1001", variante)["stock"]

    # --- Recorrido ---

    def test_01_cp_20_1c_roles_y_plan(self):
        self.hacer("connect", self.empleada, espera=403)
        self.hacer("connect", self.contador, espera=403)
        r = self.hacer("connect", self.gratis, espera=402)
        self.assertEqual(r["code"], "PLAN_REQUERIDO")
        self.delete(RUTA, self.gratis, espera=204)

    def test_02_cp_20_1b_autorizacion_ajena_alterada_o_rechazada(self):
        de_beto, code = self.firma_de_vuelta(self.beto), "code-1001"
        r = self.hacer("callback", datos={"code": code, "state": de_beto}, espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.hacer("callback", datos={"code": code, "state": "x.y.z"}, espera=400)
        self.hacer("callback", datos={"code": code}, espera=400)
        vencida = self.firma_de_vuelta()
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 601):
            self.hacer("callback", datos={"code": code, "state": vencida}, espera=400)
        self.conectar("que-no-existe", espera=400)
        self.assertIsNone(self.estado()["tienda"])

    def test_03_cp_20_1_y_20_2_conecta_vincula_por_sku_y_no_toca_la_tienda(self):
        # Un pedido pagado antes de conectar no es una venta nueva.
        viejo = self.pedido(
            (101, "FA-220", 1),
            payment_status="paid",
            paid_at="2026-01-02T10:00:00+0000",
            created_at="2026-01-02T10:00:00+0000",
        )
        r = self.conectar("1001")
        self.assertIncluye(
            r,
            {
                "configurada": True,
                "tienda": {"nombre": "Tienda 1001", "enviaStock": False, "sinAcceso": False},
                "vinculados": 2,
                "sinVincular": 1,
                "soloEnTienda": ["ZZ-9"],
                "porRevisar": [],
                "diferencias": [
                    {
                        "codigo": "BU-9",
                        "nombre": "Producto BU-9",
                        "stockLocal": 3,
                        "stockTienda": None,
                    },
                    {
                        "codigo": "FA-220",
                        "nombre": "Producto FA-220",
                        "stockLocal": 10,
                        "stockTienda": 99,
                    },
                ],
            },
        )
        self.assertEqual(len(r["repetidos"]), 1)
        self.assertNotIn("tok-", json.dumps(r))
        self.assertEqual(self.en_tienda(101), 99)
        self.assertEqual(
            [a["event"] for a in self.sim.tiendas["1001"]["avisos"]],
            ["order/created", "order/updated", "app/uninstalled"],
        )
        self.avisar_pedido(viejo)
        self.assertEqual(self.stock(self.fa), 10)
        with tenant.como_sistema():
            self.assertNotIn("tok-", Tienda.todos.get(store_id="1001").token_cifrado)

    def test_04_cp_20_1d_una_tienda_no_puede_ser_de_dos_comercios(self):
        self.conectar("1001", self.beto, espera=409)
        self.conectar("2002", self.beto)

    def test_05_cp_20_5c_al_activar_el_envio_la_tienda_queda_con_el_stock_local(self):
        self.assertTrue(self.hacer("stock")["tienda"]["enviaStock"])
        self.assertEqual([self.en_tienda(101), self.en_tienda(106)], [10, 3])
        # Las que no están vinculadas no se tocan.
        self.assertEqual(self.en_tienda(103), 1)

    def test_06_cp_20_3_y_20_3b_un_pedido_pagado_es_una_sola_venta_aunque_se_repita_el_aviso(self):
        p = self.pedido((101, "FA-220", 2))
        self.avisar_pedido(p)
        # Sin pagar no es una venta, pero deja de ofrecerse en la tienda.
        self.assertEqual(self.stock(self.fa), 10)
        self.enviar_stock()
        self.assertEqual(self.en_tienda(101), 8)

        pagar(p)
        self.a_la_vez(*[lambda: self.avisar_pedido(p)] * 3)
        self.assertEqual(self.stock(self.fa), 8)
        [venta] = self.ventas(self.fa)
        self.assertIncluye(
            venta,
            {
                "cantidad": 2,
                "precioUnitario": "3500.00",
                "canal": "TIENDANUBE",
                "observacion": f"Tienda Nube · pedido #{p['number']}",
            },
        )
        self.enviar_stock()
        self.assertEqual(self.en_tienda(101), 8)

    def test_07_cp_20_3f_el_descuento_del_pedido_se_reparte_en_el_precio(self):
        p = self.pedido(
            (101, "FA-220", 1, "1000.00"), (106, "BU-9", 1, "3000.00"), discount="400.00"
        )
        self.avisar_pedido(pagar(p))
        self.assertEqual(self.ventas(self.fa)[0]["precioUnitario"], "900.00")
        self.assertEqual(self.ventas(self.bu)[0]["precioUnitario"], "2700.00")

    def test_08_cp_20_3g_un_pedido_editado_corrige_sus_ventas(self):
        p = self.pedido((101, "FA-220", 1))
        self.avisar_pedido(pagar(p))
        self.assertEqual(self.stock(self.fa), 6)
        p["products"][0]["quantity"] = "3"
        self.avisar_pedido(cambiar(p))
        self.assertEqual(self.stock(self.fa), 4)
        self.avisar_pedido(cambiar(p, status="cancelled"))
        self.assertEqual(self.stock(self.fa), 7)

    def test_09_cp_20_3c_y_20_3d_sin_stock_queda_para_revisar_y_se_registra_al_corregirlo(self):
        p = self.pedido((101, "FA-220", 1), (106, "BU-9", 5))
        self.avisar_pedido(pagar(p))
        # Todo o nada: tampoco se descontó la línea que sí tenía stock.
        self.assertEqual([self.stock(self.fa), self.stock(self.bu)], [7, 2])
        [r] = self.estado()["porRevisar"]
        self.assertEqual(r["numero"], str(p["number"]))
        self.assertIn("No hay stock suficiente de Producto BU-9", r["motivo"])

        registrar = f"orders/{r['id']}/register"
        self.hacer(registrar, self.beto, espera=404)
        self.assertEqual(len(self.hacer(registrar)["porRevisar"]), 1)
        ajuste = {"tipo": "AJUSTE", "productoId": self.bu, "cantidad": 4, "motivo": "INVENTARIO"}
        self.post("/movements", self.ana, ajuste, espera=201)
        self.assertEqual(self.hacer(registrar)["porRevisar"], [])
        self.assertEqual([self.stock(self.fa), self.stock(self.bu)], [6, 1])

    def test_10_cp_20_3h_un_articulo_sin_vincular_tambien_queda_para_revisar(self):
        p = self.pedido((103, "AM-1L", 1))
        self.avisar_pedido(pagar(p))
        [r] = self.estado()["porRevisar"]
        self.assertIn("SKU AM-1L", r["motivo"])
        self.avisar_pedido(cambiar(p, status="cancelled"))
        self.assertEqual(self.estado()["porRevisar"], [])

    def test_11_cp_20_3e_un_pedido_sin_aviso_entra_al_sincronizar(self):
        pagar(self.pedido((101, "FA-220", 1)))
        self.sim.limitar = 2
        for _ in range(2):
            self.hacer("sync")
            self.assertEqual(self.stock(self.fa), 5)
        self.assertEqual(self.en_tienda(101), 5)

    def test_12_cp_20_4_un_pedido_cancelado_devuelve_el_stock(self):
        p = pagar(self.pedido((101, "FA-220", 2)))
        self.avisar_pedido(p)
        self.assertEqual(self.stock(self.fa), 3)
        cambiar(p, status="cancelled")
        self.a_la_vez(*[lambda: self.avisar_pedido(p)] * 2)
        self.assertEqual(self.stock(self.fa), 5)
        self.assertTrue(self.ventas(self.fa)[0]["anuladoPorId"])

    def test_13_cp_20_4b_una_lectura_vieja_posterior_a_la_cancelacion_no_registra_nada(self):
        p = pagar(self.pedido((101, "FA-220", 2)))
        vieja = dict(p)
        time.sleep(0.005)
        nueva = dict(cambiar(p, status="cancelled"))
        self.avisar_pedido(p)
        p.update(vieja)
        self.avisar_pedido(p)
        p.update(nueva)
        self.assertEqual(self.stock(self.fa), 5)

    def test_14_cp_20_5_y_20_5b_la_venta_local_llega_a_la_tienda_aunque_estuviera_caida(self):
        self.vender(self.fa, 1)
        self.enviar_stock()
        self.assertEqual(self.en_tienda(101), 4)

        self.sim.caido = True
        self.vender(self.fa, 1)
        with self.assertRaisesRegex(ErrorApi, "no está respondiendo"):
            self.enviar_stock()
        self.hacer("sync", espera=503)
        self.sim.caido = False
        self.assertEqual(self.stock(self.fa), 3)
        self.hacer("sync")
        self.assertEqual(self.en_tienda(101), 3)

    def test_15_cp_20_6_sin_una_firma_valida_no_se_procesa_nada(self):
        p = pagar(self.pedido((101, "FA-220", 1)))
        aviso = {"store_id": 1001, "event": "order/paid", "id": p["id"]}
        self.avisar(aviso, firma="f" * 64, espera=401)
        self.post(f"{RUTA}/webhook", datos=aviso, espera=401)
        self.avisar({"store_id": 1001}, "webhook/store-redact", firma="nada", espera=401)
        with self.settings(TIENDANUBE_CLIENT_SECRET=""):
            sin_secreto = hmac.new(b"", json.dumps(aviso).encode(), hashlib.sha256).hexdigest()
            self.avisar(aviso, firma=sin_secreto, espera=401)
        self.assertEqual(self.stock(self.fa), 3)
        cambiar(p, status="cancelled")

    def test_16_cp_20_6b_cada_tienda_toca_solo_a_su_comercio(self):
        p = pagar(self.pedido((201, "FA-220", 4), tienda="2002"))
        # El mismo número de pedido avisado para la tienda equivocada no existe ahí.
        self.avisar_pedido(p, "1001")
        self.assertEqual(self.stock(self.fa_de_beto, self.beto), 10)
        self.avisar_pedido(p, "2002")
        self.assertEqual(self.stock(self.fa_de_beto, self.beto), 6)
        self.assertEqual(self.stock(self.fa), 3)

    def test_17_cp_20_6d_si_rechaza_la_conexion_se_avisa_y_se_puede_reconectar(self):
        self.sim.tiendas["1001"]["viva"] = False
        self.hacer("sync", espera=409)
        self.assertTrue(self.estado()["tienda"]["sinAcceso"])
        pagar(self.pedido((101, "FA-220", 1)))
        r = self.conectar("1001")
        self.assertIncluye(r["tienda"], {"sinAcceso": False, "enviaStock": True})
        # Lo que se vendió mientras tanto no se pierde, y los avisos no quedan duplicados.
        self.assertEqual(self.stock(self.fa), 2)
        self.assertEqual(len(self.sim.tiendas["1001"]["avisos"]), 3)

    def test_18_la_tarea_periodica_pausa_a_la_tienda_que_falla(self):
        pausadas = {}
        self.sim.caido = True
        self.vender(self.fa, 1)
        services.en_cada_tienda(services.enviar_stock, pausadas)
        self.assertEqual(len(pausadas), 1)  # la de Beto no tiene nada para enviar
        self.sim.caido = False
        services.en_cada_tienda(services.enviar_stock, pausadas)
        self.assertEqual(self.en_tienda(101), 2)
        services.en_cada_tienda(services.enviar_stock, {})
        self.assertEqual(self.en_tienda(101), 1)

    def test_19_cp_20_6c_al_desinstalar_se_borran_la_credencial_y_los_vinculos_no_las_ventas(self):
        baja = {"store_id": 1001, "event": "app/uninstalled", "id": 123}
        # Un aviso atrasado de una instalación que sigue viva no la corta.
        self.avisar(baja)
        self.assertIsNotNone(self.estado()["tienda"])

        self.sim.tiendas["1001"]["viva"] = False
        self.avisar(baja)
        self.assertIncluye(self.estado(), {"tienda": None, "vinculados": 0})
        self.assertGreater(len(self.ventas(self.fa)), 3)
        self.avisar({"store_id": 1001}, "webhook/store-redact")
        self.avisar({"store_id": 2002, "customer": {"id": 1}}, "webhook/customers")
        self.assertIsNotNone(self.estado(self.beto)["tienda"])
        self.delete(RUTA, self.beto, espera=204)
        self.assertIsNone(self.estado(self.beto)["tienda"])
        self.assertEqual(self.sim.sin_agente, [])

    def test_20_el_token_cifrado_queda_atado_al_comercio_y_a_la_clave(self):
        comercio = uuid4()
        cifrado = services.cifrar("token", comercio)
        self.assertNotEqual(cifrado, services.cifrar("token", comercio))
        self.assertEqual(services.descifrar(cifrado, comercio), "token")
        with self.assertRaises(InvalidTag):
            services.descifrar(cifrado, uuid4())
        with self.settings(TOKENS_KEY="z" * 40), self.assertRaises(InvalidTag):
            services.descifrar(cifrado, comercio)
