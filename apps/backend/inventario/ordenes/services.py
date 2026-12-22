"""Órdenes de compra en modo copiloto (HU-07): el sistema las redacta y el dueño las confirma. Nada
sale sin esa confirmación (RN-06)."""

import logging

from django.db import connection
from django.db.models import Max

from .. import correo, errores, tenant
from ..alertas import services as alertas
from ..api import iso
from ..calculo import alfabetico, en_pesos, redondear
from ..campos import ahora
from ..models import Alerta, Comercio, OrdenCompra, OrdenCompraItem, Producto
from ..movimientos import services as movimientos
from ..proveedores import costos, whatsapp
from ..validadores import pesos

log = logging.getLogger(__name__)


def numero_oc(numero):
    return f"OC-{numero:04d}"


def subtotal(cantidad, costo):
    return None if costo is None else redondear(cantidad * costo)


def total(items):
    """`items` son (cantidad, costo o None)."""
    return redondear(sum(cantidad * costo for cantidad, costo in items if costo is not None))


# --- Lo que devuelve la API ----------------------------------------------------------------------


def a_proveedor(p):
    return {
        "id": p.id,
        "nombre": p.nombre,
        "contacto": p.contacto,
        "email": p.email,
        "telefono": p.telefono,
        "whatsapp": whatsapp.normalizar(p.telefono),
        "canal": whatsapp.canal_de(p),
        "leadTimeDias": p.lead_time_dias,
        "confiabilidad": p.confiabilidad,
    }


def a_producto(p):
    return {"id": p.id, "codigo": p.codigo, "nombre": p.nombre, "stockActual": p.stock_actual}


def _enlace_whatsapp(o):
    """Sólo después de confirmar por WhatsApp y hasta marcarla como enviada (RN-06)."""
    if o.estado != "CONFIRMADA" or o.canal != "WHATSAPP":
        return None
    numero = whatsapp.normalizar(o.proveedor.telefono)
    return numero and whatsapp.enlace(numero, whatsapp.mensaje(o.asunto, o.texto))


def _usuario(u):
    return u and {"id": u.id, "nombre": u.nombre}


def a_resumen(o, cantidad_items):
    return {
        "id": o.id,
        "numero": numero_oc(o.numero),
        "estado": o.estado,
        "proveedor": {"id": o.proveedor_id, "nombre": o.proveedor.nombre},
        "cantidadItems": cantidad_items,
        "totalNeto": pesos(o.total_neto),
        "motivoNoEnvio": o.motivo_no_envio,
        "canal": o.canal,
        "confirmadaEn": iso(o.confirmada_en),
        "enviadaEn": iso(o.enviada_en),
        "creadoEn": iso(o.creado_en),
    }


def a_orden(o):
    return {
        "id": o.id,
        "numero": numero_oc(o.numero),
        "estado": o.estado,
        "proveedor": a_proveedor(o.proveedor),
        "items": [
            {
                "id": i.id,
                "producto": a_producto(i.producto),
                "alertaId": i.alerta_id,
                "cantidad": i.cantidad,
                "cantidadRecibida": i.cantidad_recibida,
                "costoUnitarioNeto": pesos(i.costo_unitario_neto),
                "subtotal": subtotal(i.cantidad, i.costo_unitario_neto),
            }
            for i in o.items.select_related("producto").order_by("producto__nombre", "id")
        ],
        "totalNeto": pesos(o.total_neto),
        "asunto": o.asunto,
        "texto": o.texto,
        "textoEditado": o.texto_editado,
        "notas": o.notas,
        "motivoNoEnvio": o.motivo_no_envio,
        "canal": o.canal,
        "whatsappUrl": _enlace_whatsapp(o),
        "creadaPor": _usuario(o.creada_por),
        "confirmadaPor": _usuario(o.confirmada_por),
        "confirmadaEn": iso(o.confirmada_en),
        "enviadaEn": iso(o.enviada_en),
        "enviadaA": o.enviada_a,
        "recibidaEn": iso(o.recibida_en),
        "canceladaEn": iso(o.cancelada_en),
        "creadoEn": iso(o.creado_en),
        "actualizadoEn": iso(o.actualizado_en),
    }


