"""WooCommerce (API REST v3). Cada tienda es un sitio propio: no hay aplicación que registrar, el
dueño crea unas claves en su WordPress y las pega acá. Sin avisos: los pedidos se leen cada minuto.

No se usa la pantalla de autorización de WooCommerce (`wc-auth`): el enlace dice a qué comercio van
las claves, así que cualquiera podría mandarle el suyo al administrador de otra tienda."""

import html
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import quote, urlencode, urlsplit

from .. import errores
from ..calculo import redondear
from .comun import ErrorTienda, Pedido, SinAcceso, identificador, llamar, texto

CLAVE, CANAL, NOMBRE, PREFIJO = "woocommerce", "WOOCOMMERCE", "WooCommerce", "wc"
PEDIDOS_CADA = 4
# Tope de los `batch`.
VARIANTES_POR_ENVIO = 100
# Páginas de 100: la cantidad la dice la tienda, que podría no terminar nunca.
MAX_PAGINAS = 500
# Segundos para todas las llamadas de un pedido a la API, y de una vuelta de la tarea periódica.
PLAZO_PEDIDO, PLAZO_TAREA = 60, 300
RUTA_VUELTA = "/configuracion/integraciones?plataforma=woocommerce"
PAGADOS = ("processing", "completed")
SIN_PAGAR = ("pending", "on-hold")
CANCELADOS = ("cancelled", "refunded", "trash")


@dataclass(frozen=True)
class Acceso:
    # La dirección de la tienda.
    store_id: str
    clave: str
    secreto: str


def configurada():
    return True


def acceso(store_id, credenciales):
    c = json.loads(credenciales)
    return Acceso(store_id, c["key"], c["secret"])


def credenciales(clave, secreto):
    return json.dumps({"key": clave, "secret": secreto})


def por_vencer(credenciales):
    return False


def revisar_direccion(url):
    """La dirección que escribió el dueño, normalizada, si es una tienda WooCommerce pública."""
    invalida = errores.validacion(
        "Escribí la dirección de tu tienda completa, con https://.", {"url": "Dirección inválida."}
    )
    try:
        partes = urlsplit((url or "").strip())
        valida = (
            partes.scheme == "https"
            and partes.hostname
            and not (partes.username or partes.password or partes.query or partes.fragment)
            and partes.port in (None, 443)
        )
    except ValueError:
        valida = False
    if not valida:
        raise invalida
    url = f"https://{partes.hostname}{partes.path.rstrip('/')}"
    try:
        _publica(partes.hostname)
        rutas = llamar("GET", f"{url}/wp-json/", lambda r: r["namespaces"])[0]
    except (ErrorTienda, SinAcceso) as exc:
        raise errores.validacion(
            "No encontramos una tienda en esa dirección. Revisala, sin redirecciones: si tu tienda"
            " abre con www, escribila con www.",
            {"url": "Tienda no encontrada."},
        ) from exc
    if "wc/v3" not in rutas:
        raise errores.validacion(
            "En esa dirección hay un WordPress sin WooCommerce, o con la API apagada.",
            {"url": "Sin WooCommerce."},
        )
    return url


def revisar_claves(clave, secreto):
    for campo, valor, prefijo in (("clave", clave, "ck"), ("secreto", secreto, "cs")):
        if not re.fullmatch(prefijo + r"_[A-Za-z0-9]+", valor or ""):
            raise errores.validacion(
                "Pegá las dos claves que te dio WooCommerce.", {campo: f"Empieza con {prefijo}_."}
            )


def nombre(acceso):
    """También prueba las claves: el índice de WordPress no las pide."""
    _pedir(acceso, "products?per_page=1&_fields=id", lambda r: r)

    def leer(r):
        return html.unescape(str(r.get("name") or ""))[:200] or acceso.store_id[:200]

    return llamar("GET", f"{acceso.store_id}/wp-json/", leer)[0]


def variantes(acceso):
    """(producto, variante, sku, stock o None si no lo controla, depósitos). Un artículo simple es
    su propia variante."""
    campos = "id,type,sku,manage_stock,stock_quantity"
    for p in _paginar(acceso, "products", {"_fields": campos}, lambda p: p):
        producto_id = identificador(p["id"])
        if p.get("type") == "variable":
            ruta = f"products/{producto_id}/variations"
            for v in _paginar(acceso, ruta, {"_fields": campos}, lambda v: v):
                yield producto_id, identificador(v["id"]), _sku(v), _stock(v), 1
        elif p.get("type") == "simple":
            yield producto_id, producto_id, _sku(p), _stock(p), 1


