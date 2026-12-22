"""Tienda Nube (API 2026-11)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote, urlencode

from django.conf import settings

from ..api import iso
from ..calculo import redondear
from .comun import ErrorTienda, Pedido, identificador, llamar, texto

CLAVE, CANAL, NOMBRE, PREFIJO = "tiendanube", "TIENDANUBE", "Tienda Nube", "tn"
# Los pedidos llegan por aviso: la lectura de cada 10 minutos sólo trae los que se perdieron.
PEDIDOS_CADA = 40
# Tope de `PATCH /products/stock-price`.
VARIANTES_POR_ENVIO = 50
RUTA_AVISO = "/api/v1/integrations/tiendanube/webhook"
# `order/updated` llega con cada cambio del pedido, también al pagarlo y al cancelarlo.
EVENTOS = ["order/created", "order/updated", "app/uninstalled"]
# Sólo lo que se usa: así los datos del comprador ni siquiera llegan.
CAMPOS_PEDIDO = "id,number,status,payment_status,paid_at,created_at,updated_at,discount,products"


@dataclass(frozen=True)
class Acceso:
    store_id: str
    token: str


def configurada():
    return bool(settings.TIENDANUBE_APP_ID and settings.TIENDANUBE_CLIENT_SECRET)


def acceso(store_id, credenciales):
    return Acceso(store_id, credenciales)


def por_vencer(credenciales):
    return False


def url_de_autorizacion(estado, url=None):
    app = quote(settings.TIENDANUBE_APP_ID, safe="")
    return f"{settings.TIENDANUBE_APPS_URL}/{app}/authorize?state={quote(estado, safe='')}"


def canjear_codigo(codigo):
    """(id de la tienda, token)."""
    datos = {
        "client_id": settings.TIENDANUBE_APP_ID,
        "client_secret": settings.TIENDANUBE_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": codigo,
    }

    def leer(r):
        return identificador(r.get("user_id") or r["store_id"]), texto(r["access_token"])

    return llamar("POST", f"{settings.TIENDANUBE_APPS_URL}/authorize/token", leer, json=datos)[0]


def nombre(acceso):
    def leer(r):
        nombre = r.get("name")
        if isinstance(nombre, dict):
            nombre = next(filter(None, nombre.values()), None)
        return (nombre or r.get("original_domain") or f"Tienda {acceso.store_id}")[:200]

    return _pedir(acceso, "store?fields=name,original_domain", leer)[0]


def preparar(acceso):
    """Pide los avisos que todavía no llegan: reconectar no los duplica."""
    url = settings.API_URL.rstrip("/") + RUTA_AVISO
    actuales, _ = _pedir(
        acceso, "webhooks?per_page=200", lambda r: {(a["event"], a["url"]) for a in r}
    )
    for evento in EVENTOS:
        if (evento, url) not in actuales:
            _pedir(acceso, "webhooks", lambda r: r, "POST", {"event": evento, "url": url})


def variantes(acceso):
    """(producto_id, variante_id, sku, stock o None si es sin límite, cantidad de depósitos)."""

    def leer(p):
        return [
            (
                identificador(p["id"]),
                identificador(v["id"]),
                (v.get("sku") or "").strip(),
                None if v.get("stock") is None else int(v["stock"]),
                len(v.get("inventory_levels") or []),
            )
            for v in p["variants"]
        ]

    for producto in _paginar(acceso, "products", {"fields": "id,variants"}, leer):
        yield from producto


def pedidos(acceso, desde):
    """Los cambiados desde `desde`; sin `desde`, los abiertos sin pagar."""
    if desde is None:
        filtros = {"status": "open", "payment_status": "pending"}
    else:
        filtros = {"updated_at_min": iso(desde)}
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
        return {identificador(v["id"]) for p in r for v in p["variants"] if v["success"] is True}

    return _pedir(acceso, "products/stock-price", leer, "PATCH", cuerpo)[0]


def _leer_pedido(p):
    def linea(x):
        precio, cantidad = Decimal(str(x["price"])), int(Decimal(str(x["quantity"])))
        return x, precio, cantidad

    lineas = [x for x in map(linea, p["products"]) if x[2] > 0]
    total = sum(precio * cantidad for _, precio, cantidad in lineas)
    descuento = Decimal(str(p.get("discount") or 0))
    factor = max(Decimal(0), 1 - descuento / total) if total > 0 else Decimal(1)
    return Pedido(
        id=identificador(p["id"]),
        numero=identificador(p["number"]),
        estado=texto(p["status"]),
        pago=texto(p["payment_status"]),
        pagado_en=datetime.fromisoformat(p["paid_at"]) if p.get("paid_at") else None,
        creado_en=datetime.fromisoformat(p["created_at"]),
        actualizado_en=datetime.fromisoformat(p["updated_at"]),
        # Con el descuento del pedido repartido en proporción. El envío no es una venta.
        lineas=[
            {
                "id": identificador(x["id"]),
                "varianteId": str(x.get("variant_id") or ""),
                "nombre": texto(x["name"]),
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
        consulta = urlencode({**filtros, "page": pagina, "per_page": 200})
        try:
            filas, r = _pedir(acceso, f"{recurso}?{consulta}", lambda r: [leer(fila) for fila in r])
        except ErrorTienda as exc:
            # Una página que no existe (la lista vacía incluida) responde 404.
            if exc.status == 404:
                return
            raise
        yield from filas
        sigue, pagina = "next" in r.links, pagina + 1


def _pedir(acceso, ruta, leer, metodo="GET", cuerpo=None):
    url = f"{settings.TIENDANUBE_API_URL}/{quote(acceso.store_id, safe='')}/{ruta}"
    cabeceras = {"Authorization": f"Bearer {acceso.token}"}
    return llamar(metodo, url, leer, json=cuerpo, headers=cabeceras)
