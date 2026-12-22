"""Tiendas online (HU-20, ADR 0028): Tienda Nube, Mercado Libre y WooCommerce. Los pedidos entran
por un solo camino (`_aplicar`) y el stock sale comparando lo que hay con lo último que se le mandó a
cada tienda. Lo propio de cada plataforma está en su módulo, que acá se llama `p`.

Las llamadas a las tiendas van fuera de las transacciones: cada paso que escribe abre la suya."""

import base64
import hashlib
import hmac
import json
import logging
import os
from contextlib import contextmanager, nullcontext
from decimal import Decimal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.db import IntegrityError, connection

from .. import errores, planes, tenant, tiempo
from ..api import iso
from ..campos import ahora
from ..models import Movimiento, Producto, Tienda, TiendaPedido, TiendaVariante
from ..movimientos import services as movimientos
from ..productos.services import normalizar_codigo
from . import mercadolibre, tiendanube, woocommerce
from .comun import ErrorTienda, SinAcceso, plazo

log = logging.getLogger(__name__)
PLATAFORMAS = {p.CLAVE: p for p in (tiendanube, mercadolibre, woocommerce)}
POR_CANAL = {p.CANAL: p for p in PLATAFORMAS.values()}
# Lo que se vuelve a pedir en cada sincronización, por si un pedido entró tarde a la lista.
MARGEN = tiempo.DIA / 144
TOPE_LISTAS = 200
PAGADOS = ("paid", "partially_refunded")
SIN_PAGAR = ("pending", "authorized", "partially_paid")
SAL = "tiendas"


class Plataforma:
    """`<plataforma:p>` en las rutas: la vista recibe el módulo."""

    regex = "|".join(PLATAFORMAS)

    def to_python(self, valor):
        return PLATAFORMAS[valor]

    def to_url(self, p):
        return p.CLAVE


# --- Claves ---------------------------------------------------------------------------------------


def configurada(p):
    return bool(settings.TOKENS_KEY) and p.configurada()


def _exigir_claves(p):
    if not configurada(p):
        raise errores.servicio_no_disponible(
            f"La conexión con {p.NOMBRE} todavía no está configurada."
        )


def _cifrador():
    return AESGCM(hashlib.sha256(settings.TOKENS_KEY.encode()).digest())


def cifrar(credenciales, comercio_id):
    """El comercio queda atado al cifrado: copiado a otro, no se puede leer."""
    iv = os.urandom(12)
    cifrado = _cifrador().encrypt(iv, credenciales.encode(), str(comercio_id).encode())
    return base64.b64encode(iv + cifrado).decode()


def descifrar(cifrado, comercio_id):
    datos = base64.b64decode(cifrado)
    return _cifrador().decrypt(datos[:12], datos[12:], str(comercio_id).encode()).decode()


# --- Conexión -------------------------------------------------------------------------------------


def _tienda(p):
    with tenant.en_transaccion():
        t = Tienda.objects.filter(plataforma=p.CANAL).first()
    if t is None:
        raise errores.no_encontrado(f"Todavía no conectaste tu cuenta de {p.NOMBRE}.")
    return t


def _acceso(p, t):
    _exigir_claves(p)
    try:
        credenciales = descifrar(t.token_cifrado, t.comercio_id)
    except InvalidTag as exc:
        # Cambió TOKENS_KEY: lo guardado ya no se puede leer.
        raise SinAcceso("no se pudo leer la credencial guardada") from exc
    if p.por_vencer(credenciales):
        credenciales = _renovar(p, t)
    return p.acceso(t.store_id, credenciales)


def _renovar(p, t):
    """Con la fila bloqueada: si otro proceso ya la renovó, se usa la suya."""
    with tenant.en_transaccion():
        fila = Tienda.objects.select_for_update().get(id=t.id)
        credenciales = descifrar(fila.token_cifrado, fila.comercio_id)
        if p.por_vencer(credenciales):
            credenciales = p.renovar(credenciales)
            fila.token_cifrado = cifrar(credenciales, fila.comercio_id)
            fila.save(update_fields=["token_cifrado"])
    t.token_cifrado = fila.token_cifrado
    return credenciales