def obtener(id, bloquear=False):
    """Con `bloquear`, un cambio por orden a la vez: confirmar, editar y recibir no se pisan."""
    consulta = OrdenCompra.objects.select_related("proveedor", "creada_por", "confirmada_por")
    if bloquear:
        consulta = consulta.select_for_update(of=("self",))
    orden = consulta.filter(id=id).first()
    if orden is None:
        raise errores.no_encontrado("No encontramos esa orden de compra en tu comercio.")
    return orden


# --- Sugerencia ----------------------------------------------------------------------------------


def elegir_proveedor(precios):
    """El más conveniente (HU-07 criterio 1): menor costo; a igual costo, menor plazo; a igual
    plazo, mayor confiabilidad. Devuelve (precio, motivo)."""
    orden = sorted(
        precios,
        key=lambda p: (
            p.costo_neto,
            p.proveedor.lead_time_dias,
            -p.proveedor.confiabilidad,
            p.proveedor_id,
        ),
    )
    mejor = orden[0]
    if len(orden) == 1 or orden[1].costo_neto != mejor.costo_neto:
        return mejor, "MENOR_COSTO"
    if orden[1].proveedor.lead_time_dias != mejor.proveedor.lead_time_dias:
        return mejor, "MENOR_LEAD_TIME"
    return mejor, "MAYOR_CONFIABILIDAD"


def sugerir(severidad):
    """Las alertas abiertas agrupadas por proveedor (CP-07.1). Sólo lectura: no crea nada."""
    activas = alertas.listar().filter(producto__activo=True)
    if severidad == "CRITICA":
        activas = activas.filter(severidad="CRITICA")
    activas = list(activas)
    precios = costos.vigentes([a.producto_id for a in activas])

    grupos, sin_proveedor = {}, []
    for a in activas:
        producto = a.producto
        cantidad = max(1, a.cantidad_sugerida)
        base = {
            "producto": a_producto(producto),
            "alertaId": a.id,
            "severidad": a.severidad,
            "cantidad": cantidad,
        }
        principal = producto.proveedor_principal
        if producto.id in precios:
            precio, motivo = elegir_proveedor(precios[producto.id])
            proveedor, costo = precio.proveedor, precio.costo_neto
        elif principal and principal.activo:
            proveedor, motivo = principal, "PROVEEDOR_PRINCIPAL"
            costo = producto.costo_reposicion or None
        else:
            sin_proveedor.append(base)
            continue
        _, items = grupos.setdefault(proveedor.id, (proveedor, []))
        items.append(
            {
                **base,
                "diasCobertura": a.dias_cobertura,
                "costoUnitarioNeto": pesos(costo),
                "subtotal": subtotal(cantidad, costo),
                "motivoEleccion": motivo,
            }
        )
    salida = [
        {
            "proveedor": a_proveedor(proveedor),
            "items": items,
            "totalNeto": total([(i["cantidad"], i["costoUnitarioNeto"]) for i in items]),
        }
        for proveedor, items in grupos.values()
    ]
    salida.sort(key=lambda g: (-g["totalNeto"], alfabetico(g["proveedor"]["nombre"])))
    comercio = Comercio.objects.get(id=tenant.requerido().comercio_id)
    return {
        "severidad": severidad,
        "grupos": salida,
        "sinProveedor": sin_proveedor,
        "calculadasEn": iso(comercio.alertas_calculadas_en),
    }


# --- Borrador ------------------------------------------------------------------------------------


def _proveedor_valido(id):
    proveedor = costos.proveedor_del_comercio(id)
    if not proveedor.activo:
        raise errores.validacion(
            "El proveedor está dado de baja.", {"proveedorId": "Elegí un proveedor activo."}
        )
    return proveedor


