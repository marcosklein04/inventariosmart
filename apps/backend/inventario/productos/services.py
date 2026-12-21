"""Catálogo de productos (HU-01) e historial de precios de venta (HU-15)."""

from django.db.models import F, Q

from .. import errores, planes, tenant
from ..api import iso, sin_ceros
from ..models import Comercio, PrecioVentaHistorial, Producto
from ..movimientos import services as movimientos
from ..proveedores import costos
from ..validadores import pesos

NO_ENCONTRADO = "No encontramos ese producto en tu comercio."

POR_ESTADO = {
    "SIN_STOCK": Q(stock_actual__lte=0),
    "BAJO": Q(stock_actual__gt=0, stock_actual__lte=F("stock_seguridad")),
    "OK": Q(stock_actual__gt=F("stock_seguridad")),
}


def normalizar_codigo(codigo):
    """El código es único por comercio sin distinguir mayúsculas (RN-05)."""
    return codigo.strip().upper()


def a_producto(p):
    principal = p.proveedor_principal
    return {
        "id": p.id,
        "codigo": p.codigo,
        "nombre": p.nombre,
        "categoria": p.categoria,
        "precioVenta": pesos(p.precio_venta),
        "alicuotaIva": sin_ceros(p.alicuota_iva),
        "costoReposicion": pesos(p.costo_reposicion),
        "stockActual": p.stock_actual,
        "stockSeguridad": p.stock_seguridad,
        "diasAnticipacionAlerta": p.dias_anticipacion_alerta,
        "estadoStock": movimientos.estado_stock(p.stock_actual, p.stock_seguridad),
        "proveedorPrincipal": principal and {"id": principal.id, "nombre": principal.nombre},
        "activo": p.activo,
        "creadoEn": iso(p.creado_en),
        "actualizadoEn": iso(p.actualizado_en),
    }


def buscar(consulta, texto):
    """Por el comienzo del código o cualquier parte del nombre."""
    if not texto:
        return consulta
    return consulta.filter(
        Q(codigo_normalizado__startswith=normalizar_codigo(texto)) | Q(nombre__icontains=texto)
    )


def filtrar(q):
    """El listado con los filtros de la pantalla (ConsultaSerializer)."""
    consulta = Producto.objects.select_related("proveedor_principal").filter(
        activo=q["activo"] == "true"
    )
    if "estado" in q:
        consulta = consulta.filter(POR_ESTADO[q["estado"]])
    return buscar(consulta, q.get("q"))


def obtener(id, bloquear=False):
    consulta = Producto.objects.select_related("proveedor_principal")
    if bloquear:
        consulta = consulta.select_for_update(of=("self",))
    producto = consulta.filter(id=id).first()
    if producto is None:
        raise errores.no_encontrado(NO_ENCONTRADO)
    return producto


def bloquear_comercio():
    """Las altas de un comercio se atienden de a una: así el límite del plan no se pasa."""
    return Comercio.objects.select_for_update().get(id=tenant.requerido().comercio_id)


def _verificar_limite(comercio):
    limite = planes.LIMITES[comercio.plan]["productos"]
    if limite is not None and Producto.objects.filter(activo=True).count() >= limite:
        raise errores.plan_requerido(
            "PRO",
            f"El plan {comercio.plan} admite hasta {limite} productos activos. "
            "Pasá al plan PRO para seguir cargando.",
        )


def _verificar_codigo_libre(normalizado):
    otro = Producto.objects.filter(codigo_normalizado=normalizado).first()
    if otro is None:
        return
    raise errores.conflicto(
        f"Ya existe un producto con el código {otro.codigo}."
        if otro.activo
        else f"El código {otro.codigo} pertenece a un producto dado de baja. "
        "Reactivalo en lugar de crear otro.",
        {"productoId": otro.id, "activo": otro.activo},
    )


def registrar_precios(productos, origen):
    """Deja constancia del precio de venta vigente de cada producto (HU-15)."""
    quien = tenant.requerido()
    PrecioVentaHistorial.objects.bulk_create(
        PrecioVentaHistorial(
            comercio_id=quien.comercio_id,
            producto_id=p.id,
            precio_venta=p.precio_venta,
            alicuota_iva=p.alicuota_iva,
            origen=origen,
            usuario_id=quien.usuario_id,
        )
        for p in productos
    )