def _no_responde(p, exc):
    log.warning("%s %s", p.NOMBRE, exc)
    return errores.servicio_no_disponible(
        f"{p.NOMBRE} no está respondiendo. Probá de nuevo en unos minutos."
    )


@contextmanager
def _conexion(p):
    """(tienda, acceso) para llamar a la plataforma; sus errores salen como errores de la API."""
    t = _tienda(p)
    try:
        with _turno(p, t.comercio_id):
            yield t, _acceso(p, t)
    except SinAcceso as exc:
        with tenant.en_transaccion():
            # Sólo si nadie reconectó mientras tanto.
            Tienda.objects.filter(id=t.id, token_cifrado=t.token_cifrado).update(sin_acceso=True)
        raise errores.conflicto(
            f"{p.NOMBRE} ya no acepta la conexión. Volvé a conectar la tienda."
        ) from exc
    except ErrorTienda as exc:
        raise _no_responde(p, exc) from exc


def estados():
    """Una por plataforma, conectada o no."""
    with tenant.en_transaccion():
        tiendas = {t.plataforma: t for t in Tienda.objects.all()}
        return [_estado(p, tiendas.get(p.CANAL)) for p in PLATAFORMAS.values()]


def _estado(p, t):
    salida = {
        "plataforma": p.CLAVE,
        "configurada": configurada(p),
        "tienda": None,
        "vinculados": 0,
        "sinVincular": 0,
        "soloEnTienda": [],
        "repetidos": [],
        "diferencias": [],
        "porRevisar": [],
    }
    if t is None:
        return salida
    por_revisar = TiendaPedido.objects.filter(plataforma=p.CANAL, estado="REVISAR")
    return {
        **salida,
        "tienda": {
            "nombre": t.nombre,
            "conectadaEn": iso(t.conectada_en),
            "sincronizadaEn": iso(t.sincronizada_hasta),
            "enviaStock": t.envia_stock,
            "variosDepositos": t.varios_depositos,
            "sinAcceso": t.sin_acceso,
        },
        "vinculados": TiendaVariante.objects.filter(tienda=t).count(),
        "sinVincular": Producto.objects.filter(activo=True)
        .exclude(variantes_tienda__tienda=t)
        .count(),
        "soloEnTienda": t.solo_en_tienda,
        "repetidos": t.repetidos,
        "diferencias": []
        if t.envia_stock
        else [
            {
                "codigo": d["codigo"],
                "nombre": d["nombre"],
                "stockLocal": d["stock_local"],
                "stockTienda": d["stock_tienda"],
            }
            for d in _desfases(t, TOPE_LISTAS)
        ],
        "porRevisar": [
            {
                "id": x.id,
                "numero": x.numero,
                "motivo": x.motivo,
                "lineas": x.lineas,
                "creadoEn": iso(x.creado_en),
            }
            for x in por_revisar.order_by("-creado_en")[:TOPE_LISTAS]
        ],
    }


@contextmanager
def _turno(p, comercio_id):
    """WooCommerce corre en un servidor del comercio, que puede ser lento a propósito: cada comercio
    ocupa un solo hilo de la API, y por un rato."""
    if p is not woocommerce:
        yield
        return
    clave = f"turno:{comercio_id}"
    if not cache.add(clave, 1, 2 * woocommerce.PLAZO_TAREA):
        raise errores.conflicto("Todavía estamos hablando con tu tienda. Probá en un minuto.")
    try:
        with plazo(woocommerce.PLAZO_PEDIDO):
            yield
    finally:
        cache.delete(clave)