def _armar_items(orden, items):
    """Los ítems con el costo vigente del proveedor; sin él, el de reposición; sin ninguno, None
    ("a confirmar"). `items` es la lista del pedido: productoId, cantidad, alertaId."""
    ids = [i["productoId"] for i in items]
    productos = Producto.objects.in_bulk(ids)
    if len(productos) != len(ids):
        raise errores.no_encontrado("Alguno de los productos no existe en tu comercio.")
    if not all(p.activo for p in productos.values()):
        raise errores.validacion(
            "Hay productos dados de baja en la orden.",
            {"items": "Quitá los productos dados de baja."},
        )
    pedidas = {i["alertaId"] for i in items if i.get("alertaId")}
    if Alerta.objects.filter(id__in=pedidas).count() != len(pedidas):
        raise errores.no_encontrado("Alguna de las alertas no existe en tu comercio.")
    ultimos = costos.ultimos_costos(orden.proveedor_id, ids)
    return [
        OrdenCompraItem(
            comercio_id=orden.comercio_id,
            orden=orden,
            producto=productos[i["productoId"]],
            alerta_id=i.get("alertaId"),
            cantidad=i["cantidad"],
            costo_unitario_neto=ultimos.get(i["productoId"])
            or productos[i["productoId"]].costo_reposicion
            or None,
        )
        for i in items
    ]


def redactar(orden, items, comercio, duenio):
    """El pedido al proveedor (HU-07 criterio 2). Determinista, sin IA: (asunto, texto)."""
    numero, proveedor = numero_oc(orden.numero), orden.proveedor

    def linea(i):
        unidades = "1 unidad" if i.cantidad == 1 else f"{i.cantidad} unidades"
        base = f"- {i.producto.codigo} · {i.producto.nombre}: {unidades}"
        costo = i.costo_unitario_neto
        if costo is None:
            return f"{base}, precio a confirmar"
        return f"{base} a {en_pesos(costo)} c/u (neto) = {en_pesos(i.cantidad * costo)}"

    dias = proveedor.lead_time_dias
    plazo = "entrega inmediata" if dias == 0 else "1 día" if dias == 1 else f"{dias} días"
    con_costo = any(i.costo_unitario_neto is not None for i in items)
    texto = [
        f"Hola {proveedor.contacto} ({proveedor.nombre}):"
        if proveedor.contacto
        else f"Hola, equipo de {proveedor.nombre}:",
        "",
        f"Les pedimos la siguiente reposición para {comercio.nombre}:",
        "",
        *(linea(i) for i in items),
        "",
        f"Total neto estimado (sin IVA): {en_pesos(orden.total_neto)}"
        if con_costo
        else "Total a confirmar según su lista vigente.",
        f"Plazo de entrega esperado: {plazo}, según lo acordado.",
        "",
        "Por favor confirmen disponibilidad y fecha de entrega respondiendo a este correo.",
        "",
        "Saludos,",
        f"{duenio.nombre} · {comercio.nombre}" if duenio.nombre else comercio.nombre,
        duenio.email,
        "",
        f"{numero} · generada con InventarioSmart",
    ]
    return f"Orden de compra {numero} · {comercio.nombre}", "\n".join(texto)


def crear(datos, usuario):
    """Borrador con número correlativo por comercio y texto generado (CP-07.2, CP-07.2b)."""
    comercio = usuario.comercio
    proveedor = _proveedor_valido(datos["proveedorId"])
    # De a una por comercio: evita dos OC-0007 con pedidos simultáneos.
    with connection.cursor() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"oc:{comercio.id}"])
    ultimo = OrdenCompra.objects.aggregate(n=Max("numero"))["n"] or 0
    orden = OrdenCompra(
        comercio=comercio,
        numero=ultimo + 1,
        proveedor=proveedor,
        notas=datos.get("notas"),
        creada_por=usuario,
    )
    items = _armar_items(orden, datos["items"])
    orden.total_neto = total([(i.cantidad, i.costo_unitario_neto) for i in items])
    orden.asunto, orden.texto = redactar(orden, items, comercio, usuario)
    orden.save()
    OrdenCompraItem.objects.bulk_create(items)
    return orden


