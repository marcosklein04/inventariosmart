"""Mercado Libre Argentina. Sin avisos: los pedidos se leen cada minuto."""

import json
import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote, urlencode

from django.conf import settings

from ..calculo import redondear
from .comun import ErrorTienda, Pedido, SinAcceso, identificador, llamar, texto

CLAVE, CANAL, NOMBRE, PREFIJO = "mercadolibre", "MERCADOLIBRE", "Mercado Libre", "ml"
PEDIDOS_CADA = 4
VARIANTES_POR_ENVIO = 50
# Tiene que coincidir con la "URI de redirect" de la aplicación en Mercado Libre.
RUTA_VUELTA = "/configuracion/integraciones"
PAGADOS = ("paid", "partially_refunded")
SIN_PAGAR = ("confirmed", "payment_required", "payment_in_process", "partially_paid")
CANCELADOS = ("cancelled", "invalid")
# El token dura 6 horas; se renueva un rato antes.
MARGEN_TOKEN = 300


@dataclass(frozen=True)
class Acceso:
    store_id: str
    token: str


def configurada():
    return bool(settings.MERCADOLIBRE_APP_ID and settings.MERCADOLIBRE_CLIENT_SECRET)


def acceso(store_id, credenciales):
    return Acceso(store_id, json.loads(credenciales)["access"])


def url_de_autorizacion(estado, url=None):
    consulta = urlencode(
        {
            "response_type": "code",
            "client_id": settings.MERCADOLIBRE_APP_ID,
            "redirect_uri": _vuelta(),
            "state": estado,
        }
    )
    return f"{settings.MERCADOLIBRE_AUTH_URL}/authorization?{consulta}"


def canjear_codigo(codigo):
    """(id del vendedor, credenciales para guardar)."""
    return _token({"grant_type": "authorization_code", "code": codigo, "redirect_uri": _vuelta()})


def por_vencer(credenciales):
    return json.loads(credenciales)["vence"] - time.time() < MARGEN_TOKEN


def renovar(credenciales):
    """El refresh sirve una sola vez: quien llama guarda enseguida las credenciales nuevas."""
    refresh = json.loads(credenciales)["refresh"]
    return _token({"grant_type": "refresh_token", "refresh_token": refresh})[1]


def nombre(acceso):
    leer = lambda r: str(r.get("nickname") or f"Cuenta {acceso.store_id}")[:200]  # noqa: E731
    return _pedir(acceso, "users/me", leer)[0]


def variantes(acceso):
    """(publicación, variante, sku, stock, depósitos) de las publicaciones activas o pausadas. Una sin
    variaciones es su propia variante. Las de Full cuentan como otro depósito: ese stock lo maneja
    Mercado Libre."""
    # ponytail: una llamada por publicación; con miles, /items/bulk de a 20.
    for item_id in _publicaciones(acceso):
        item = _pedir(acceso, f"items/{quote(item_id)}?include_attributes=all", lambda r: r)[0]
        if item.get("status") not in ("active", "paused"):
            continue
        depositos = 2 if (item.get("shipping") or {}).get("logistic_type") == "fulfillment" else 1
        for v in item.get("variations") or [item]:
            yield item_id, identificador(v["id"]), _sku(v), int(v["available_quantity"]), depositos


def pedidos(acceso, desde):
    """Los cambiados desde `desde`; sin `desde`, los que todavía no se pagaron."""
    filtros = {"seller": acceso.store_id, "sort": "date_asc"}
    if desde is None:
        filtros["order.status"] = ",".join(SIN_PAGAR)
    else:
        filtros["order.date_last_updated.from"] = desde.isoformat(timespec="milliseconds")
    leidos = 0
    while True:
        consulta = urlencode({**filtros, "offset": leidos, "limit": 50})

        def leer(r):
            return [_leer_pedido(o) for o in r["results"]], int(r["paging"]["total"])

        filas, total = _pedir(acceso, f"orders/search?{consulta}", leer)[0]
        yield from filas
        leidos += len(filas)
        if not filas or leidos >= total:
            return


def pedido(acceso, order_id):
    """None si ya no existe."""
    try:
        return _pedir(acceso, f"orders/{quote(order_id, safe='')}", _leer_pedido)[0]
    except ErrorTienda as exc:
        if exc.status == 404:
            return None
        raise


