"""Lo común de las pruebas. Se corren con `python manage.py test`.

Cada clase es un recorrido: crea sus comercios en `preparar`, sus pruebas van en orden (por eso el
número en el nombre) y una puede usar lo que dejó la anterior. No se borra nada entre clases: cada
una tiene comercios propios y la base de pruebas se descarta al final."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from unittest import mock
from uuid import uuid4

from django.core import mail
from django.core.cache import cache
from django.core.mail.backends.locmem import EmailBackend
from django.db import connections
from django.test import Client, SimpleTestCase
from django.test.runner import DiscoverRunner

from inventario import tenant, tiempo
from inventario.firebase import Identidad
from inventario.models import Comercio, Usuario


class Corredor(DiscoverRunner):
    """Crea la base `test_…` con la dueña de las tablas (DIRECT_URL) y las pruebas entran con
    app_api, como en el servidor: así también se prueba la seguridad por fila."""

    def setup_databases(self, **kwargs):
        duenio, api = connections["duenio"], connections["default"]
        self.nombre = duenio.settings_dict["NAME"]
        nombre = duenio.creation.create_test_db(
            self.verbosity, autoclobber=not self.interactive, serialize=False
        )
        api.close()
        api.settings_dict["NAME"] = nombre

    def teardown_databases(self, old_config, **kwargs):
        connections["default"].close()
        connections["duenio"].creation.destroy_test_db(self.nombre, self.verbosity)


def verificar(token):
    """Reemplaza a Firebase: `sim:<uid>:<email>[:<nombre>]`; con `simnv:`, email sin verificar."""
    prefijo, uid, email, nombre = (token.split(":") + ["", "", ""])[:4]
    if prefijo not in ("sim", "simnv") or not uid:
        raise ValueError("token inválido")
    return Identidad(uid, email or None, prefijo == "sim", nombre or None)


@dataclass(frozen=True)
class Persona:
    uid: str
    email: str
    nombre: str

    @property
    def token(self):
        return f"sim:{self.uid}:{self.email}:{self.nombre}"


def persona(alias):
    """Alguien nuevo, único en toda la base."""
    marca = uuid4().hex[:12]
    return Persona(f"uid-{alias}-{marca}", f"{alias}@{marca}.test", f"e2e-{alias}")


class Prueba(SimpleTestCase):
    """Pedidos a la API. No envuelve las pruebas en una transacción: cada pedido abre la suya, y
    hay pruebas de pedidos simultáneos."""

    databases = "__all__"
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cache.clear()
        cls.preparar()

    @classmethod
    def preparar(cls):
        """Los datos del recorrido."""

    def setUp(self):
        cache.clear()  # la cuenta del límite de pedidos
        mail.outbox.clear()

    # --- Pedidos ---

    @staticmethod
    def pedir(metodo, ruta, quien=None, datos=None, espera=None, **opciones):
        """Pide `/api/v1{ruta}`. Falla si no responde `espera` (sin indicarlo, algún 2xx).
        `opciones` van al cliente de Django: `headers`, `content_type`…"""
        cabeceras = dict(opciones.pop("headers", {}))
        if quien:
            cabeceras["Authorization"] = f"Bearer {quien.token}"
        if datos is not None and "content_type" not in opciones:
            datos, opciones["content_type"] = json.dumps(datos), "application/json"
        r = Client(raise_request_exception=False).generic(
            metodo, f"/api/v1{ruta}", datos or "", headers=cabeceras, **opciones
        )
        if r.status_code != espera if espera else not 200 <= r.status_code < 300:
            cuerpo = r.content[:600].decode(errors="replace")
            raise AssertionError(f"{metodo} {ruta}: {r.status_code} en vez de {espera or '2xx'}: {cuerpo}")
        return r

    @classmethod
    def get(cls, ruta, quien=None, **opciones):
        return cls.pedir("GET", ruta, quien, **opciones)

    @classmethod
    def post(cls, ruta, quien=None, datos=None, **opciones):
        return cls.pedir("POST", ruta, quien, datos, **opciones)

    @classmethod
    def patch(cls, ruta, quien=None, datos=None, **opciones):
        return cls.pedir("PATCH", ruta, quien, datos, **opciones)

    @classmethod
    def delete(cls, ruta, quien=None, **opciones):
        return cls.pedir("DELETE", ruta, quien, **opciones)

    @staticmethod
    def a_la_vez(*pedidos):
        """Corre las funciones en simultáneo, cada una con su conexión. Devuelve sus resultados."""

        def correr(pedido):
            try:
                return pedido()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(len(pedidos)) as hilos:
            return list(hilos.map(correr, pedidos))

    # --- Datos ---

    @classmethod
    def comercio(cls, duenio, plan="FREE", **equipo):
        """Crea el comercio de `duenio` y devuelve su id. `equipo` es {rol: persona}:
        `cls.comercio(ana, plan="PRO", EMPLEADO=beto, CONTADOR=caro)`."""
        id = cls.get("/me", duenio).json()["comercio"]["id"]
        with tenant.como_sistema():
            Comercio.objects.filter(id=id).update(plan=plan)
            for rol, quien in equipo.items():
                Usuario.todos.create(comercio_id=id, email=quien.email, rol=rol)
        for quien in equipo.values():
            cls.get("/me", quien)
        return id

    @classmethod
    def producto(cls, quien, codigo, **datos):
        """Da de alta un producto y devuelve su id."""
        datos = {
            "codigo": codigo,
            "nombre": f"Producto {codigo}",
            "precioVenta": 1000,
            "costoReposicion": 500,
            **datos,
        }
        return cls.post("/products", quien, datos, espera=201).json()["id"]

    @staticmethod
    @contextmanager
    def dentro_de(duenio):
        """Para llamar a un servicio o consultar los modelos como ese comercio."""
        with tenant.como_sistema():
            u = Usuario.todos.select_related("comercio").get(email=duenio.email)
        with tenant.como_comercio(tenant.Tenant(u.comercio_id, u.id, u.rol, u.comercio.plan)):
            yield

    # --- Simulaciones ---

    @staticmethod
    def a_las(momento):
        """Contexto con la hora fija de los cálculos (`tiempo.reloj`), en ISO 8601."""
        return mock.patch.object(tiempo, "reloj", lambda: datetime.fromisoformat(momento))

    @staticmethod
    def correo_rechazado(*direcciones):
        """Contexto en el que el proveedor rechaza los correos a esas direcciones. Los aceptados
        quedan en `django.core.mail.outbox`."""
        enviar = EmailBackend.send_messages

        def rechazar(self, correos):
            if any(set(c.to) & set(direcciones) for c in correos):
                raise OSError("rechazado por la prueba")
            return enviar(self, correos)

        return mock.patch.object(EmailBackend, "send_messages", rechazar)

    # --- Comprobaciones ---

    def assertIncluye(self, real, esperado):
        """`real` tiene al menos lo de `esperado`, también dentro de los objetos anidados."""
        self.assertEqual(_recortar(real, esperado), esperado)


def _recortar(real, esperado):
    if isinstance(real, dict) and isinstance(esperado, dict):
        return {k: _recortar(real[k], v) for k, v in esperado.items() if k in real}
    if isinstance(real, list) and isinstance(esperado, list) and len(real) == len(esperado):
        return [_recortar(r, e) for r, e in zip(real, esperado, strict=True)]
    return real
