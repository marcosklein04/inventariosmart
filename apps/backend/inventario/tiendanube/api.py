"""Cliente HTTP de Tienda Nube (API 2026-11). No conoce nada del inventario."""

import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import requests
from django.conf import settings

from ..calculo import redondear

REINTENTOS_429 = 4
# Tope de `PATCH /products/stock-price`.
VARIANTES_POR_ENVIO = 50
# Sólo lo que se usa: así los datos del comprador ni siquiera llegan.
CAMPOS_PEDIDO = "id,number,status,payment_status,paid_at,created_at,updated_at,discount,products"


class SinAcceso(Exception):
    """Rechazó el token (401): la desinstalaron o se conectó de nuevo en otro lado."""


class ErrorTienda(Exception):
    """No responde, o respondió algo que no se entiende."""

    def __init__(self, mensaje, status=None):
        super().__init__(mensaje)
        self.status = status


@dataclass(frozen=True)
class Acceso:
    store_id: str
    token: str


@dataclass(frozen=True)
class Pedido:
    id: str
    numero: str
    estado: str
    pago: str
    pagado_en: datetime | None
    creado_en: datetime
    actualizado_en: datetime
    # Con el descuento del pedido repartido en proporción. El envío no es una venta.
    lineas: list


def url_de_autorizacion(estado):
    app = quote(settings.TIENDANUBE_APP_ID, safe="")
    return f"{settings.TIENDANUBE_APPS_URL}/{app}/authorize?state={quote(estado, safe='')}"


def canjear_codigo(codigo):
    datos = {
        "client_id": settings.TIENDANUBE_APP_ID,
        "client_secret": settings.TIENDANUBE_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": codigo,
    }

    def leer(r):
        return Acceso(_id(r.get("user_id") or r["store_id"]), _texto(r["access_token"]))

    return _llamar(f"{settings.TIENDANUBE_APPS_URL}/authorize/token", leer, "POST", datos)[0]


def nombre(acceso):
    def leer(r):
        nombre = r.get("name")
        if isinstance(nombre, dict):
            nombre = next(filter(None, nombre.values()), None)
        return (nombre or r.get("original_domain") or f"Tienda {acceso.store_id}")[:200]

    return _pedir(acceso, "store?fields=name,original_domain", leer)[0]


def suscribir(acceso, url, eventos):
    """Avisa a `url` los eventos que todavía no lo hacen: reconectar no los duplica."""
    actuales, _ = _pedir(
        acceso, "webhooks?per_page=200", lambda r: {(a["event"], a["url"]) for a in r}
    )
    for evento in eventos:
        if (evento, url) not in actuales:
            _pedir(acceso, "webhooks", lambda r: r, "POST", {"event": evento, "url": url})


def variantes(acceso):
    """(producto_id, variante_id, sku, stock o None si es sin límite, cantidad de depósitos)."""

    def leer(p):
        return [
            (
                _id(p["id"]),
                _id(v["id"]),
                (v.get("sku") or "").strip(),
                None if v.get("stock") is None else int(v["stock"]),
                len(v.get("inventory_levels") or []),
            )
            for v in p["variants"]
        ]

    for producto in _paginar(acceso, "products", {"fields": "id,variants"}, leer):
        yield from producto


def pedidos(acceso, **filtros):
    return _paginar(acceso, "orders", {**filtros, "fields": CAMPOS_PEDIDO}, _leer_pedido)


def pedido(acceso, order_id):
    """None si ya no existe."""
    ruta = f"orders/{quote(order_id, safe='')}?fields={CAMPOS_PEDIDO}"
    try:
        return _pedir(acceso, ruta, _leer_pedido)[0]
    except ErrorTienda as exc:
        if exc.status == 404:
            return None
        raise