def url_para_conectar(p, url=None, clave=None, secreto=None):
    """La página donde sigue la conexión: la de la plataforma o, con las claves de WooCommerce, que ya
    alcanzan, la nuestra."""
    _exigir_claves(p)
    quien = tenant.requerido()
    if p is woocommerce:
        _conectar_woocommerce(quien, url, clave, secreto)
        return settings.WEB_URL.rstrip("/") + woocommerce.RUTA_VUELTA
    # La firma ata la vuelta al comercio que empezó la autorización (CP-20.1b).
    firma = signing.dumps(str(quien.comercio_id), salt=SAL)
    return p.url_de_autorizacion(f"{p.CLAVE}:{firma}")


def _conectar_woocommerce(quien, url, clave, secreto):
    woocommerce.revisar_claves(clave, secreto)
    credenciales = woocommerce.credenciales(clave, secreto)
    with _turno(woocommerce, quien.comercio_id):
        url = woocommerce.revisar_direccion(url)
        try:
            nombre = woocommerce.nombre(woocommerce.acceso(url, credenciales))
        except (SinAcceso, ErrorTienda) as exc:
            raise errores.validacion(
                "WooCommerce no aceptó las claves. Revisá que tengan permiso de lectura y escritura.",
                {"clave": "Claves rechazadas."},
            ) from exc
    # La sincronización la pide la web al volver.
    _guardar(woocommerce, quien.usuario_id, url, nombre, credenciales)


def _firma_valida(p, estado, comercio_id):
    clave, _, firma = str(estado or "").partition(":")
    try:
        return clave == p.CLAVE and signing.loads(firma, salt=SAL, max_age=600) == str(comercio_id)
    except signing.BadSignature:
        return False


def volver(p, codigo, estado):
    """Vuelta de la autorización (CP-20.1). Reconectar la misma tienda sigue donde había quedado."""
    _exigir_claves(p)
    if not hasattr(p, "canjear_codigo"):
        raise errores.no_encontrado()
    quien = tenant.requerido()
    if not _firma_valida(p, estado, quien.comercio_id):
        raise errores.validacion(
            "La autorización venció o no corresponde a tu comercio. Volvé a conectar.",
            {"state": "Autorización inválida."},
        )
    try:
        store_id, credenciales = p.canjear_codigo(codigo)
        acceso = p.acceso(store_id, credenciales)
        nombre = p.nombre(acceso)
    except (SinAcceso, ErrorTienda) as exc:
        if isinstance(exc, ErrorTienda) and (exc.status is None or exc.status >= 500):
            raise _no_responde(p, exc) from exc
        raise errores.validacion(
            f"{p.NOMBRE} no aceptó la autorización. Volvé a conectar.",
            {"code": "Autorización rechazada."},
        ) from exc
    _guardar(p, quien.usuario_id, store_id, nombre, credenciales)
    try:
        if hasattr(p, "preparar"):
            p.preparar(acceso)
        sincronizar(p)
    except Exception as exc:
        # Ya quedó conectada: la sincronización periódica sigue desde acá.
        log.warning("Tienda conectada sin terminar de sincronizar: %s", exc)


def _guardar(p, usuario_id, store_id, nombre, credenciales):
    comercio_id = tenant.requerido().comercio_id
    try:
        with tenant.en_transaccion():
            t = Tienda.objects.select_for_update().filter(plataforma=p.CANAL).first()
            if t and t.store_id != store_id:
                _borrar(p)
                t = None
            t = t or Tienda(comercio_id=comercio_id, plataforma=p.CANAL, store_id=store_id)
            t.usuario_id = usuario_id
            t.nombre, t.sin_acceso = nombre, False
            t.token_cifrado = cifrar(credenciales, comercio_id)
            t.save()
    except IntegrityError as exc:
        raise errores.conflicto(
            "Esa tienda ya está conectada a otro comercio de InventarioSmart."
        ) from exc


def desconectar(p):
    with tenant.en_transaccion():
        _borrar(p)


