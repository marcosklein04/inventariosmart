"""Integración con Tienda Nube (HU-20, ADR 0028). Los pedidos entran por un solo camino (`_procesar`)
y el stock sale comparando lo que hay con lo último que se le mandó a la tienda.

Las llamadas a la tienda van fuera de las transacciones: cada paso que escribe abre la suya."""

import base64
import hashlib
import hmac
import json
import logging
import os
from contextlib import contextmanager
from decimal import Decimal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core import signing
from django.db import IntegrityError, connection

from .. import errores, planes, tenant, tiempo
from ..api import iso
from ..campos import ahora
from ..models import Movimiento, Producto, TiendaNube, TiendaNubePedido, TiendaNubeVariante
from ..movimientos import services as movimientos
from ..productos.services import normalizar_codigo
from . import api

log = logging.getLogger(__name__)
RUTA_AVISO = "/api/v1/integrations/tiendanube/webhook"
# `order/updated` llega con cada cambio del pedido, también al pagarlo y al cancelarlo.
EVENTOS = ["order/created", "order/updated", "app/uninstalled"]
# Lo que se vuelve a pedir en cada sincronización, por si un pedido entró tarde a la lista.
MARGEN = tiempo.DIA / 144
TOPE_LISTAS = 200
PAGADOS = ("paid", "partially_refunded")
SIN_PAGAR = ("pending", "authorized", "partially_paid")
SAL = "tiendanube"


# --- Claves ---------------------------------------------------------------------------------------


def configurada():
    return bool(
        settings.TIENDANUBE_APP_ID
        and settings.TIENDANUBE_CLIENT_SECRET
        and settings.TIENDANUBE_TOKEN_KEY
    )


def _exigir_claves():
    if not configurada():
        raise errores.servicio_no_disponible(
            "La conexión con Tienda Nube todavía no está configurada."
        )


def _cifrador():
    return AESGCM(hashlib.sha256(settings.TIENDANUBE_TOKEN_KEY.encode()).digest())


def cifrar(token, comercio_id):
    """El comercio queda atado al cifrado: copiado a otro, no se puede leer."""
    iv = os.urandom(12)
    cifrado = _cifrador().encrypt(iv, token.encode(), str(comercio_id).encode())
    return base64.b64encode(iv + cifrado).decode()


def descifrar(cifrado, comercio_id):
    datos = base64.b64decode(cifrado)
    return _cifrador().decrypt(datos[:12], datos[12:], str(comercio_id).encode()).decode()


# --- Conexión -------------------------------------------------------------------------------------


def _tienda():
    with tenant.en_transaccion():
        t = TiendaNube.objects.first()
    if t is None:
        raise errores.no_encontrado("Todavía no conectaste una tienda.")
    return t


def _acceso(t):
    _exigir_claves()
    try:
        return api.Acceso(t.store_id, descifrar(t.token_cifrado, t.comercio_id))
    except InvalidTag as exc:
        # Cambió TIENDANUBE_TOKEN_KEY: el token guardado ya no se puede leer.
        raise api.SinAcceso("no se pudo leer el token guardado") from exc


def _no_responde(exc):
    log.warning("Tienda Nube %s", exc)
    return errores.servicio_no_disponible(
        "Tienda Nube no está respondiendo. Probá de nuevo en unos minutos."
    )


@contextmanager
def _conexion():
    """(tienda, acceso) para llamar a la API; sus errores salen como errores de la nuestra."""
    t = _tienda()
    try:
        yield t, _acceso(t)
    except api.SinAcceso as exc:
        with tenant.en_transaccion():
            # Sólo si nadie reconectó mientras tanto.
            TiendaNube.objects.filter(id=t.id, token_cifrado=t.token_cifrado).update(
                sin_acceso=True
            )
        raise errores.conflicto(
            "Tienda Nube ya no acepta la conexión. Volvé a conectar la tienda."
        ) from exc
    except api.ErrorTienda as exc:
        raise _no_responde(exc) from exc