def _exigir_borrador(orden):
    if orden.estado != "BORRADOR":
        raise errores.conflicto(
            "Sólo se puede modificar una orden en borrador.", {"estado": orden.estado}
        )


def editar(id, datos, usuario):
    """Proveedor, ítems, notas y texto de un borrador (CP-07.2, CP-07.3b)."""
    orden = obtener(id, bloquear=True)
    _exigir_borrador(orden)
    cambia_proveedor = datos.get("proveedorId", orden.proveedor_id) != orden.proveedor_id
    if cambia_proveedor:
        orden.proveedor = _proveedor_valido(datos["proveedorId"])
    items = list(orden.items.select_related("producto"))
    cambian_items = "items" in datos or cambia_proveedor
    if cambian_items:
        actuales = [
            {"productoId": i.producto_id, "cantidad": i.cantidad, "alertaId": i.alerta_id}
            for i in items
        ]
        items = _armar_items(orden, datos.get("items", actuales))
        orden.items.all().delete()
        OrdenCompraItem.objects.bulk_create(items)
        orden.total_neto = total([(i.cantidad, i.costo_unitario_neto) for i in items])
    if "notas" in datos:
        orden.notas = datos["notas"]
    # El texto del dueño manda hasta que pida regenerarlo (HU-07 criterio 2).
    regenerar = datos.get("regenerarTexto", False)
    if not regenerar and datos.keys() & {"texto", "asunto"}:
        orden.texto = datos.get("texto", orden.texto)
        orden.asunto = datos.get("asunto", orden.asunto)
        orden.texto_editado = True
    elif regenerar or (cambian_items and not orden.texto_editado):
        orden.asunto, orden.texto = redactar(orden, items, usuario.comercio, usuario)
        orden.texto_editado = False
    orden.save()
    return orden


# --- Envío y recepción ---------------------------------------------------------------------------


def confirmar(id, canal, usuario):
    """La confirmación explícita del dueño (RN-06, CP-07.4, CP-16.2). Por correo sale en el
    momento; por WhatsApp queda el enlace para que la envíe desde su teléfono."""
    orden = obtener(id, bloquear=True)
    _exigir_borrador(orden)
    proveedor = orden.proveedor
    if canal and not whatsapp.disponible(proveedor, canal):
        error = (
            f"{proveedor.nombre} no tiene email cargado."
            if canal == "EMAIL"
            else f"{proveedor.nombre} no tiene un teléfono con código de área para WhatsApp."
        )
        raise errores.validacion(error, {"canal": error})
    momento = ahora()
    orden.canal = canal or whatsapp.canal_de(proveedor)
    orden.estado = "CONFIRMADA"
    orden.confirmada_por, orden.confirmada_en = usuario, momento
    orden.motivo_no_envio = None if orden.canal else "SIN_EMAIL"
    # Por producto y no por la alerta del ítem: cubre las que aparecieron después del borrador.
    Alerta.objects.filter(
        producto_id__in=orden.items.values("producto_id"), estado__in=alertas.ABIERTAS
    ).update(
        estado="ATENDIDA",
        atendida_en=momento,
        pospuesta_hasta=None,
        actualizada_en=momento,
        orden_compra=orden,
    )
    orden.save()
    if orden.canal == "EMAIL":
        correo.usar_cupo(orden.comercio_id, 1)
        # ponytail: el correo sale con la orden bloqueada (10 s como mucho). Con más volumen, una
        # cola de envíos aparte.
        enviado = correo.enviar(
            [proveedor.email],
            responder_a=usuario.email,
            **correo.armar("orden", orden.asunto, cuerpo=orden.texto),
        )
        if enviado:
            orden.estado, orden.enviada_en, orden.enviada_a = "ENVIADA", ahora(), proveedor.email
        else:
            orden.motivo_no_envio = "ENVIO_FALLIDO"
            log.warning("Orden %s confirmada sin enviar", orden.id)
        orden.save()
    return orden


