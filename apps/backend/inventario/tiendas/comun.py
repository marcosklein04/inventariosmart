"""Lo que comparten los clientes de las tiendas. No conocen nada del inventario."""

import time
from dataclasses import dataclass
from datetime import datetime
from decimal import InvalidOperation

import requests
from django.conf import settings

REINTENTOS_429 = 4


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
    return str(valor)


def texto(valor):
    if not isinstance(valor, str) or not valor:
        raise ValueError("texto inválido")
    return valor


def llamar(metodo, url, leer, *, json=None, data=None, headers=None, auth=None):
    """(lo que devuelve `leer` con el cuerpo, la respuesta). Las llamadas van de a una: ante un 429
    se espera lo que pida la tienda. Sin seguir redirecciones: así nadie desvía un pedido a otro
    lado."""
    cabeceras = {"User-Agent": f"InventarioSmart ({settings.WEB_URL})", **(headers or {})}
    for intento in range(REINTENTOS_429 + 1):
        try:
            r = requests.request(
                metodo,
                url,
                json=json,
                data=data,
                headers=cabeceras,
                auth=auth,
                timeout=10,
                allow_redirects=False,
            )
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
        return leer(r.json()), r
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation) as exc:
        # Sin el contenido: no va al log.
        raise ErrorTienda(f"respuesta inesperada: {type(exc).__name__}", 422) from exc


def _espera(r):
    """Tienda Nube avisa en milisegundos; las demás, en segundos o nada."""
    ms = r.headers.get("x-rate-limit-reset", "")
    if ms.isdecimal():
        return min(int(ms), 10_000) / 1000
    segundos = r.headers.get("Retry-After", "")
    return min(int(segundos), 10) if segundos.isdecimal() else 1