def _borrar(p):
    """Las ventas ya registradas y sus pedidos se conservan (CP-20.6c)."""
    TiendaPedido.objects.filter(
        plataforma=p.CANAL, estado__in=["PENDIENTE", "REVISAR"], registros=0
    ).delete()
    Tienda.objects.filter(plataforma=p.CANAL).delete()


# --- Sincronización -------------------------------------------------------------------------------


def sincronizar(p, vincular=True):
    """Vínculos, pedidos que no avisaron y stock (CP-20.2, CP-20.3e, CP-20.5b)."""
    with _conexion(p) as (t, acceso):
        if vincular:
            _vincular(p, t, acceso)
        inicio = ahora()
        if t.sincronizada_hasta is None:
            # Los que ya estaban sin pagar: reservan stock y se registran cuando se paguen.
            for pedido in p.pedidos(acceso, None):
                _aplicar(p, t, pedido)
        for pedido in p.pedidos(acceso, (t.sincronizada_hasta or t.conectada_en) - MARGEN):
            _aplicar(p, t, pedido)
        with tenant.en_transaccion():
            Tienda.objects.filter(id=t.id).update(sincronizada_hasta=inicio)
    enviar_stock(p)


def _vincular(p, t, acceso):
    """Cada producto activo con la variante de igual SKU (RN-05, CP-20.2)."""
    por_codigo, repetidos, varios_depositos = {}, {}, False
    for producto_id, variante_id, sku, stock, depositos in p.variantes(acceso):
        varios_depositos |= depositos > 1
        # Más largo que cualquier código de producto: no puede coincidir.
        if not sku or len(sku) > 64:
            continue
        codigo = normalizar_codigo(sku)
        if codigo in por_codigo:
            repetidos[codigo] = sku
        por_codigo[codigo] = (sku, producto_id, variante_id, stock)
    for codigo in repetidos:
        del por_codigo[codigo]
    with tenant.en_transaccion():
        # Dos sincronizaciones a la vez se ordenan acá.
        t = Tienda.objects.select_for_update().get(id=t.id)
        vinculos = []
        for producto in Producto.objects.filter(activo=True, codigo_normalizado__in=por_codigo):
            _, producto_id, variante_id, stock = por_codigo.pop(producto.codigo_normalizado)
            vinculos.append(
                TiendaVariante(
                    comercio_id=t.comercio_id,
                    tienda=t,
                    producto=producto,
                    tienda_producto_id=producto_id,
                    variante_id=variante_id,
                    stock_en_tienda=stock,
                )
            )
        TiendaVariante.objects.filter(tienda=t).delete()
        TiendaVariante.objects.bulk_create(vinculos)
        t.varios_depositos = varios_depositos
        t.solo_en_tienda = [sku for sku, *_ in por_codigo.values()][:TOPE_LISTAS]
        t.repetidos = list(repetidos.values())[:TOPE_LISTAS]
        t.save(update_fields=["varios_depositos", "solo_en_tienda", "repetidos"])


# --- Pedidos --------------------------------------------------------------------------------------


def registrar(p, id):
    """El botón Registrar de un pedido en revisión (CP-20.3d)."""
    with tenant.en_transaccion():
        pedido = TiendaPedido.objects.filter(id=id, plataforma=p.CANAL, estado="REVISAR").first()
    if pedido is None:
        raise errores.no_encontrado("Ese pedido ya no está para revisar.")
    _procesar(p, pedido.order_id)


def _procesar(p, order_id):
    """Lee el pedido en la tienda y lo aplica. De un aviso sólo se usa el número."""
    with _conexion(p) as (t, acceso):
        pedido = p.pedido(acceso, order_id)
        if pedido:
            _aplicar(p, t, pedido)
            return
        with tenant.en_transaccion():
            TiendaPedido.objects.filter(
                plataforma=p.CANAL,
                order_id=order_id,
                estado__in=["PENDIENTE", "REVISAR"],
                registros=0,
            ).update(estado="ANULADO", motivo="El pedido ya no existe en la tienda.")