def estado():
    salida = {
        "configurada": configurada(),
        "tienda": None,
        "vinculados": 0,
        "sinVincular": 0,
        "soloEnTienda": [],
        "repetidos": [],
        "diferencias": [],
        "porRevisar": [],
    }
    with tenant.en_transaccion():
        t = TiendaNube.objects.first()
        if t is None:
            return salida
        por_revisar = TiendaNubePedido.objects.filter(estado="REVISAR").order_by("-creado_en")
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
            "vinculados": TiendaNubeVariante.objects.count(),
            "sinVincular": Producto.objects.filter(activo=True, variante_tienda=None).count(),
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
                for d in _desfases(TOPE_LISTAS)
            ],
            "porRevisar": [
                {
                    "id": p.id,
                    "numero": p.numero,
                    "motivo": p.motivo,
                    "lineas": p.lineas,
                    "creadoEn": iso(p.creado_en),
                }
                for p in por_revisar[:TOPE_LISTAS]
            ],
        }


def url_para_conectar():
    _exigir_claves()
    # La firma ata la vuelta al comercio que empezó la autorización (CP-20.1b).
    return api.url_de_autorizacion(
        signing.dumps(str(tenant.requerido().comercio_id), salt=SAL)
    )


def volver(codigo, firma):
    """Vuelta de la autorización (CP-20.1). Reconectar la misma tienda sigue donde había quedado."""
    _exigir_claves()
    quien = tenant.requerido()
    try:
        comercio = signing.loads(firma, salt=SAL, max_age=600)
    except signing.BadSignature:
        comercio = None
    if comercio != str(quien.comercio_id):
        raise errores.validacion(
            "La autorización venció o no corresponde a tu comercio. Volvé a conectar.",
            {"state": "Autorización inválida."},
        )
    try:
        acceso = api.canjear_codigo(codigo)
        nombre = api.nombre(acceso)
    except (api.SinAcceso, api.ErrorTienda) as exc:
        if isinstance(exc, api.ErrorTienda) and (exc.status is None or exc.status >= 500):
            raise _no_responde(exc) from exc
        raise errores.validacion(
            "Tienda Nube no aceptó la autorización. Volvé a conectar.",
            {"code": "Autorización rechazada."},
        ) from exc
    try:
        with tenant.en_transaccion():
            t = TiendaNube.objects.select_for_update().first()
            if t and t.store_id != acceso.store_id:
                _borrar()
                t = None
            t = t or TiendaNube(comercio_id=quien.comercio_id, store_id=acceso.store_id)
            t.usuario_id = quien.usuario_id
            t.nombre, t.sin_acceso = nombre, False
            t.token_cifrado = cifrar(acceso.token, quien.comercio_id)
            t.save()
    except IntegrityError as exc:
        raise errores.conflicto(
            "Esa tienda ya está conectada a otro comercio de InventarioSmart."
        ) from exc
    try:
        api.suscribir(acceso, settings.API_URL.rstrip("/") + RUTA_AVISO, EVENTOS)
        sincronizar()
    except Exception as exc:
        # Ya quedó conectada: la sincronización periódica sigue desde acá.
        log.warning("Tienda conectada sin terminar de sincronizar: %s", exc)


def desconectar():
    with tenant.en_transaccion():
        _borrar()


def _borrar():
    """Las ventas ya registradas y sus pedidos se conservan (CP-20.6c)."""
    TiendaNubePedido.objects.filter(estado__in=["PENDIENTE", "REVISAR"], registros=0).delete()
    TiendaNubeVariante.objects.all().delete()
    TiendaNube.objects.all().delete()


# --- Sincronización -------------------------------------------------------------------------------