def fijar_stock(acceso, envios):
    """`envios` son hasta 50 (producto_id, variante_id, stock). Devuelve las variantes que se
    actualizaron."""
    por_producto = {}
    for producto_id, variante_id, stock in envios:
        variante = {"id": int(variante_id), "inventory_levels": [{"stock": stock}]}
        por_producto.setdefault(int(producto_id), []).append(variante)
    cuerpo = [{"id": id, "variants": lista} for id, lista in por_producto.items()]

    def leer(r):
        return {_id(v["id"]) for p in r for v in p["variants"] if v["success"] is True}

    return _pedir(acceso, "products/stock-price", leer, "PATCH", cuerpo)[0]


def _id(valor):
    if isinstance(valor, bool) or not isinstance(valor, (str, int)) or valor == "":
        raise ValueError("identificador inválido")
    return str(valor)


def _texto(valor):
    if not isinstance(valor, str) or not valor:
        raise ValueError("texto inválido")
    return valor


def _leer_pedido(p):
    def linea(x):
        precio, cantidad = Decimal(str(x["price"])), int(Decimal(str(x["quantity"])))
        return x, precio, cantidad

    lineas = [x for x in map(linea, p["products"]) if x[2] > 0]
    total = sum(precio * cantidad for _, precio, cantidad in lineas)
    descuento = Decimal(str(p.get("discount") or 0))
    factor = max(Decimal(0), 1 - descuento / total) if total > 0 else Decimal(1)
    return Pedido(
        id=_id(p["id"]),
        numero=_id(p["number"]),
        estado=_texto(p["status"]),
        pago=_texto(p["payment_status"]),
        pagado_en=datetime.fromisoformat(p["paid_at"]) if p.get("paid_at") else None,
        creado_en=datetime.fromisoformat(p["created_at"]),
        actualizado_en=datetime.fromisoformat(p["updated_at"]),
        lineas=[
            {
                "id": _id(x["id"]),
                "varianteId": str(x.get("variant_id") or ""),
                "nombre": _texto(x["name"]),
                "sku": x.get("sku"),
                "cantidad": cantidad,
                "precio": str(redondear(precio * factor)),
            }
            for x, precio, cantidad in lineas
        ],
    )


def _paginar(acceso, recurso, filtros, leer):
    pagina, sigue = 1, True
    while sigue:
        consulta = requests.compat.urlencode({**filtros, "page": pagina, "per_page": 200})
        try:
            filas, sigue = _pedir(
                acceso, f"{recurso}?{consulta}", lambda r: [leer(fila) for fila in r]
            )
        except ErrorTienda as exc:
            # Una página que no existe (la lista vacía incluida) responde 404.
            if exc.status == 404:
                return
            raise
        yield from filas
        pagina += 1


def _pedir(acceso, ruta, leer, metodo="GET", cuerpo=None):
    url = f"{settings.TIENDANUBE_API_URL}/{quote(acceso.store_id, safe='')}/{ruta}"
    return _llamar(url, leer, metodo, cuerpo, {"Authorization": f"Bearer {acceso.token}"})


def _llamar(url, leer, metodo="GET", cuerpo=None, cabeceras=None):
    """(lo que devuelve `leer` con la respuesta, si hay página siguiente). Las llamadas van de a
    una: con ráfagas de 40 y 2 por segundo alcanza con esperar ante un 429."""
    cabeceras = {"User-Agent": f"InventarioSmart ({settings.WEB_URL})", **(cabeceras or {})}
    for intento in range(REINTENTOS_429 + 1):
        try:
            r = requests.request(metodo, url, json=cuerpo, headers=cabeceras, timeout=10)
        except requests.RequestException as exc:
            raise ErrorTienda(f"sin respuesta: {type(exc).__name__}") from exc
        if r.status_code != 429 or intento == REINTENTOS_429:
            break
        espera = r.headers.get("x-rate-limit-reset", "")
        time.sleep(min(int(espera) if espera.isdecimal() else 1000, 10_000) / 1000)
    if r.status_code == 401:
        raise SinAcceso("token rechazado")
    if not r.ok:
        raise ErrorTienda(f"respondió {r.status_code}", r.status_code)
    try:
        return leer(r.json()), "next" in r.links
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation) as exc:
        # Sin el contenido: no va al log.
        raise ErrorTienda(f"respuesta inesperada: {type(exc).__name__}", 422) from exc