def marcar_enviada(id):
    """El dueño avisa que ya la envió (CP-16.3): el sistema no puede saber si un WhatsApp salió."""
    orden = obtener(id, bloquear=True)
    if orden.estado != "CONFIRMADA":
        raise errores.conflicto(
            "Sólo se puede marcar como enviada una orden confirmada.", {"estado": orden.estado}
        )
    por_whatsapp = orden.canal == "WHATSAPP"
    orden.estado, orden.enviada_en, orden.motivo_no_envio = "ENVIADA", ahora(), None
    orden.enviada_a = orden.proveedor.telefono if por_whatsapp else None
    orden.canal = "WHATSAPP" if por_whatsapp else "OTRO"
    orden.save()
    return orden


def _liberar_alertas(orden):
    """Cierra las alertas que atendió la orden: si el producto sigue bajo, se genera otra."""
    momento = ahora()
    Alerta.objects.filter(orden_compra=orden, estado="ATENDIDA").update(
        estado="RESUELTA", resuelta_en=momento, actualizada_en=momento
    )


def cancelar(id):
    """Pasa a CANCELADA y se conserva (CP-07.5b, CP-07.7e)."""
    orden = obtener(id, bloquear=True)
    if orden.estado in ("CANCELADA", "RECIBIDA"):
        raise errores.conflicto("La orden ya está cerrada.", {"estado": orden.estado})
    if orden.items.filter(cantidad_recibida__gt=0).exists():
        raise errores.conflicto(
            "Ya recibiste parte de esta orden. Registrá la recepción indicando que no llega nada "
            "más.",
            {"estado": orden.estado},
        )
    orden.estado, orden.cancelada_en = "CANCELADA", ahora()
    orden.save()
    _liberar_alertas(orden)
    alertas.recalcular()
    return orden


def recibir(id, datos):
    """Una entrega (CP-07.7): un INGRESO por producto recibido. Queda RECIBIDA cuando llegó todo o
    cuando el dueño avisa que no llega más."""
    orden = obtener(id, bloquear=True)
    if orden.estado not in ("CONFIRMADA", "ENVIADA"):
        raise errores.conflicto(
            "Sólo se recibe una orden confirmada o enviada.", {"estado": orden.estado}
        )
    if orden.actualizado_en != datos["actualizadoEn"]:
        raise errores.conflicto(
            "La orden cambió desde que la abriste. Revisala antes de registrar."
        )
    llego = {i["productoId"]: i["cantidad"] for i in datos["items"]}
    # Siempre en el mismo orden: dos recepciones simultáneas no se traban entre sí.
    items = list(orden.items.order_by("producto_id"))
    if llego.keys() - {i.producto_id for i in items}:
        raise errores.validacion(
            "Hay productos que no están en la orden.",
            {"items": "Sólo se reciben productos de la orden."},
        )
    for item in items:
        cantidad = llego.get(item.producto_id, 0)
        if cantidad == 0:
            continue
        movimientos.registrar(
            producto_id=item.producto_id,
            tipo="INGRESO",
            cantidad=cantidad,
            motivo="COMPRA",
            observacion=f"Recepción de {numero_oc(orden.numero)}",
        )
        item.cantidad_recibida += cantidad
        item.save(update_fields=["cantidad_recibida"])
        if datos["actualizarCostos"] and item.costo_unitario_neto is not None:
            Producto.objects.filter(id=item.producto_id).update(
                costo_reposicion=item.costo_unitario_neto, actualizado_en=ahora()
            )
    if datos["cerrar"] or all(i.cantidad_recibida >= i.cantidad for i in items):
        orden.estado, orden.recibida_en = "RECIBIDA", ahora()
        _liberar_alertas(orden)
    orden.save()
    alertas.recalcular()
    return orden
