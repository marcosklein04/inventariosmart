"""Mercado Libre y WooCommerce (HU-20) contra tiendas simuladas. Lo común con Tienda Nube (pedidos
repetidos, ediciones, revisión, pausas) ya lo recorre test_tiendanube."""

import json
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from io import BytesIO
from itertools import count
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from inventario.tiendas import comun, woocommerce

from .base import Prueba, persona

numeros = count(7_000_000)


def _respuesta(estado, cuerpo, cabeceras=None):
    r = requests.Response()
    r.status_code, r.raw = estado, BytesIO(json.dumps(cuerpo).encode())
    r.headers.update(cabeceras or {})
    return r


def _consulta(url):
    return {k: v[0] for k, v in parse_qs(url.query).items()}


class MercadoLibre:
    """La API de Mercado Libre, de mentira."""

    def __init__(self):
        self.items, self.pedidos, self.puts = {}, [], []
        self.expira, self.renovaciones = 21600, 0
        self.access = self.refresh = None

    def tokens(self):
        n = next(numeros)
        self.access, self.refresh = f"acc-{n}", f"ref-{n}"
        return {
            "access_token": self.access,
            "refresh_token": self.refresh,
            "expires_in": self.expira,
            "user_id": 555,
        }

    def pedir(self, metodo, url, json=None, data=None, headers=None, **_):
        url = urlparse(url)
        partes = url.path.strip("/").split("/")
        if url.path == "/oauth/token":
            if data["grant_type"] == "authorization_code":
                return _respuesta(200, self.tokens()) if data["code"] == "code-555" else _respuesta(400, {})
            if data["refresh_token"] != self.refresh:
                return _respuesta(400, {"error": "invalid_grant"})
            self.renovaciones += 1
            return _respuesta(200, self.tokens())
        if headers.get("Authorization") != f"Bearer {self.access}":
            return _respuesta(401, {})
        q = _consulta(url)
        match metodo, partes:
            case "GET", ["users", "me"]:
                return _respuesta(200, {"id": 555, "nickname": "VENDEDOR555"})
            case "GET", ["users", "555", "items", "search"]:
                ids = [] if "scroll_id" in q else list(self.items)
                return _respuesta(200, {"results": ids, "scroll_id": "s1"})
            case "GET", ["items", id, "variations"]:
                return _respuesta(200, self.items[id]["variations"])
            case "GET", ["items", id]:
                return _respuesta(200, self.items[id])
            case "PUT", ["items", id]:
                self.puts.append((id, json))
                item = self.items[id]
                if "variations" in json:
                    enviadas = {v["id"] for v in json["variations"]}
                    # Las que faltan, Mercado Libre las borra.
                    item["variations"] = [v for v in item["variations"] if v["id"] in enviadas]
                    for v in json["variations"]:
                        if "available_quantity" in v:
                            variante = next(x for x in item["variations"] if x["id"] == v["id"])
                            variante["available_quantity"] = v["available_quantity"]
                else:
                    item["available_quantity"] = json["available_quantity"]
                return _respuesta(200, item)
            case "GET", ["orders", "search"]:
                estados = q.get("order.status")
                desde = q.get("order.date_last_updated.from")
                filas = [
                    o
                    for o in self.pedidos
                    if (not estados or o["status"] in estados.split(","))
                    and (not desde or o["last_updated"] >= desde)
                ]
                inicio = int(q["offset"])
                # De a uno: así se prueba la paginación.
                return _respuesta(200, {"results": filas[inicio : inicio + 1], "paging": {"total": len(filas)}})
            case "GET", ["orders", id]:
                o = next((o for o in self.pedidos if str(o["id"]) == id), None)
                return _respuesta(200, o) if o else _respuesta(404, {})
        return _respuesta(404, {})