def crear(datos):
    comercio = bloquear_comercio()
    _verificar_limite(comercio)
    normalizado = normalizar_codigo(datos["codigo"])
    _verificar_codigo_libre(normalizado)
    producto = Producto.objects.create(
        comercio=comercio,
        codigo=datos["codigo"],
        codigo_normalizado=normalizado,
        nombre=datos["nombre"],
        categoria=datos.get("categoria"),
        precio_venta=datos["precioVenta"],
        alicuota_iva=datos.get("alicuotaIva", comercio.iva_default),
        costo_reposicion=datos["costoReposicion"],
        stock_seguridad=datos["stockSeguridad"],
        dias_anticipacion_alerta=datos["diasAnticipacionAlerta"],
    )
    registrar_precios([producto], "ALTA")
    # El stock inicial entra como INGRESO: el historial de todo producto empieza ahí (CP-10.9).
    if datos["stockInicial"] > 0:
        movimientos.registrar(
            producto_id=producto.id,
            tipo="INGRESO",
            cantidad=datos["stockInicial"],
            motivo="STOCK_INICIAL",
        )
    return obtener(producto.id)


COLUMNAS = {
    "codigo": "codigo",
    "nombre": "nombre",
    "categoria": "categoria",
    "precioVenta": "precio_venta",
    "alicuotaIva": "alicuota_iva",
    "costoReposicion": "costo_reposicion",
    "stockSeguridad": "stock_seguridad",
    "diasAnticipacionAlerta": "dias_anticipacion_alerta",
    "proveedorPrincipalId": "proveedor_principal_id",
    "activo": "activo",
}


def actualizar(id, datos):
    """Edición y reactivación (CP-01.4, CP-01.5b). El stock no se toca (RN-07)."""
    # Reactivar ocupa un lugar y un código no se repite: se atienden de a una, como las altas.
    comercio = bloquear_comercio() if datos.get("activo") or "codigo" in datos else None
    producto = obtener(id, bloquear=True)
    precio_previo = (producto.precio_venta, producto.alicuota_iva)
    principal_previo = producto.proveedor_principal_id

    if "codigo" in datos:
        normalizado = normalizar_codigo(datos["codigo"])
        if normalizado != producto.codigo_normalizado:
            _verificar_codigo_libre(normalizado)
        producto.codigo_normalizado = normalizado
    if datos.get("activo") and not producto.activo:
        _verificar_limite(comercio)

    # Al cambiar de proveedor principal, el costo pasa al último que informó (RN-08), salvo que el
    # mismo pedido traiga un costo.
    principal_id = datos.get("proveedorPrincipalId", principal_previo)
    principal = costos.proveedor_del_comercio(principal_id) if principal_id else None
    if principal and principal.id != principal_previo:
        if not principal.activo:
            raise errores.conflicto(
                f"{principal.nombre} está dado de baja. "
                "Reactivalo para usarlo como proveedor principal.",
                {"proveedorId": principal.id, "activo": False},
            )
        if "costoReposicion" not in datos:
            ultimo = costos.ultimos_costos(principal.id, [producto.id])
            producto.costo_reposicion = ultimo.get(producto.id, producto.costo_reposicion)

    for campo, valor in datos.items():
        setattr(producto, COLUMNAS[campo], valor)
    producto.save()

    # Un costo editado a mano queda en el historial del proveedor principal (CP-02.5e).
    if "costoReposicion" in datos and principal and principal.activo:
        costos.registrar(principal.id, {producto.id: datos["costoReposicion"]}, "MANUAL")
    if (producto.precio_venta, producto.alicuota_iva) != precio_previo:
        registrar_precios([producto], "EDICION")
    return obtener(producto.id)


def dar_de_baja(id):
    """Baja lógica (CP-01.5): conserva código e historial."""
    producto = obtener(id, bloquear=True)
    producto.activo = False
    producto.save(update_fields=["activo", "actualizado_en"])
    return producto
