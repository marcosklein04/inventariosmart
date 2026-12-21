"""Precios y costos propios frente a la inflación (HU-15, RF-16; RN-01, RN-08, RN-11)."""

from django.db import connection
from django.db.models import Sum

from .. import errores, tenant, tiempo
from ..api import iso
from ..calculo import CIEN, alfabetico, redondear, variacion
from ..indicadores import services as indicadores
from ..movimientos.services import ventas

MESES_MAX = 24
MUY_LARGO = f"El período no puede superar los {MESES_MAX} meses."


def variacion_real(nominal, referencia):
    """RN-11: cuánto se movió algo descontando la referencia. None si falta algún dato."""
    if nominal is None or referencia is None or referencia <= -100:
        return None
    return redondear(((1 + nominal / CIEN) / (1 + referencia / CIEN) - 1) * 100)


def indice_base_100(valores):
    """Base 100 en el primer valor positivo; lo anterior y lo que falta quedan en None."""
    base, serie = None, []
    for v in valores:
        if base is None and v is not None and v > 0:
            base = v
        serie.append(None if base is None or v is None else redondear(v / base * 100))
    return serie


def variacion_serie(serie):
    valores = [v for v in serie if v is not None]
    return variacion(valores[-1], valores[0]) if len(valores) >= 2 else None


def _variacion_completa(serie):
    """La del IPC sólo vale si hay dato del primer y del último mes."""
    return None if None in (serie[0], serie[-1]) else variacion_serie(serie)


def estado_precio(real):
    """RN-11: alineado si la variación real queda dentro de ±2 %."""
    if real is None:
        return None
    return "ATRASADO" if real < -2 else "ADELANTADO" if real > 2 else "ALINEADO"


def _periodo(desde, hasta, ultimo_ipc):
    """Hasta el último mes con IPC (sale con un mes de rezago); por defecto, seis meses."""
    tope = ultimo_ipc or tiempo.sumar_meses(tiempo.mes_actual(), -1)
    pedido = (desde, hasta)
    hasta = min(hasta or tope, tope)
    desde = min(desde or tiempo.sumar_meses(hasta, -5), hasta)
    if tiempo.meses_entre(desde, hasta) + 1 > MESES_MAX:
        raise errores.validacion(MUY_LARGO, {"desde": MUY_LARGO})
    recortado = any(p and p != usado for p, usado in zip(pedido, (desde, hasta), strict=True))
    return desde, hasta, recortado


def _filas(meses):
    """Cada producto activo con su precio y su costo al cierre de cada mes. Antes del primer dato
    conocido vale ese primer dato."""
    comercio = tenant.requerido().comercio_id
    cierres = [tiempo.rango_del_mes(m)[1] for m in meses]
    with connection.cursor() as c:
        # Cada cierre se busca por índice; con estadísticas viejas el planificador puede preferir
        # recorrer la tabla entera cada vez.
        c.execute("SET LOCAL enable_seqscan = off")
        c.execute(
            """
            WITH prod AS MATERIALIZED (
              SELECT p.id, p.codigo, p.nombre, p.precio_venta, p.costo_reposicion,
                     p.proveedor_principal_id,
                     COALESCE((SELECT min(h.vigente_desde) FROM precio_venta_historial h
                                WHERE h.comercio_id = %(comercio)s AND h.producto_id = p.id),
                              p.creado_en) AS datos_desde
              FROM producto p WHERE p.comercio_id = %(comercio)s AND p.activo
            )
            SELECT prod.id, prod.codigo, prod.nombre, prod.datos_desde,
              array_agg(COALESCE(
                (SELECT h.precio_venta FROM precio_venta_historial h
                  WHERE h.comercio_id = %(comercio)s AND h.producto_id = prod.id
                    AND h.vigente_desde < c.cierre
                  ORDER BY h.vigente_desde DESC, h.id DESC LIMIT 1),
                (SELECT h.precio_venta FROM precio_venta_historial h
                  WHERE h.comercio_id = %(comercio)s AND h.producto_id = prod.id
                  ORDER BY h.vigente_desde, h.id LIMIT 1),
                prod.precio_venta) ORDER BY c.n),
              array_agg(CASE WHEN prod.proveedor_principal_id IS NULL THEN prod.costo_reposicion
              ELSE COALESCE(
                (SELECT pp.costo_neto FROM precio_proveedor pp
                  WHERE pp.comercio_id = %(comercio)s
                    AND pp.proveedor_id = prod.proveedor_principal_id
                    AND pp.producto_id = prod.id AND pp.vigente_desde < c.cierre
                  ORDER BY pp.vigente_desde DESC, pp.creado_en DESC LIMIT 1),
                (SELECT pp.costo_neto FROM precio_proveedor pp
                  WHERE pp.comercio_id = %(comercio)s
                    AND pp.proveedor_id = prod.proveedor_principal_id
                    AND pp.producto_id = prod.id
                  ORDER BY pp.vigente_desde, pp.creado_en LIMIT 1),
                prod.costo_reposicion) END ORDER BY c.n)
            FROM prod CROSS JOIN unnest(%(cierres)s::timestamptz[]) WITH ORDINALITY AS c(cierre, n)
            GROUP BY prod.id, prod.codigo, prod.nombre, prod.datos_desde
            """,
            {"comercio": comercio, "cierres": cierres},
        )
        filas = c.fetchall()
        c.execute("SET LOCAL enable_seqscan = on")
    vendidas = dict(
        ventas(tiempo.inicio_de_mes(meses[0]), cierres[-1])
        .values("producto_id")
        .annotate(unidades=Sum("cantidad"))
        .values_list("producto_id", "unidades")
    )
    return [(*f, vendidas.get(f[0], 0)) for f in filas]