def _ahora_ml():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class MercadoLibreRecorrido(Prueba):
    RUTA = "/integrations/mercadolibre"

    @classmethod
    def setUpClass(cls):
        cls.ml = MercadoLibre()
        cls.enterClassContext(mock.patch("requests.Session.request", cls.ml.pedir))
        cls.enterClassContext(
            override_settings(
                MERCADOLIBRE_APP_ID="app-1",
                MERCADOLIBRE_CLIENT_SECRET="secreto",
                TOKENS_KEY="k" * 40,
                MERCADOLIBRE_API_URL="https://api.ml.test",
                MERCADOLIBRE_AUTH_URL="https://auth.ml.test",
            )
        )
        super().setUpClass()

    @classmethod
    def preparar(cls):
        cls.ana = persona("ana")
        cls.comercio(cls.ana, plan="PRO")
        cls.remera = cls.producto(cls.ana, "RE-1", stockInicial=10)
        cls.campera = cls.producto(cls.ana, "CA-2", stockInicial=5)
        cls.producto(cls.ana, "ME-3", stockInicial=4)
        cls.ml.items = {
            "MLA1": {
                "id": "MLA1",
                "status": "active",
                "available_quantity": 10,
                "seller_custom_field": "re-1",
                "variations": [],
            },
            "MLA2": {
                "id": "MLA2",
                "status": "active",
                "variations": [
                    {"id": 21, "available_quantity": 7, "attributes": [{"id": "SELLER_SKU", "value_name": "CA-2"}]},
                    {"id": 22, "available_quantity": 1, "attributes": [{"id": "SELLER_SKU", "value_name": "XX"}]},
                ],
            },
            # Cerrada: no se vincula.
            "MLA3": {"id": "MLA3", "status": "closed", "seller_custom_field": "ME-3", "variations": []},
        }

    def estado(self):
        lista = self.get("/integrations", self.ana).json()
        return next(e for e in lista if e["plataforma"] == "mercadolibre")

    def conectar(self):
        url = self.post(f"{self.RUTA}/connect", self.ana, {}).json()["url"]
        estado = _consulta(urlparse(url))["state"]
        self.assertTrue(url.startswith("https://auth.ml.test/authorization?"))
        self.post(f"{self.RUTA}/callback", self.ana, {"code": "code-555", "state": estado})

    def pedido(self, item, variante, cantidad, precio, estado="paid"):
        momento = _ahora_ml()
        o = {
            "id": next(numeros),
            "status": estado,
            "date_created": momento,
            "date_closed": momento,
            "last_updated": momento,
            "order_items": [
                {
                    "item": {"id": item, "title": "Campera", "variation_id": variante, "seller_sku": None},
                    "quantity": cantidad,
                    "unit_price": precio,
                }
            ],
        }
        self.ml.pedidos.append(o)
        return o

    def stock(self, producto):
        return self.get(f"/products/{producto}", self.ana).json()["stockActual"]

    def test_01_conecta_y_vincula_por_sku(self):
        self.conectar()
        e = self.estado()
        self.assertIncluye(e, {"vinculados": 2, "sinVincular": 1, "soloEnTienda": ["XX"]})
        self.assertIncluye(e["tienda"], {"nombre": "VENDEDOR555", "variosDepositos": False})
        self.assertEqual(self.ml.puts, [])

    def test_02_el_stock_nombra_todas_las_variaciones(self):
        self.post(f"{self.RUTA}/stock", self.ana, {})
        self.assertEqual(
            self.ml.puts, [("MLA2", {"variations": [{"id": 21, "available_quantity": 5}, {"id": 22}]})]
        )
        self.assertEqual(len(self.ml.items["MLA2"]["variations"]), 2)

    def test_03_un_pedido_pagado_vende_y_cancelado_devuelve(self):
        o = self.pedido("MLA2", 21, 2, 1500)
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.assertEqual(self.stock(self.campera), 3)
        venta = self.get(f"/movements?productoId={self.campera}&tipo=VENTA", self.ana).json()["items"][0]
        self.assertIncluye(venta, {"canal": "MERCADOLIBRE", "cantidad": 2})
        self.assertEqual(float(venta["precioUnitario"]), 1500)
        o.update(status="cancelled", last_updated=_ahora_ml())
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.assertEqual(self.stock(self.campera), 5)

    def test_04_el_token_se_renueva_y_el_refresh_viejo_no_sirve(self):
        self.ml.expira = 60  # ya está por vencer: cada uso lo renueva
        self.conectar()
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.assertGreaterEqual(self.ml.renovaciones, 2)
        self.assertFalse(self.estado()["tienda"]["sinAcceso"])