def sincronizar():
    """Vínculos, pedidos que no avisaron y stock (CP-20.2, CP-20.3e, CP-20.5b)."""
    with _conexion() as (t, acceso):
        _vincular(t, acceso)
        inicio = ahora()
        if t.sincronizada_hasta is None:
            # Los que ya estaban sin pagar: reservan stock y se registran cuando se paguen.
            for p in api.pedidos(acceso, status="open", payment_status="pending"):
                _aplicar(t, p)
        desde = (t.sincronizada_hasta or t.conectada_en) - MARGEN
        for p in api.pedidos(acceso, updated_at_min=iso(desde)):
            _aplicar(t, p)
        with tenant.en_transaccion():
            TiendaNube.objects.filter(id=t.id).update(sincronizada_hasta=inicio)
    enviar_stock()


def _vincular(t, acceso):
    """Cada producto activo con la variante de igual SKU (RN-05, CP-20.2)."""
    por_codigo, repetidos, varios_depositos = {}, {}, False
    for producto_id, variante_id, sku, stock, depositos in api.variantes(acceso):
        varios_depositos |= depositos > 1
        if not sku:
            continue
        codigo = normalizar_codigo(sku)
        if codigo in por_codigo:
            repetidos[codigo] = sku
        por_codigo[codigo] = (sku, producto_id, variante_id, stock)
    for codigo in repetidos:
        del por_codigo[codigo]
    with tenant.en_transaccion():
        # Dos sincronizaciones a la vez se ordenan acá.
        t = TiendaNube.objects.select_for_update().get(id=t.id)
        vinculos = []
        for p in Producto.objects.filter(activo=True, codigo_normalizado__in=por_codigo):
            _, producto_id, variante_id, stock = por_codigo.pop(p.codigo_normalizado)
            vinculos.append(
                TiendaNubeVariante(
                    comercio_id=t.comercio_id,
                    producto=p,
                    tienda_producto_id=producto_id,
                    variante_id=variante_id,
                    stock_en_tienda=stock,
                )
            )
        TiendaNubeVariante.objects.all().delete()
        TiendaNubeVariante.objects.bulk_create(vinculos)
        t.varios_depositos = varios_depositos
        t.solo_en_tienda = [sku for sku, *_ in por_codigo.values()][:TOPE_LISTAS]
        t.repetidos = list(repetidos.values())[:TOPE_LISTAS]
        t.save(update_fields=["varios_depositos", "solo_en_tienda", "repetidos"])


# --- Pedidos --------------------------------------------------------------------------------------


def registrar(id):
    """El botón Registrar de un pedido en revisión (CP-20.3d)."""
    with tenant.en_transaccion():
        pedido = TiendaNubePedido.objects.filter(id=id, estado="REVISAR").first()
    if pedido is None:
        raise errores.no_encontrado("Ese pedido ya no está para revisar.")
    _procesar(pedido.order_id)


def _procesar(order_id):
    """Lee el pedido en la tienda y lo aplica. Del aviso sólo se usa el número."""
    with _conexion() as (t, acceso):
        p = api.pedido(acceso, order_id)
        if p:
            _aplicar(t, p)
            return
        with tenant.en_transaccion():
            TiendaNubePedido.objects.filter(
                order_id=order_id, estado__in=["PENDIENTE", "REVISAR"], registros=0
            ).update(estado="ANULADO", motivo="El pedido ya no existe en la tienda.")


def _aplicar(t, p):
    """Deja las ventas de acuerdo con el pedido: todo o nada, y las veces que haga falta."""
    pagado = p.estado != "cancelled" and p.pago in PAGADOS
    # Lo que se pagó antes de conectar no es una venta nueva.
    anterior = pagado and (p.pagado_en or p.creado_en) < t.conectada_en
    try:
        with _pedido(p, crear=not anterior) as fila:
            if fila:
                _decidir(fila, p, pagado)
    except Exception as exc:
        conocido = isinstance(exc, errores.ErrorApi)
        if not conocido:
            log.exception("No se pudo aplicar un pedido de Tienda Nube")
        with _pedido(p, crear=True) as fila:
            if fila:
                fila.estado = "REVISAR"
                fila.motivo = (
                    exc.message if conocido else "No se pudo registrar por un error inesperado."
                )[:300]
                # Si ya había ventas, quedan las líneas viejas: la próxima vez tienen que diferir.
                if fila.registros == 0:
                    fila.lineas = p.lineas