def _aplicar(p, t, pedido):
    """Deja las ventas de acuerdo con el pedido: todo o nada, y las veces que haga falta."""
    pagado = pedido.estado != "cancelled" and pedido.pago in PAGADOS
    # Lo que se pagó antes de conectar no es una venta nueva.
    anterior = pagado and (pedido.pagado_en or pedido.creado_en) < t.conectada_en
    try:
        with _pedido(p, pedido, crear=not anterior) as fila:
            if fila:
                _decidir(p, t, fila, pedido, pagado)
    except Exception as exc:
        conocido = isinstance(exc, errores.ErrorApi)
        if not conocido:
            log.exception("No se pudo aplicar un pedido de %s", p.NOMBRE)
        with _pedido(p, pedido, crear=True) as fila:
            if fila:
                fila.estado = "REVISAR"
                fila.motivo = (
                    exc.message if conocido else "No se pudo registrar por un error inesperado."
                )[:300]
                # Si ya había ventas, quedan las líneas viejas: la próxima vez tienen que diferir.
                if fila.registros == 0:
                    fila.lineas = pedido.lineas


@contextmanager
def _pedido(p, pedido, crear):
    """La fila del pedido, bloqueada mientras se decide: los avisos llegan repetidos y
    desordenados. None si no hay nada que hacer: uno más viejo que lo ya aplicado se ignora
    (CP-20.4b)."""
    with tenant.en_transaccion():
        if crear:
            nueva = TiendaPedido(
                comercio_id=tenant.requerido().comercio_id,
                plataforma=p.CANAL,
                order_id=pedido.id,
                numero=pedido.numero,
                lineas=pedido.lineas,
                actualizado_en_tienda=pedido.actualizado_en,
            )
            TiendaPedido.objects.bulk_create([nueva], ignore_conflicts=True)
        filas = TiendaPedido.objects.select_for_update()
        fila = filas.filter(plataforma=p.CANAL, order_id=pedido.id).first()
        if fila is None or fila.actualizado_en_tienda > pedido.actualizado_en:
            yield None
            return
        yield fila
        fila.actualizado_en_tienda = pedido.actualizado_en
        fila.save()


def _huella(lineas):
    return sorted((x["id"], x["varianteId"], x["cantidad"], x["precio"]) for x in lineas)


def _decidir(p, t, fila, pedido, pagado):
    vigentes = Movimiento.objects.filter(id__in=fila.movimiento_ids, anulado_por=None)
    vigentes = list(vigentes.values_list("id", flat=True))

    def anular(motivo):
        for id in vigentes:
            movimientos.anular(id, f"{p.NOMBRE} · pedido #{pedido.numero} {motivo}")

    if pedido.estado == "cancelled":
        anular("cancelado")
        fila.estado, fila.movimiento_ids = "ANULADO", []
    elif not pagado:
        # Una venta registrada sólo se deshace si el pedido se cancela.
        if vigentes:
            return
        fila.estado = "PENDIENTE" if pedido.pago in SIN_PAGAR else "ANULADO"
    elif fila.estado == "REGISTRADO" and _huella(fila.lineas) == _huella(pedido.lineas):
        return
    else:
        anular("editado")
        fila.registros += 1
        fila.movimiento_ids = _vender(p, t, pedido, fila.registros)
        fila.estado = "REGISTRADO"
    fila.motivo, fila.lineas = None, pedido.lineas