def _comparar(fila, ipc):
    id, codigo, nombre, datos_desde, precios, costos, unidades = fila
    precio, costo = precios[0], costos[0]
    variacion_precio = variacion(precios[-1], precio)
    real = variacion_real(variacion_precio, ipc)
    return {
        "producto": {"id": id, "codigo": codigo, "nombre": nombre},
        "unidadesVendidas": unidades,
        "precioInicial": redondear(precio),
        "precioFinal": redondear(precios[-1]),
        "costoInicial": redondear(costo),
        "costoFinal": redondear(costos[-1]),
        "variacionPrecio": variacion_precio,
        # Sin costo inicial no hay base: el costo se toma como constante.
        "variacionCosto": variacion(costos[-1], costo) or redondear(0),
        "variacionReal": real,
        "estado": estado_precio(real),
        "precioSugeridoInflacion": None if ipc is None else redondear(precio * (1 + ipc / CIEN)),
        # Sostiene el margen del inicio: el precio acompaña al costo en la misma proporción.
        "precioSugeridoMargen": redondear(precio * costos[-1] / costo if costo > 0 else precio),
        "datosDesde": iso(datos_desde),
    }


def comparar(desde=None, hasta=None):
    indicadores.actualizar()
    general, bienes = indicadores.ipc_mensual()
    desde, hasta, recortado = _periodo(desde, hasta, next(reversed(general), None))
    meses = [
        tiempo.sumar_meses(desde, i) for i in range(tiempo.meses_entre(desde, hasta) + 1)
    ]
    filas = _filas(meses)
    # Canasta fija: los productos con ventas en el período, ponderados por sus unidades.
    canasta = [f for f in filas if f[-1] > 0]

    def indice(columna):
        if not canasta:
            return []
        return indice_base_100(
            [sum(f[-1] * f[columna][i] for f in canasta) for i in range(len(meses))]
        )

    series = {
        "misPrecios": indice(4),
        "misCostos": indice(5),
        "ipc": indice_base_100([general.get(m) for m in meses]),
        "ipcBienes": indice_base_100([bienes.get(m) for m in meses]),
    }
    variaciones = {
        "misPrecios": variacion_serie(series["misPrecios"]),
        "misCostos": variacion_serie(series["misCostos"]),
        "ipc": _variacion_completa(series["ipc"]),
        "ipcBienes": _variacion_completa(series["ipcBienes"]),
    }
    productos = [_comparar(f, variaciones["ipc"]) for f in filas]
    # Del más atrasado al más adelantado; sin dato, al final.
    productos.sort(
        key=lambda p: (
            p["variacionReal"] is None,
            p["variacionReal"] or 0,
            alfabetico(p["producto"]["nombre"]),
        )
    )
    motivo = None
    if not canasta:
        motivo = "SIN_VENTAS"
    elif not any(series["ipc"]):
        motivo = "SIN_IPC"
    return {
        "desde": desde,
        "hasta": hasta,
        "recortado": recortado,
        "meses": meses,
        "series": series,
        "variaciones": variaciones,
        "brechas": {
            "preciosVsIpc": variacion_real(variaciones["misPrecios"], variaciones["ipc"]),
            "preciosVsCostos": variacion_real(variaciones["misPrecios"], variaciones["misCostos"]),
        },
        "motivo": motivo,
        "productos": productos,
    }
