"""Historial de costos y regla RN-08: el costo de un producto sigue a la última lista de su
proveedor principal."""

from .. import errores, tenant
from ..api import iso
from ..campos import ahora
from ..models import PrecioProveedor, Producto, Proveedor
from ..validadores import pesos


def con_datos():
    return PrecioProveedor.objects.select_related("producto", "proveedor", "usuario")


def a_precio(p):
    return {
        "id": p.id,
        "producto": {
            "id": p.producto_id,
            "codigo": p.producto.codigo,
            "nombre": p.producto.nombre,
        },
        "proveedor": {"id": p.proveedor_id, "nombre": p.proveedor.nombre},
        "costoNeto": pesos(p.costo_neto),
        "vigenteDesde": iso(p.vigente_desde),
        "origen": p.origen,
        "loteId": p.lote_id,
        "usuario": {"id": p.usuario_id, "nombre": p.usuario.nombre},
        "creadoEn": iso(p.creado_en),
    }


def proveedor_del_comercio(id):
    proveedor = Proveedor.objects.filter(id=id).first()
    if proveedor is None:
        raise errores.no_encontrado("No encontramos ese proveedor en tu comercio.")
    return proveedor


def proveedor_activo(id):
    proveedor = proveedor_del_comercio(id)
    if not proveedor.activo:
        raise errores.conflicto(
            f"{proveedor.nombre} está dado de baja. Reactivalo antes de cargar costos.",
            {"proveedorId": proveedor.id, "activo": False},
        )
    return proveedor


def ultimos_costos(proveedor_id, productos_ids):
    """Último costo que informó ese proveedor: { producto_id: costo }."""
    filas = (
        PrecioProveedor.objects.filter(proveedor_id=proveedor_id, producto_id__in=productos_ids)
        .order_by("producto_id", "-vigente_desde", "-creado_en")
        .distinct("producto_id")
    )
    return dict(filas.values_list("producto_id", "costo_neto"))


def vigentes(productos_ids=None):
    """El último costo de cada proveedor activo por producto: { producto_id: [PrecioProveedor] }."""
    consulta = PrecioProveedor.objects.order_by(
        "proveedor_id", "producto_id", "-vigente_desde", "-creado_en"
    ).distinct("proveedor_id", "producto_id")
    if productos_ids is not None:
        consulta = consulta.filter(producto_id__in=productos_ids)
    activos = Proveedor.objects.filter(activo=True).in_bulk()
    por_producto = {}
    for precio in consulta:
        if precio.proveedor_id in activos:
            precio.proveedor = activos[precio.proveedor_id]
            por_producto.setdefault(precio.producto_id, []).append(precio)
    return por_producto


def registrar(proveedor_id, costos, origen, lote_id=None, vigente_desde=None):
    """`costos` es { producto_id: costo }. Devuelve (filas, cuántos productos cambiaron de costo)."""
    quien = tenant.requerido()
    proveedor = proveedor_activo(proveedor_id)
    # Bloqueados siempre en el mismo orden: importaciones y ediciones se atienden de a una.
    productos = list(
        Producto.objects.select_for_update().filter(id__in=costos).order_by("id")
    )
    if len(productos) != len(costos):
        raise errores.no_encontrado("Alguno de los productos no existe en tu comercio.")

    ultima_vigencia = dict(
        PrecioProveedor.objects.filter(proveedor=proveedor, producto_id__in=costos)
        .order_by("producto_id", "-vigente_desde")
        .distinct("producto_id")
        .values_list("producto_id", "vigente_desde")
    )
    vigente_desde = vigente_desde or ahora()
    filas = PrecioProveedor.objects.bulk_create(
        PrecioProveedor(
            comercio_id=quien.comercio_id,
            producto_id=producto_id,
            proveedor=proveedor,
            costo_neto=costo,
            vigente_desde=vigente_desde,
            origen=origen,
            lote_id=lote_id,
            usuario_id=quien.usuario_id,
        )
        for producto_id, costo in costos.items()
    )

    cambian = []
    for producto in productos:
        es_ultima = vigente_desde >= ultima_vigencia.get(producto.id, vigente_desde)
        sin_principal = producto.proveedor_principal_id is None
        if sin_principal or (producto.proveedor_principal_id == proveedor.id and es_ultima):
            producto.proveedor_principal = proveedor
            producto.costo_reposicion = costos[producto.id]
            producto.actualizado_en = ahora()
            cambian.append(producto)
    Producto.objects.bulk_update(
        cambian, ["proveedor_principal", "costo_reposicion", "actualizado_en"], batch_size=1000
    )
    creadas = con_datos().filter(id__in=[f.id for f in filas])
    return list(creadas.order_by("producto__nombre", "producto_id")), len(cambian)