def _vender(p, t, pedido, registros):
    producto_de = dict(
        TiendaVariante.objects.filter(
            tienda=t, variante_id__in=[x["varianteId"] for x in pedido.lineas]
        ).values_list("variante_id", "producto_id")
    )
    for x in pedido.lineas:
        if x["varianteId"] not in producto_de:
            sku = f"SKU {x['sku']}" if x["sku"] else "sin SKU"
            raise errores.conflicto(
                f"{x['nombre']} ({sku}) no está vinculado con ningún producto."
            )
    return [
        movimientos.registrar(
            producto_id=producto_de[x["varianteId"]],
            tipo="VENTA",
            cantidad=x["cantidad"],
            precio_unitario=Decimal(x["precio"]),
            canal=p.CANAL,
            observacion=f"{p.NOMBRE} · pedido #{pedido.numero}",
            fecha=min(ahora(), pedido.pagado_en or pedido.actualizado_en),
            clave=f"{p.PREFIJO}:{pedido.id}:{x['id']}:{registros}",
        ).id
        # Siempre en el mismo orden: dos pedidos con los mismos productos no se traban entre sí.
        for x in sorted(pedido.lineas, key=lambda x: producto_de[x["varianteId"]])
    ]


# --- Stock hacia la tienda ------------------------------------------------------------------------


def activar_stock(p):
    if _tienda(p).varios_depositos:
        raise errores.conflicto(
            "La tienda tiene varios depósitos: el envío de stock no está disponible."
        )
    with tenant.en_transaccion():
        Tienda.objects.filter(plataforma=p.CANAL).update(envia_stock=True)
    enviar_stock(p)


def enviar_stock(p):
    """Manda el valor absoluto de cada variante que no coincide (CP-20.5). Repetirlo no daña, y si
    la tienda no responde la diferencia sigue ahí para la próxima vez (CP-20.5b)."""
    with _conexion(p) as (t, acceso):
        if not t.envia_stock or t.varios_depositos:
            return
        with tenant.en_transaccion():
            pendientes = _desfases(t)
        faltaron = False
        for i in range(0, len(pendientes), p.VARIANTES_POR_ENVIO):
            tanda = pendientes[i : i + p.VARIANTES_POR_ENVIO]
            hechas = p.fijar_stock(
                acceso,
                [(d["tienda_producto_id"], d["variante_id"], d["stock_local"]) for d in tanda],
            )
            with tenant.en_transaccion():
                for d in tanda:
                    if d["variante_id"] in hechas:
                        TiendaVariante.objects.filter(id=d["id"]).update(
                            stock_en_tienda=d["stock_local"]
                        )
                    else:
                        faltaron = True
        if faltaron:
            raise ErrorTienda("no aceptó parte del stock")


def _desfases(t, tope=None):
    """Variantes cuyo stock en la tienda no es el que corresponde: el local menos lo pedido online
    que todavía no es una venta. No todas las plataformas dicen si descuentan al crear el pedido o
    al pagarlo; restándolo acá, el valor enviado sirve en los dos casos."""
    with connection.cursor() as c:
        c.execute(
            """
            SELECT * FROM (
              SELECT v.id, v.tienda_producto_id, v.variante_id, p.codigo, p.nombre,
                     v.stock_en_tienda AS stock_tienda,
                     GREATEST(0, p.stock_actual - COALESCE(r.cantidad, 0))::int AS stock_local
              FROM tienda_variante v
              JOIN producto p ON p.id = v.producto_id
              LEFT JOIN (
                SELECT l->>'varianteId' AS variante_id, SUM((l->>'cantidad')::int) AS cantidad
                FROM tienda_pedido o, jsonb_array_elements(o.lineas) l
                WHERE o.comercio_id = %(comercio)s AND o.plataforma = %(plataforma)s
                  AND o.estado IN ('PENDIENTE', 'REVISAR') AND cardinality(o.movimiento_ids) = 0
                GROUP BY 1
              ) r ON r.variante_id = v.variante_id
              WHERE v.tienda_id = %(tienda)s
            ) d
            WHERE d.stock_tienda IS DISTINCT FROM d.stock_local
            ORDER BY d.nombre LIMIT %(tope)s
            """,
            {"comercio": t.comercio_id, "plataforma": t.plataforma, "tienda": t.id, "tope": tope},
        )
        columnas = [col.name for col in c.description]
        return [dict(zip(columnas, fila, strict=True)) for fila in c.fetchall()]