def pedidos(acceso, desde):
    """Los cambiados desde `desde`; sin `desde`, los que todavía no se pagaron."""
    if desde is None:
        filtros = {"status": ",".join(SIN_PAGAR)}
    else:
        filtros = {
            "modified_after": desde.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
            "dates_are_gmt": "true",
            "orderby": "modified",
            "order": "asc",
        }
    return _paginar(acceso, "orders", filtros, _leer_pedido)


def pedido(acceso, order_id):
    """None si ya no existe."""
    try:
        return _pedir(acceso, f"orders/{quote(order_id, safe='')}", _leer_pedido)[0]
    except ErrorTienda as exc:
        if exc.status == 404:
            return None
        raise


def fijar_stock(acceso, envios):
    """Los artículos simples van juntos y las variaciones, por artículo. Devuelve las variantes que se
    actualizaron. Desde acá el stock lo controla WooCommerce, aunque antes no."""
    grupos = {}
    for producto_id, variante_id, stock in envios:
        simple = producto_id == variante_id
        ruta = "products/batch" if simple else f"products/{producto_id}/variations/batch"
        cambio = {"id": int(variante_id), "manage_stock": True, "stock_quantity": stock}
        grupos.setdefault(ruta, []).append(cambio)

    def leer(r):
        return {identificador(x["id"]) for x in r.get("update", []) if x.get("id") and "error" not in x}

    hechas = set()
    for ruta, cambios in grupos.items():
        hechas |= _pedir(acceso, ruta, leer, "POST", {"update": cambios})[0]
    return hechas


def _sku(x):
    return (x.get("sku") or "").strip()


def _stock(x):
    # "parent" en una variación: el stock es el del artículo, compartido.
    return int(x["stock_quantity"]) if x.get("manage_stock") is True else None


def _fecha(valor):
    # Las fechas "_gmt" vienen sin zona.
    return datetime.fromisoformat(valor).replace(tzinfo=UTC) if valor else None


def _leer_pedido(o):
    estado = texto(o["status"])

    def precio(x):
        # `total` ya tiene los descuentos y no los impuestos.
        total = Decimal(str(x["total"])) + Decimal(str(x.get("total_tax") or 0))
        return str(redondear(total / int(x["quantity"])))

    return Pedido(
        id=identificador(o["id"]),
        numero=identificador(o.get("number") or o["id"]),
        estado="cancelled" if estado in CANCELADOS else "open",
        pago="paid" if estado in PAGADOS else "pending" if estado in SIN_PAGAR else "voided",
        pagado_en=_fecha(o.get("date_paid_gmt")),
        creado_en=_fecha(o["date_created_gmt"]),
        actualizado_en=_fecha(o.get("date_modified_gmt") or o["date_created_gmt"]),
        lineas=[
            {
                "id": identificador(x["id"]),
                "varianteId": str(x.get("variation_id") or x.get("product_id") or ""),
                "nombre": texto(x["name"]),
                "sku": x.get("sku") or None,
                "cantidad": int(x["quantity"]),
                "precio": precio(x),
            }
            for x in o["line_items"]
            if int(x["quantity"]) > 0
        ],
    )


def _publica(host):
    """Que la tienda no apunte a la red interna del servidor."""
    # ponytail: se resuelve antes de cada llamada, no en la conexión misma; un DNS que cambie en
    # ese instante pasaría. Si importa, fijar la IP resuelta en la conexión.
    try:
        ips = {a[4][0] for a in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except (OSError, UnicodeError) as exc:
        raise ErrorTienda("la dirección no existe") from exc
    # Con cientos de direcciones, probarlas de a una tardaría minutos.
    publicas = all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in ips)
    if not 0 < len(ips) <= 16 or not publicas:
        raise ErrorTienda("la dirección no es pública")


def _pedir(acceso, ruta, leer, metodo="GET", cuerpo=None):
    _publica(urlsplit(acceso.store_id).hostname)
    url = f"{acceso.store_id}/wp-json/wc/v3/{ruta}"
    return llamar(metodo, url, leer, json=cuerpo, auth=(acceso.clave, acceso.secreto))


def _paginar(acceso, recurso, filtros, leer):
    pagina = 1
    while True:
        consulta = urlencode({**filtros, "page": pagina, "per_page": 100})
        filas, r = _pedir(acceso, f"{recurso}?{consulta}", lambda r: [leer(x) for x in r])
        yield from filas
        total = r.headers.get("X-WP-TotalPages") or "1"
        if not filas or not total.isdecimal() or pagina >= int(total):
            return
        if pagina >= MAX_PAGINAS:
            raise ErrorTienda("tiene demasiadas páginas")
        pagina += 1