@contextmanager
def _pedido(p, crear):
    """La fila del pedido, bloqueada mientras se decide: los avisos llegan repetidos y
    desordenados. None si no hay nada que hacer: uno más viejo que lo ya aplicado se ignora
    (CP-20.4b)."""
    with tenant.en_transaccion():
        if crear:
            nueva = TiendaNubePedido(
                comercio_id=tenant.requerido().comercio_id,
                order_id=p.id,
                numero=p.numero,
                lineas=p.lineas,
                actualizado_en_tienda=p.actualizado_en,
            )
            TiendaNubePedido.objects.bulk_create([nueva], ignore_conflicts=True)
        fila = TiendaNubePedido.objects.select_for_update().filter(order_id=p.id).first()
        if fila is None or fila.actualizado_en_tienda > p.actualizado_en:
            yield None
            return
        yield fila
        fila.actualizado_en_tienda = p.actualizado_en
        fila.save()


def _huella(lineas):
    return sorted((x["id"], x["varianteId"], x["cantidad"], x["precio"]) for x in lineas)


def _decidir(fila, p, pagado):
    vigentes = Movimiento.objects.filter(id__in=fila.movimiento_ids, anulado_por=None)
    vigentes = list(vigentes.values_list("id", flat=True))

    def anular(motivo):
        for id in vigentes:
            movimientos.anular(id, f"Tienda Nube · pedido #{p.numero} {motivo}")

    if p.estado == "cancelled":
        anular("cancelado")
        fila.estado, fila.movimiento_ids = "ANULADO", []
    elif not pagado:
        # Una venta registrada sólo se deshace si el pedido se cancela.
        if vigentes:
            return
        fila.estado = "PENDIENTE" if p.pago in SIN_PAGAR else "ANULADO"
    elif fila.estado == "REGISTRADO" and _huella(fila.lineas) == _huella(p.lineas):
        return
    else:
        anular("editado")
        fila.registros += 1
        fila.movimiento_ids = _vender(p, fila.registros)
        fila.estado = "REGISTRADO"
    fila.motivo, fila.lineas = None, p.lineas


def _vender(p, registros):
    producto_de = dict(
        TiendaNubeVariante.objects.filter(
            variante_id__in=[x["varianteId"] for x in p.lineas]
        ).values_list("variante_id", "producto_id")
    )
    for x in p.lineas:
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
            canal="TIENDANUBE",
            observacion=f"Tienda Nube · pedido #{p.numero}",
            fecha=min(ahora(), p.pagado_en or p.actualizado_en),
            clave=f"tn:{p.id}:{x['id']}:{registros}",
        ).id
        # Siempre en el mismo orden: dos pedidos con los mismos productos no se traban entre sí.
        for x in sorted(p.lineas, key=lambda x: producto_de[x["varianteId"]])
    ]


# --- Stock hacia la tienda ------------------------------------------------------------------------


def activar_stock():
    if _tienda().varios_depositos:
        raise errores.conflicto(
            "La tienda tiene varios depósitos: el envío de stock no está disponible."
        )
    with tenant.en_transaccion():
        TiendaNube.objects.update(envia_stock=True)
    enviar_stock()


def enviar_stock():
    """Manda el valor absoluto de cada variante que no coincide (CP-20.5). Repetirlo no daña, y si
    la tienda no responde la diferencia sigue ahí para la próxima vez (CP-20.5b)."""
    with _conexion() as (t, acceso):
        if not t.envia_stock or t.varios_depositos:
            return
        with tenant.en_transaccion():
            pendientes = _desfases()
        faltaron = False
        for i in range(0, len(pendientes), api.VARIANTES_POR_ENVIO):
            tanda = pendientes[i : i + api.VARIANTES_POR_ENVIO]
            hechas = api.fijar_stock(
                acceso,
                [(d["tienda_producto_id"], d["variante_id"], d["stock_local"]) for d in tanda],
            )
            with tenant.en_transaccion():
                for d in tanda:
                    if d["variante_id"] in hechas:
                        TiendaNubeVariante.objects.filter(id=d["id"]).update(
                            stock_en_tienda=d["stock_local"]
                        )
                    else:
                        faltaron = True
        if faltaron:
            raise api.ErrorTienda("no aceptó parte del stock")


