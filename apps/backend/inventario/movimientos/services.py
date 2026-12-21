"""Movimientos de stock (HU-10). Todo cambio de stock pasa por `registrar` (RN-07)."""

from decimal import Decimal

from django.db import IntegrityError, transaction

from .. import errores, tenant
from ..api import iso
from ..campos import ahora
from ..models import CanalVenta, Movimiento, Producto
from ..validadores import pesos

NO_ENCONTRADO = "No encontramos ese movimiento en tu comercio."


def estado_stock(actual, seguridad):
    if actual <= 0:
        return "SIN_STOCK"
    return "BAJO" if actual <= seguridad else "OK"


def con_datos():
    return Movimiento.objects.select_related("producto", "usuario")


def filtrar(q):
    """El historial con los filtros de la pantalla (ConsultaSerializer)."""
    columnas = {
        "productoId": "producto_id",
        "tipo": "tipo",
        "desde": "fecha__gte",
        "hasta": "fecha__lte",
    }
    return con_datos().filter(**{col: q[campo] for campo, col in columnas.items() if campo in q})


def ventas(desde, hasta=None):
    """Las ventas de un período que no fueron anuladas, por la fecha del hecho."""
    consulta = Movimiento.objects.filter(tipo="VENTA", anulado_por=None, fecha__gte=desde)
    return consulta.filter(fecha__lt=hasta) if hasta else consulta


def a_movimiento(m):
    return {
        "id": m.id,
        "tipo": m.tipo,
        "producto": {
            "id": m.producto_id,
            "codigo": m.producto.codigo,
            "nombre": m.producto.nombre,
        },
        "usuario": {"id": m.usuario_id, "nombre": m.usuario.nombre},
        "cantidad": m.cantidad,
        "efectoStock": m.efecto_stock,
        "stockResultante": m.stock_resultante,
        "estadoStock": estado_stock(m.stock_resultante, m.producto.stock_seguridad),
        "precioUnitario": pesos(m.precio_unitario),
        "canal": m.canal,
        "motivo": m.motivo,
        "observacion": m.observacion,
        "fecha": iso(m.fecha),
        "corrigeAId": m.corrige_a_id,
        "anuladoPorId": m.anulado_por_id,
        "creadoEn": iso(m.creado_en),
    }


def a_venta(movimientos):
    total = sum((m.precio_unitario * m.cantidad for m in movimientos), Decimal(0))
    return {"items": [a_movimiento(m) for m in movimientos], "total": pesos(total)}


def registrar(
    *,
    producto_id,
    tipo,
    cantidad,
    motivo=None,
    observacion=None,
    fecha=None,
    corrige_a_id=None,
    clave=None,
    precio_unitario=None,
    canal=CanalVenta.LOCAL,
):
    """Registra un movimiento y deja el stock al día. Va dentro de una transacción.

    `precio_unitario` es sólo para las ventas online: lo que se cobró. Sin él, el precio de lista.
    """
    quien = tenant.requerido()
    # La fila queda bloqueada: dos ventas del mismo producto se atienden de a una.
    producto = Producto.objects.select_for_update().filter(id=producto_id).first()
    if producto is None:
        raise errores.no_encontrado("No encontramos ese producto en tu comercio.")
    if not producto.activo:
        raise errores.conflicto(
            f"{producto.nombre} está dado de baja. Reactivalo antes de registrar movimientos.",
            {"productoId": producto.id, "activo": False},
        )
    efecto = -cantidad if tipo == "VENTA" else cantidad
    resultante = producto.stock_actual + efecto
    if resultante < 0:
        raise errores.conflicto(
            f"No hay stock suficiente de {producto.nombre}: quedan {producto.stock_actual} "
            f"unidades y el movimiento resta {abs(efecto)}.",
            {"stockActual": producto.stock_actual, "cantidad": cantidad},
        )
    es_venta = tipo == "VENTA"
    if es_venta and precio_unitario is None:
        precio_unitario = producto.precio_venta
    movimiento = Movimiento.objects.create(
        comercio_id=quien.comercio_id,
        producto=producto,
        usuario_id=quien.usuario_id,
        tipo=tipo,
        cantidad=cantidad,
        efecto_stock=efecto,
        stock_resultante=resultante,
        # Fotos del momento: después no se pueden reconstruir.
        precio_unitario=precio_unitario if es_venta else None,
        costo_unitario=producto.costo_reposicion if es_venta else None,
        alicuota_iva=producto.alicuota_iva if es_venta else None,
        canal=canal,
        motivo=motivo,
        observacion=observacion,
        fecha=fecha or ahora(),
        corrige_a_id=corrige_a_id,
        clave_idempotencia=clave,
    )
    producto.stock_actual = resultante
    producto.save(update_fields=["stock_actual", "actualizado_en"])
    return movimiento


def una_sola_vez(claves, hacer):
    """Ejecuta `hacer` salvo que esas claves ya estén usadas. Devuelve (movimientos, creado)."""
    claves = [c for c in claves if c]
    previos = _por_claves(claves)
    if previos:
        return previos, False
    try:
        with transaction.atomic():
            return hacer(), True
    except (IntegrityError, errores.ErrorApi):
        # El mismo pedido dos veces a la vez: éste choca con la clave, o ya no encuentra stock
        # porque se lo llevó el otro. Se devuelve lo que quedó (CP-10.8c).
        previos = _por_claves(claves)
        if previos:
            return previos, False
        raise


def _por_claves(claves):
    if not claves:
        return []
    por_clave = {m.clave_idempotencia: m for m in con_datos().filter(clave_idempotencia__in=claves)}
    return [por_clave[c] for c in claves if c in por_clave]


def vender(items, observacion=None, fecha=None, clave=None):
    """Venta de varios productos, entera o nada (CP-10.12). Devuelve (movimientos, creado)."""
    claves = [f"{clave}:{i}" if clave else None for i in range(len(items))]

    def hacer():
        hechos = {}
        # Siempre en el mismo orden: dos ventas con los mismos productos no se bloquean entre sí.
        for i, item in sorted(enumerate(items), key=lambda par: par[1]["productoId"]):
            hechos[i] = registrar(
                producto_id=item["productoId"],
                tipo="VENTA",
                cantidad=item["cantidad"],
                observacion=observacion,
                fecha=fecha,
                clave=claves[i],
            )
        return [hechos[i] for i in range(len(items))]

    return una_sola_vez(claves, hacer)


def anular(id, observacion=None):
    """AJUSTE inverso que referencia al original (CP-10.4, RN-07)."""
    original = Movimiento.objects.select_for_update().filter(id=id).first()
    if original is None:
        raise errores.no_encontrado(NO_ENCONTRADO)
    if original.anulado_por_id:
        raise errores.conflicto(
            "Este movimiento ya fue anulado.", {"anuladoPorId": original.anulado_por_id}
        )
    if original.corrige_a_id:
        raise errores.conflicto(
            "Una anulación no se puede anular. Registrá un nuevo movimiento."
        )
    ajuste = registrar(
        producto_id=original.producto_id,
        tipo="AJUSTE",
        cantidad=-original.efecto_stock,
        motivo="ANULACION",
        observacion=observacion,
        corrige_a_id=original.id,
        canal=original.canal,
    )
    # El rol de la API sólo puede escribir esta columna.
    Movimiento.objects.filter(id=original.id).update(anulado_por=ajuste)
    return ajuste