def fijar_stock(acceso, envios):
    """Una publicación por llamada. Con variaciones hay que nombrarlas a todas: la que falta en el
    pedido, Mercado Libre la borra. Devuelve las variantes que se actualizaron."""
    por_item = {}
    for item_id, variante_id, stock in envios:
        por_item.setdefault(item_id, {})[variante_id] = stock
    hechas = set()
    for item_id, stocks in por_item.items():
        ruta = f"items/{quote(item_id)}"
        try:
            if item_id in stocks:
                cuerpo, cambian = {"available_quantity": stocks[item_id]}, {item_id}
            else:
                leer = lambda r: [identificador(v["id"]) for v in r]  # noqa: E731
                todas = _pedir(acceso, f"{ruta}/variations", leer)[0]
                cambian = stocks.keys() & set(todas)
                cuerpo = {
                    "variations": [
                        {"id": int(v), **({"available_quantity": stocks[v]} if v in cambian else {})}
                        for v in todas
                    ]
                }
            _pedir(acceso, ruta, lambda r: r, "PUT", cuerpo)
        except ErrorTienda as exc:
            # Una publicación que no acepta el cambio (cerrada, de Full) no frena a las demás.
            if exc.status is None or exc.status >= 500 or exc.status == 429:
                raise
            continue
        hechas |= cambian
    return hechas


def _sku(x):
    """El SKU va en el atributo SELLER_SKU; si no, en `seller_custom_field`."""
    for a in x.get("attributes") or []:
        if a.get("id") == "SELLER_SKU" and a.get("value_name"):
            return a["value_name"].strip()
    return (x.get("seller_custom_field") or "").strip()


def _publicaciones(acceso):
    """Todas las de la cuenta: `search_type=scan` pasa del tope de 1000."""
    consulta = {"search_type": "scan", "limit": 100}
    while True:
        ruta = f"users/{quote(acceso.store_id)}/items/search?{urlencode(consulta)}"
        r = _pedir(acceso, ruta, lambda r: r)[0]
        if not r.get("results"):
            return
        yield from map(identificador, r["results"])
        consulta["scroll_id"] = r["scroll_id"]


def _leer_pedido(o):
    estado = texto(o["status"])
    pagado = estado in PAGADOS
    return Pedido(
        id=identificador(o["id"]),
        numero=identificador(o["id"]),
        estado="cancelled" if estado in CANCELADOS else "open",
        pago=estado if pagado else "pending" if estado in SIN_PAGAR else "voided",
        pagado_en=_fecha(o.get("date_closed")) if pagado else None,
        creado_en=_fecha(o["date_created"]),
        actualizado_en=_fecha(o.get("last_updated") or o["date_created"]),
        # `unit_price` ya tiene el descuento.
        lineas=[
            {
                "id": f"{i['item']['id']}-{i['item'].get('variation_id') or 0}",
                "varianteId": identificador(i["item"].get("variation_id") or i["item"]["id"]),
                "nombre": texto(i["item"]["title"]),
                "sku": i["item"].get("seller_sku"),
                "cantidad": int(i["quantity"]),
                "precio": str(redondear(Decimal(str(i["unit_price"])))),
            }
            for i in o["order_items"]
            if int(i["quantity"]) > 0
        ],
    )


def _fecha(valor):
    return datetime.fromisoformat(valor) if valor else None


def _vuelta():
    return settings.WEB_URL.rstrip("/") + RUTA_VUELTA


def _token(datos):
    """(id del vendedor, credenciales). Un código o refresh que ya no sirve es un 400."""
    datos |= {
        "client_id": settings.MERCADOLIBRE_APP_ID,
        "client_secret": settings.MERCADOLIBRE_CLIENT_SECRET,
    }

    def leer(r):
        credenciales = {
            "access": texto(r["access_token"]),
            "refresh": texto(r["refresh_token"]),
            "vence": time.time() + int(r["expires_in"]),
        }
        return identificador(r["user_id"]), json.dumps(credenciales)

    try:
        return llamar("POST", f"{settings.MERCADOLIBRE_API_URL}/oauth/token", leer, data=datos)[0]
    except ErrorTienda as exc:
        if exc.status in (400, 403):
            raise SinAcceso("autorización rechazada") from exc
        raise


def _pedir(acceso, ruta, leer, metodo="GET", cuerpo=None):
    url = f"{settings.MERCADOLIBRE_API_URL}/{ruta}"
    cabeceras = {"Authorization": f"Bearer {acceso.token}"}
    return llamar(metodo, url, leer, json=cuerpo, headers=cabeceras)
