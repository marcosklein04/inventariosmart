"""Lo que comparten los clientes de las tiendas. No conocen nada del inventario."""

import json as formato
import socket
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from decimal import InvalidOperation

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

REINTENTOS_429 = 4
# Segundos que puede tardar una llamada en total, y bytes que se le aceptan.
PLAZO_LLAMADA = 30
MAX_RESPUESTA = 10 * 1024 * 1024
_vence = ContextVar("vence", default=None)


class SinAcceso(Exception):
    """Rechazó la credencial (401): la desinstalaron, la revocaron o se conectó en otro lado."""


class ErrorTienda(Exception):
    """No responde, o respondió algo que no se entiende."""

    def __init__(self, mensaje, status=None):
        super().__init__(mensaje)
        self.status = status


@dataclass(frozen=True)
class Pedido:
    """Un pedido con el vocabulario de Tienda Nube: `estado` "cancelled" u otro, y `pago` "paid",
    "partially_refunded", "pending" u otro."""

    id: str
    numero: str
    estado: str
    pago: str
    pagado_en: datetime | None
    creado_en: datetime
    actualizado_en: datetime
    # Cada una: id, varianteId, nombre, sku, cantidad y precio unitario cobrado (texto).
    lineas: list


def identificador(valor):
    if isinstance(valor, bool) or not isinstance(valor, (str, int)) or valor == "":
        raise ValueError("identificador inválido")
    if len(str(valor)) > 64:
        raise ValueError("identificador demasiado largo")
    return str(valor)


def texto(valor):
    if not isinstance(valor, str) or not valor:
        raise ValueError("texto inválido")
    return valor


@contextmanager
def plazo(segundos):
    """Tope para todas las llamadas de adentro juntas. Si hay uno dentro de otro, rige el de afuera."""
    ficha = _vence.set(_vence.get() or time.monotonic() + segundos)
    try:
        yield
    finally:
        _vence.reset(ficha)


class _ConCorte(HTTPAdapter):
    """El `timeout` de requests vuelve a empezar con cada byte que llega: una tienda que contesta de
    a poco ocuparía el hilo para siempre. Pasado PLAZO_LLAMADA se corta la conexión."""

    def __init__(self):
        super().__init__()
        self.cortes = []

    def get_connection_with_tls_context(self, *args, **kwargs):
        pool, cortes = super().get_connection_with_tls_context(*args, **kwargs), self.cortes

        class Conexion(pool.ConnectionCls):
            def connect(self):
                super().connect()
                corte = threading.Timer(PLAZO_LLAMADA, _cortar, [self.sock])
                corte.daemon = True
                corte.start()
                cortes.append(corte)

        pool.ConnectionCls = Conexion
        return pool

    def close(self):
        for corte in self.cortes:
            corte.cancel()
        super().close()


def _cortar(conexion):
    try:
        # El de `socket` y no el de `ssl`, que no se puede usar mientras otro hilo lee.
        socket.socket.shutdown(conexion, socket.SHUT_RDWR)
    except OSError:
        pass  # ya estaba cerrada


def _enviar(metodo, url, **opciones):
    """(respuesta, cuerpo)."""
    with requests.Session() as sesion:
        sesion.mount("https://", _ConCorte())
        sesion.mount("http://", _ConCorte())
        r = sesion.request(
            metodo, url, timeout=(4, 10), allow_redirects=False, stream=True, **opciones
        )
        cuerpo = bytearray()
        for parte in r.iter_content(64 * 1024):
            cuerpo += parte
            if len(cuerpo) > MAX_RESPUESTA:
                r.close()
                raise ErrorTienda("respuesta demasiado grande")
        return r, cuerpo


def llamar(metodo, url, leer, *, json=None, data=None, headers=None, auth=None):
    """(lo que devuelve `leer` con el cuerpo, la respuesta). Las llamadas van de a una: ante un 429
    se espera lo que pida la tienda. Sin seguir redirecciones: así nadie desvía un pedido a otro
    lado."""
    cabeceras = {"User-Agent": f"InventarioSmart ({settings.WEB_URL})", **(headers or {})}
    for intento in range(REINTENTOS_429 + 1):
        if _vence.get() and time.monotonic() > _vence.get():
            raise ErrorTienda("tardó demasiado")
        try:
            r, cuerpo = _enviar(metodo, url, json=json, data=data, headers=cabeceras, auth=auth)
        except requests.RequestException as exc:
            raise ErrorTienda(f"sin respuesta: {type(exc).__name__}") from exc
        if r.status_code != 429 or intento == REINTENTOS_429:
            break
        time.sleep(_espera(r))
    if r.status_code == 401:
        raise SinAcceso("credencial rechazada")
    if not 200 <= r.status_code < 300:
        raise ErrorTienda(f"respondió {r.status_code}", r.status_code)
    try:
        return leer(formato.loads(cuerpo)), r
    except (
        KeyError, TypeError, ValueError, AttributeError, InvalidOperation, RecursionError
    ) as exc:  # fmt: skip
        # Sin el contenido: no va al log.
        raise ErrorTienda(f"respuesta inesperada: {type(exc).__name__}", 422) from exc


def _espera(r):
    """Tienda Nube avisa en milisegundos; las demás, en segundos o nada."""
    ms = r.headers.get("x-rate-limit-reset", "")
    if ms.isdecimal():
        return min(int(ms), 10_000) / 1000
    segundos = r.headers.get("Retry-After", "")
    return min(int(segundos), 10) if segundos.isdecimal() else 1
