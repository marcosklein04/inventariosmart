"""Remarcación asistida (HU-17, RN-12). La vista previa no escribe; aplicar y deshacer son atómicos
y quedan en el historial de precios y en el lote."""

from decimal import ROUND_CEILING, Decimal

from django.db import connection

from .. import errores, tenant
from ..analisis import inflacion
from ..api import iso, sin_ceros
from ..calculo import CIEN, porcentaje, precio_neto, redondear, variacion
from ..campos import ahora
from ..models import Producto, Remarcacion, RemarcacionItem
from ..productos.services import registrar_precios

MULTIPLOS = {"NINGUNO": Decimal("0.01"), "PESO": 1, "DECENA": 10, "CENTENA": 100}
RESUMEN = {"suben": "SUBE", "bajan": "BAJA", "sinCambio": "SIN_CAMBIO", "sinDatos": "SIN_DATOS"}


def redondear_precio(precio, redondeo):
    """Hacia arriba, al múltiplo pedido. Primero a centavos: 2989,999… no sube a 3000 (CP-17.2b)."""
    multiplo = MULTIPLOS[redondeo]
    return redondear((redondear(precio) / multiplo).to_integral_value(ROUND_CEILING) * multiplo)


def _margen(precio, producto):
    # Sin costo cargado daría 100 %: no es un dato, es que falta el costo.
    if producto.costo_reposicion <= 0:
        return None
    neto = precio_neto(precio, producto.alicuota_iva)
    return porcentaje(neto - producto.costo_reposicion, neto)


def _precio_segun(datos, p, frente_a_inflacion):
    criterio = datos["criterio"]
    if criterio == "PORCENTAJE":
        return p.precio_venta * (1 + Decimal(str(datos["porcentaje"])) / 100)
    if criterio == "MARGEN_OBJETIVO":
        # Deja ese margen bruto sobre el precio neto (RN-01, RN-03).
        if p.costo_reposicion <= 0:
            return None
        neto = p.costo_reposicion / (1 - Decimal(str(datos["margen"])) / 100)
        return neto * (1 + p.alicuota_iva / CIEN)
    if frente_a_inflacion is None:
        return None
    campo = "Inflacion" if criterio == "INFLACION" else "Margen"
    return frente_a_inflacion[f"precioSugerido{campo}"]


def _calcular(p, calculado, redondeo, permitir_bajas):
    """El precio nuevo de un producto. RN-12: no baja salvo que se pida."""
    actual, salida = p.precio_venta, {"margenBrutoPctActual": _margen(p.precio_venta, p)}
    if calculado is None or calculado <= 0:
        vacios = dict.fromkeys(("precioNuevo", "variacion", "margenBrutoPctNuevo"))
        return {**salida, **vacios, "resultado": "SIN_DATOS"}
    nuevo, resultado = redondear_precio(calculado, redondeo), "SIN_CAMBIO"
    if nuevo > actual:
        resultado = "SUBE"
    elif nuevo < actual and permitir_bajas:
        resultado = "BAJA"
    else:
        nuevo = actual
    return {
        **salida,
        "precioNuevo": redondear(nuevo),
        "variacion": variacion(nuevo, actual) or redondear(0),
        "margenBrutoPctNuevo": _margen(nuevo, p),
        "resultado": resultado,
    }


def vista_previa(datos):
    criterio, estado = datos["criterio"], datos.get("estado")
    parametros = {
        c: datos[c]
        for c in ("porcentaje", "margen", "redondeo", "permitirBajas", "desde", "hasta")
        if c in datos
    }
    comparacion, por_producto = None, {}
    if criterio in ("INFLACION", "MARGEN") or estado:
        comparacion = inflacion.comparar(datos.get("desde"), datos.get("hasta"))
        por_producto = {c["producto"]["id"]: c for c in comparacion["productos"]}
        parametros |= {"desde": comparacion["desde"], "hasta": comparacion["hasta"]}

    productos = Producto.objects.filter(activo=True).order_by("nombre", "id")
    if "productoIds" in datos:
        productos = productos.filter(id__in=datos["productoIds"])
    items = []
    for p in productos:
        frente = por_producto.get(p.id)
        if estado and (frente is None or frente["estado"] != estado):
            continue
        items.append(
            {
                "producto": {"id": p.id, "codigo": p.codigo, "nombre": p.nombre},
                "precioActual": redondear(p.precio_venta),
                "costo": redondear(p.costo_reposicion),
                "alicuotaIva": sin_ceros(p.alicuota_iva),
                "estado": frente and frente["estado"],
                **_calcular(
                    p,
                    _precio_segun(datos, p, frente),
                    datos["redondeo"],
                    datos["permitirBajas"],
                ),
            }
        )
    sin_ipc = criterio == "INFLACION" and comparacion["variaciones"]["ipc"] is None
    return {
        "criterio": criterio,
        "parametros": parametros,
        "items": items,
        "resumen": {
            campo: sum(i["resultado"] == resultado for i in items)
            for campo, resultado in RESUMEN.items()
        },
        "motivo": "SIN_IPC" if sin_ipc else None,
    }


def _bloquear(ids):
    """{ id: producto }. Siempre en el mismo orden: dos remarcaciones simultáneas no se traban."""
    productos = Producto.objects.select_for_update().filter(id__in=ids).order_by("id")
    return {p.id: p for p in productos}