def _desfases(tope=None):
    """Variantes cuyo stock en la tienda no es el que corresponde: el local menos lo pedido online
    que todavía no es una venta. La documentación no dice si Tienda Nube descuenta al crear el
    pedido o al pagarlo; restándolo acá, el valor enviado sirve en los dos casos."""
    comercio = tenant.requerido().comercio_id
    with connection.cursor() as c:
        c.execute(
            """
            SELECT * FROM (
              SELECT v.id, v.tienda_producto_id, v.variante_id, p.codigo, p.nombre,
                     v.stock_en_tienda AS stock_tienda,
                     GREATEST(0, p.stock_actual - COALESCE(r.cantidad, 0))::int AS stock_local
              FROM tienda_nube_variante v
              JOIN producto p ON p.id = v.producto_id
              LEFT JOIN (
                SELECT l->>'varianteId' AS variante_id, SUM((l->>'cantidad')::int) AS cantidad
                FROM tienda_nube_pedido o, jsonb_array_elements(o.lineas) l
                WHERE o.comercio_id = %(comercio)s
                  AND o.estado IN ('PENDIENTE', 'REVISAR') AND cardinality(o.movimiento_ids) = 0
                GROUP BY 1
              ) r ON r.variante_id = v.variante_id
              WHERE v.comercio_id = %(comercio)s
            ) d
            WHERE d.stock_tienda IS DISTINCT FROM d.stock_local
            ORDER BY d.nombre LIMIT %(tope)s
            """,
            {"comercio": comercio, "tope": tope},
        )
        columnas = [col.name for col in c.description]
        return [dict(zip(columnas, fila, strict=True)) for fila in c.fetchall()]


# --- Avisos ---------------------------------------------------------------------------------------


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
        for quien in _tiendas(store_id=store_id):
            # Sin plan PRO se ignora: al volver, la sincronización recupera los pedidos.
            if planes.plan_cumple(quien.plan, "PRO"):
                with tenant.en_nombre_de(quien):
                    _procesar(order_id)


def borrar_tienda(cuerpo, firma):
    """Pedido de borrar los datos de la tienda (`store/redact`)."""
    _dar_de_baja(_leer_aviso(cuerpo, firma)[0])


def _dar_de_baja(store_id):
    """El aviso puede llegar tarde: si la conexión sigue viva es que la volvieron a instalar."""
    for quien in _tiendas(store_id=store_id):
        with tenant.en_nombre_de(quien):
            try:
                api.nombre(_acceso(_tienda()))
            except api.SinAcceso:
                desconectar()
            except api.ErrorTienda as exc:
                raise _no_responde(exc) from exc


def _tiendas(**filtros):
    with tenant.como_sistema():
        filas = list(TiendaNube.todos.select_related("comercio").filter(**filtros))
    return [
        tenant.Tenant(t.comercio_id, t.usuario_id, "DUENIO", t.comercio.plan) for t in filas
    ]


# --- Tareas periódicas ----------------------------------------------------------------------------


def en_cada_tienda(tarea, pausadas):
    """Recorre las tiendas conectadas de comercios PRO. `pausadas` es { comercio: hasta cuándo }: la
    que falla espera 5 minutos."""
    if not configurada():
        return
    # ponytail: en serie; con cientos de tiendas, en paralelo.
    for quien in _tiendas(sin_acceso=False, comercio__plan__in=["PRO", "PREMIUM"]):
        if pausadas.get(quien.comercio_id, tiempo.SIEMPRE) > ahora():
            continue
        try:
            with tenant.en_nombre_de(quien):
                tarea()
        except Exception as exc:
            pausadas[quien.comercio_id] = ahora() + tiempo.DIA / 288
            log.warning("Tienda Nube en pausa por una falla: %s", exc)