# --- Avisos de Tienda Nube ------------------------------------------------------------------------


def _leer_aviso(cuerpo, firma):
    secreto = settings.TIENDANUBE_CLIENT_SECRET.encode()
    propia = hmac.new(secreto, cuerpo, hashlib.sha256).hexdigest()
    if not secreto or not hmac.compare_digest(propia.encode(), (firma or "").encode()):
        raise errores.no_autenticado("La firma del aviso no es válida.")
    try:
        aviso = json.loads(cuerpo)
        return str(aviso["store_id"]), str(aviso.get("event", "")), str(aviso.get("id") or "")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise errores.validacion("El aviso no tiene el formato esperado.") from exc


def recibir_aviso(cuerpo, firma):
    """Si falla, el error hace que Tienda Nube lo reintente."""
    store_id, evento, order_id = _leer_aviso(cuerpo, firma)
    if evento == "app/uninstalled":
        _dar_de_baja(store_id)
    elif evento.startswith("order/") and order_id:
        for quien, p, _ in _tiendas(plataforma=tiendanube.CANAL, store_id=store_id):
            # Sin plan PRO se ignora: al volver, la sincronización recupera los pedidos.
            if planes.plan_cumple(quien.plan, "PRO"):
                with tenant.en_nombre_de(quien):
                    _procesar(p, order_id)


def borrar_tienda(cuerpo, firma):
    """Pedido de borrar los datos de la tienda (`store/redact`)."""
    _dar_de_baja(_leer_aviso(cuerpo, firma)[0])


def _dar_de_baja(store_id):
    """El aviso puede llegar tarde: si la conexión sigue viva es que la volvieron a instalar."""
    for quien, p, _ in _tiendas(plataforma=tiendanube.CANAL, store_id=store_id):
        with tenant.en_nombre_de(quien):
            try:
                p.nombre(_acceso(p, _tienda(p)))
            except SinAcceso:
                desconectar(p)
            except ErrorTienda as exc:
                raise _no_responde(p, exc) from exc


def _tiendas(**filtros):
    """(quién, plataforma, id de la tienda) de cada tienda conectada que cumple los filtros."""
    with tenant.como_sistema():
        filas = list(Tienda.todos.select_related("comercio").filter(**filtros))
    return [
        (
            tenant.Tenant(t.comercio_id, t.usuario_id, "DUENIO", t.comercio.plan),
            POR_CANAL[t.plataforma],
            t.id,
        )
        for t in filas
    ]


# --- Tareas periódicas ----------------------------------------------------------------------------


def una_vuelta(p, vuelta):
    """Lo que le toca a una tienda en cada vuelta de 15 segundos: todo cada 10 minutos, los pedidos
    cuando la plataforma no avisa y, si no, el stock."""
    if vuelta % 40 == 0:
        sincronizar(p)
    elif vuelta % p.PEDIDOS_CADA == 0:
        sincronizar(p, vincular=False)
    else:
        enviar_stock(p)


def en_cada_tienda(tarea, pausadas):
    """`tarea(p)` en cada tienda conectada de un comercio PRO. `pausadas` es { tienda: hasta
    cuándo }: la que falla espera 5 minutos."""
    if not settings.TOKENS_KEY:
        return
    # ponytail: en serie; con cientos de tiendas, en paralelo.
    for quien, p, tienda_id in _tiendas(sin_acceso=False, comercio__plan__in=["PRO", "PREMIUM"]):
        if not p.configurada() or pausadas.get(tienda_id, tiempo.SIEMPRE) > ahora():
            continue
        try:
            tope = plazo(woocommerce.PLAZO_TAREA) if p is woocommerce else nullcontext()
            with tenant.en_nombre_de(quien), tope:
                tarea(p)
        except Exception as exc:
            pausadas[tienda_id] = ahora() + tiempo.DIA / 288
            log.warning("%s en pausa por una falla: %s", p.NOMBRE, exc)