def _escribir(productos):
    """Una sola sentencia para miles de precios, con su fila en el historial (CP-15.2e)."""
    with connection.cursor() as c:
        c.execute(
            """
            UPDATE producto p SET precio_venta = v.precio, actualizado_en = %s
            FROM unnest(%s::uuid[], %s::numeric[]) AS v(id, precio)
            WHERE p.id = v.id AND p.comercio_id = %s
            """,
            [
                ahora(),
                [p.id for p in productos],
                [p.precio_venta for p in productos],
                tenant.requerido().comercio_id,
            ],
        )
    registrar_precios(productos, "REMARCACION")


def aplicar(datos):
    """Todo o nada (RN-12, CP-17.3): si algún precio cambió desde la vista previa, no se aplica."""
    items, quien = datos["items"], tenant.requerido()
    productos = _bloquear([i["productoId"] for i in items])
    if len(productos) != len(items):
        raise errores.no_encontrado("Alguno de los productos no existe en tu comercio.")
    # En el orden del pedido, que es el que ve quien remarca.
    pares = [(i, productos[i["productoId"]]) for i in items]
    inactivos = [p.codigo for _, p in pares if not p.activo]
    if inactivos:
        raise errores.validacion(
            "Hay productos dados de baja en la remarcación.",
            {"items": f"Quitá los productos dados de baja: {', '.join(inactivos[:5])}."},
        )
    cambiados = [p for i, p in pares if p.precio_venta != i["precioActual"]]
    if cambiados:
        cuales = (
            f"El precio de {cambiados[0].nombre}"
            if len(cambiados) == 1
            else f"El precio de {len(cambiados)} productos"
        )
        raise errores.conflicto(
            f"{cuales} cambió desde la vista previa. No se aplicó nada: volvé a calcular.",
            {
                "productos": [
                    {
                        "productoId": p.id,
                        "codigo": p.codigo,
                        "nombre": p.nombre,
                        "precioActual": redondear(p.precio_venta),
                    }
                    for p in cambiados
                ]
            },
        )
    lote = Remarcacion.objects.create(
        comercio_id=quien.comercio_id,
        usuario_id=quien.usuario_id,
        criterio=datos["criterio"],
        parametros=datos["parametros"],
        cantidad=len(items),
    )
    for i, p in pares:
        p.precio_venta = i["precioNuevo"]
    _escribir(list(productos.values()))
    RemarcacionItem.objects.bulk_create(
        RemarcacionItem(
            comercio_id=quien.comercio_id,
            remarcacion=lote,
            producto=p,
            precio_anterior=i["precioActual"],
            precio_nuevo=i["precioNuevo"],
        )
        for i, p in pares
    )
    return lote


def deshacer(id):
    """Una sola vez (CP-17.4b): vuelven al precio anterior los que siguen con el remarcado; los que
    cambiaron después no se tocan. Devuelve (lote, omitidos)."""
    lote = obtener(id, bloquear=True)
    if lote.revertido_en is not None:
        raise errores.conflicto("Esta remarcación ya se deshizo.")
    items = list(lote.items.all())
    productos = _bloquear([i.producto_id for i in items])
    revertir, omitidos = [], []
    for item in items:
        p = productos[item.producto_id]
        if p.activo and p.precio_venta == item.precio_nuevo:
            p.precio_venta = item.precio_anterior
            revertir.append(item)
            continue
        omitidos.append(
            {
                "producto": {"id": p.id, "codigo": p.codigo, "nombre": p.nombre},
                "precioActual": redondear(p.precio_venta),
                "motivo": "El precio cambió después de la remarcación."
                if p.activo
                else "Está dado de baja.",
            }
        )
    if revertir:
        _escribir([productos[i.producto_id] for i in revertir])
        lote.items.filter(id__in=[i.id for i in revertir]).update(revertido=True)
    lote.revertido_en, lote.revertido_por_id = ahora(), tenant.requerido().usuario_id
    lote.revertidos, lote.omitidos = len(revertir), len(omitidos)
    lote.save()
    return lote, omitidos


def con_datos():
    return Remarcacion.objects.select_related("usuario", "revertido_por")


def obtener(id, bloquear=False):
    consulta = con_datos().select_for_update(of=("self",)) if bloquear else con_datos()
    lote = consulta.filter(id=id).first()
    if lote is None:
        raise errores.no_encontrado("No encontramos esa remarcación en tu comercio.")
    return lote


def a_lote(lote):
    def usuario(u):
        return u and {"id": u.id, "nombre": u.nombre}

    return {
        "id": lote.id,
        "criterio": lote.criterio,
        "parametros": lote.parametros,
        "cantidad": lote.cantidad,
        "usuario": usuario(lote.usuario),
        "creadoEn": iso(lote.creado_en),
        "revertidoEn": iso(lote.revertido_en),
        "revertidoPor": usuario(lote.revertido_por),
        "revertidos": lote.revertidos,
        "omitidos": lote.omitidos,
    }


def a_detalle(lote):
    items = lote.items.select_related("producto").order_by("producto__nombre", "id")
    return {
        **a_lote(lote),
        "items": [
            {
                "producto": {
                    "id": i.producto_id,
                    "codigo": i.producto.codigo,
                    "nombre": i.producto.nombre,
                },
                "precioAnterior": redondear(i.precio_anterior),
                "precioNuevo": redondear(i.precio_nuevo),
                "revertido": i.revertido,
            }
            for i in items
        ],
    }