class WooCommerce:
    """Un WordPress con WooCommerce, de mentira, en https://tienda.test."""

    CLAVES = ("ck_1", "cs_1")

    def __init__(self):
        self.productos, self.variaciones, self.pedidos, self.lotes = [], {}, [], []

    def pedir(self, metodo, url, json=None, headers=None, auth=None, **_):
        url = urlparse(url)
        if url.path == "/wp-json/":
            if url.hostname == "wp.test":
                return _respuesta(200, {"name": "Blog", "namespaces": ["wp/v2"]})
            return _respuesta(200, {"name": "Mi tienda &amp; más", "namespaces": ["wp/v2", "wc/v3"]})
        if auth != self.CLAVES:
            return _respuesta(401, {})
        q = _consulta(url)
        partes = url.path.removeprefix("/wp-json/wc/v3/").split("/")
        match metodo, partes:
            case "GET", ["products"]:
                return self.pagina(q, self.productos)
            case "GET", ["products", pid, "variations"]:
                return self.pagina(q, self.variaciones[int(pid)])
            case "POST", ["products", "batch"] | ["products", _, "variations", "batch"]:
                self.lotes.append(("/".join(partes), json["update"]))
                return _respuesta(200, {"update": [{"id": x["id"]} for x in json["update"]]})
            case "GET", ["orders"]:
                estados = q.get("status")
                desde = q.get("modified_after")
                filas = [
                    o
                    for o in self.pedidos
                    if (not estados or o["status"] in estados.split(","))
                    and (not desde or o["date_modified_gmt"] >= desde)
                ]
                return self.pagina(q, filas)
            case "GET", ["orders", id]:
                o = next((o for o in self.pedidos if str(o["id"]) == id), None)
                return _respuesta(200, o) if o else _respuesta(404, {})
        return _respuesta(404, {})

    def pagina(self, q, filas):
        """De a dos, con el total de páginas en la cabecera como WordPress."""
        n = int(q.get("page", 1))
        paginas = max(1, -(-len(filas) // 2))
        return _respuesta(200, filas[(n - 1) * 2 : n * 2], {"X-WP-TotalPages": str(paginas)})


def _resolver(host, *_, **__):
    ip = "10.0.0.5" if host == "interna.test" else "93.184.216.34"
    return [(2, 1, 6, "", (ip, 443))]


def _ahora_wc(segundos=0):
    # WooCommerce manda segundos; acá, milisegundos como guarda la base, para no esperar.
    momento = datetime.now(UTC) + timedelta(seconds=segundos)
    return momento.replace(tzinfo=None).isoformat(timespec="milliseconds")


class WooCommerceRecorrido(Prueba):
    RUTA = "/integrations/woocommerce"

    @classmethod
    def setUpClass(cls):
        cls.wc = WooCommerce()
        cls.enterClassContext(mock.patch("requests.Session.request", cls.wc.pedir))
        cls.enterClassContext(mock.patch("socket.getaddrinfo", _resolver))
        cls.enterClassContext(override_settings(TOKENS_KEY="k" * 40))
        super().setUpClass()

    @classmethod
    def preparar(cls):
        cls.ana, cls.gratis = persona("ana"), persona("gratis")
        cls.comercio(cls.ana, plan="PRO")
        cls.comercio(cls.gratis)
        cls.remera = cls.producto(cls.ana, "RE-1", stockInicial=10)
        cls.campera = cls.producto(cls.ana, "CA-2", stockInicial=5)
        cls.media = cls.producto(cls.ana, "ME-3", stockInicial=4)
        cls.wc.productos = [
            {"id": 31, "type": "simple", "sku": "re-1", "manage_stock": True, "stock_quantity": 10},
            {"id": 32, "type": "variable", "sku": "", "manage_stock": False, "stock_quantity": None},
            {"id": 33, "type": "simple", "sku": "ME-3", "manage_stock": False, "stock_quantity": None},
        ]
        cls.wc.variaciones = {
            32: [
                {"id": 321, "sku": "CA-2", "manage_stock": True, "stock_quantity": 7},
                {"id": 322, "sku": "", "manage_stock": "parent", "stock_quantity": None},
            ]
        }

    def estado(self):
        lista = self.get("/integrations", self.ana).json()
        return next(e for e in lista if e["plataforma"] == "woocommerce")

    def conectar(self, url, quien=None, clave="ck_1", secreto="cs_1", espera=200):
        datos = {"url": url, "clave": clave, "secreto": secreto}
        return self.post(f"{self.RUTA}/connect", quien or self.ana, datos, espera=espera).json()

    def stock(self, producto):
        return self.get(f"/products/{producto}", self.ana).json()["stockActual"]

    def test_01_la_direccion_tiene_que_ser_una_tienda_publica(self):
        for url in ("http://tienda.test", "https://interna.test", "https://wp.test", "https://u:p@tienda.test"):
            self.conectar(url, espera=400)
        self.conectar("https://tienda.test", self.gratis, espera=402)

    def test_02_conecta_solo_quien_tiene_las_claves_de_la_tienda(self):
        # Sin claves no hay enlace para mandarle al administrador de otra tienda.
        r = self.post(f"{self.RUTA}/connect", self.ana, {"url": "https://tienda.test"}, espera=400)
        self.assertIn("clave", r.json()["details"])
        self.post(f"{self.RUTA}/webhook/keys", None, {"user_id": "x"}, espera=404)
        self.conectar("https://tienda.test", clave="ck_otra", espera=400)
        self.assertIsNone(self.estado()["tienda"])
        url = self.conectar("https://tienda.test/")["url"]
        self.assertTrue(url.endswith("/configuracion/integraciones?plataforma=woocommerce"))
        self.post(f"{self.RUTA}/sync", self.ana, {})
        e = self.estado()
        self.assertIncluye(e, {"vinculados": 3, "sinVincular": 0})
        self.assertEqual(e["tienda"]["nombre"], "Mi tienda & más")

    def test_03_el_stock_va_en_lotes_y_activa_el_control(self):
        self.post(f"{self.RUTA}/stock", self.ana, {})
        self.assertCountEqual(
            self.wc.lotes,
            [
                ("products/batch", [{"id": 33, "manage_stock": True, "stock_quantity": 4}]),
                ("products/32/variations/batch", [{"id": 321, "manage_stock": True, "stock_quantity": 5}]),
            ],
        )

    def test_04_un_pedido_pagado_vende_y_reembolsado_devuelve(self):
        o = {
            "id": 900,
            "number": "900",
            "status": "processing",
            "date_created_gmt": _ahora_wc(),
            "date_paid_gmt": _ahora_wc(),
            "date_modified_gmt": _ahora_wc(),
            "line_items": [
                {
                    "id": 1,
                    "product_id": 32,
                    "variation_id": 321,
                    "name": "Campera",
                    "sku": "CA-2",
                    "quantity": 2,
                    "total": "2000.00",
                    "total_tax": "420.00",
                }
            ],
        }
        self.wc.pedidos.append(o)
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.assertEqual(self.stock(self.campera), 3)
        venta = self.get(f"/movements?productoId={self.campera}&tipo=VENTA", self.ana).json()["items"][0]
        self.assertIncluye(venta, {"canal": "WOOCOMMERCE", "cantidad": 2})
        self.assertEqual(float(venta["precioUnitario"]), 1210)
        o.update(status="refunded", date_modified_gmt=_ahora_wc(1))
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.assertEqual(self.stock(self.campera), 5)

    def test_05_una_tienda_lenta_ocupa_un_solo_hilo(self):
        comercio = self.get("/me", self.ana).json()["comercio"]["id"]
        cache.add(f"turno:{comercio}", 1)
        self.post(f"{self.RUTA}/sync", self.ana, {}, espera=409)
        cache.delete(f"turno:{comercio}")
        self.post(f"{self.RUTA}/sync", self.ana, {})
        self.post(f"{self.RUTA}/sync", self.ana, {})

    def test_06_desconectar_no_pide_plan(self):
        self.delete(self.RUTA, self.ana, espera=204)
        self.assertIsNone(self.estado()["tienda"])


class TiendaHostil(SimpleTestCase):
    """La dirección de WooCommerce la elige el dueño: puede ser un servidor hecho para molestar."""

    def test_1_una_respuesta_de_a_un_byte_se_corta(self):
        servidor = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(servidor.close)

        def gotear():
            conexion, _ = servidor.accept()
            with conexion:
                try:
                    conexion.sendall(b"HTTP/1.1 200 OK\r\nX: ")
                    for _ in range(100):
                        conexion.sendall(b"a")
                        time.sleep(0.1)
                except OSError:
                    pass

        threading.Thread(target=gotear, daemon=True).start()
        inicio = time.monotonic()
        with (
            mock.patch.object(comun, "PLAZO_LLAMADA", 0.5),
            self.assertRaises(comun.ErrorTienda),
        ):
            comun.llamar("GET", f"http://127.0.0.1:{servidor.getsockname()[1]}/", lambda r: r)
        self.assertLess(time.monotonic() - inicio, 5)

    def test_2_una_respuesta_enorme_se_corta(self):
        with (
            mock.patch("requests.Session.request", lambda *_, **__: _respuesta(200, "x" * 100)),
            mock.patch.object(comun, "MAX_RESPUESTA", 50),
            self.assertRaisesRegex(comun.ErrorTienda, "grande"),
        ):
            comun.llamar("GET", "https://tienda.test", lambda r: r)

    def test_3_las_paginas_y_el_tiempo_tienen_tope(self):
        fila = {"id": 1, "type": "simple", "sku": "A"}
        pedir = mock.Mock(side_effect=lambda *_, **__: _respuesta(200, [fila], {"X-WP-TotalPages": "9" * 9}))
        acceso = woocommerce.Acceso("https://tienda.test", "ck_1", "cs_1")
        with (
            mock.patch("requests.Session.request", pedir),
            mock.patch("socket.getaddrinfo", _resolver),
            mock.patch.object(woocommerce, "MAX_PAGINAS", 3),
        ):
            with self.assertRaisesRegex(comun.ErrorTienda, "páginas"):
                list(woocommerce.variantes(acceso))
            self.assertEqual(pedir.call_count, 3)
            # El plazo de afuera rige sobre el de adentro.
            with comun.plazo(-1), comun.plazo(60):
                with self.assertRaisesRegex(comun.ErrorTienda, "tardó"):
                    list(woocommerce.variantes(acceso))
        self.assertEqual(pedir.call_count, 3)
