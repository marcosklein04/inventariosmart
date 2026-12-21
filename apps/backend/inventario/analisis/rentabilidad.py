"""Márgenes bruto y neto (HU-03, RN-01 a RN-03). Se calculan al consultar: nada se guarda."""

from django.db.models import F, Sum

from ..api import sin_ceros
from ..calculo import alfabetico, porcentaje, precio_neto, redondear
from ..gastos import services as gastos
from ..models import Producto
from ..movimientos.services import ventas
from ..tiempo import rango_del_mes


def ventas_por_producto(desde, hasta, productos=None):
    """{ producto_id: (unidades, importe con IVA) } en una sola pasada sobre los movimientos."""
    consulta = ventas(desde, hasta)
    if productos is not None:
        consulta = consulta.filter(producto_id__in=productos)
    filas = consulta.values_list("producto_id").annotate(
        unidades=Sum("cantidad"), importe=Sum(F("cantidad") * F("precio_unitario"))
    )
    return {id: (unidades, importe or 0) for id, unidades, importe in filas}


def de_producto(p, unidades, gasto_por_unidad):
    neto = precio_neto(p.precio_venta, p.alicuota_iva)
    bruto = redondear(neto - p.costo_reposicion)
    margen_neto = None if gasto_por_unidad is None else bruto - gasto_por_unidad
    return {
        "producto": {"id": p.id, "codigo": p.codigo, "nombre": p.nombre},
        "precioVenta": redondear(p.precio_venta),
        "alicuotaIva": sin_ceros(p.alicuota_iva),
        "precioNeto": neto,
        "costoReposicion": redondear(p.costo_reposicion),
        "margenBruto": bruto,
        "margenBrutoPct": porcentaje(bruto, neto),
        "unidadesVendidas": unidades,
        "margenBrutoMes": bruto * unidades,
        "margenNeto": margen_neto,
        "margenNetoPct": None if margen_neto is None else porcentaje(margen_neto, neto),
    }


def por_producto(productos, mes):
    """La rentabilidad de esos productos en un mes, con el gasto por unidad que se usó."""
    prorrateo = gastos.resumen(mes)
    vendido = ventas_por_producto(*rango_del_mes(mes), [p.id for p in productos])
    return {
        "periodo": mes,
        "gastoPorUnidad": prorrateo["gastoPorUnidad"],
        "motivoNeto": prorrateo["motivo"],
        "items": [
            de_producto(p, vendido.get(p.id, (0, 0))[0], prorrateo["gastoPorUnidad"])
            for p in productos
        ],
    }


def resumen(mes):
    """Consolidado del mes (CP-03.5)."""
    return {"periodo": mes, **resumen_entre(*rango_del_mes(mes), mes)}


def resumen_entre(desde, hasta, mes_gastos, por_unidad=False):
    """Consolidado de un rango. Los gastos salen de un mes (RN-02): se resta su total o, con
    `por_unidad`, el gasto por unidad × las unidades del rango (el reporte semanal)."""
    prorrateo = gastos.resumen(mes_gastos)
    vendido = ventas_por_producto(desde, hasta)
    unidades, netas, costo = 0, 0, 0
    # Incluye los productos dados de baja: sus ventas del período cuentan igual.
    for p in Producto.objects.filter(id__in=vendido).only("alicuota_iva", "costo_reposicion"):
        cantidad, importe = vendido[p.id]
        unidades += cantidad
        netas += importe / (1 + p.alicuota_iva / 100)
        costo += cantidad * p.costo_reposicion
    netas, costo = redondear(netas), redondear(costo)
    bruto = netas - costo

    motivo = prorrateo["motivo"]
    aplicados = prorrateo["total"]
    if por_unidad:
        aplicados = redondear((prorrateo["gastoPorUnidad"] or 0) * unidades)
        motivo = "SIN_VENTAS" if unidades == 0 else motivo
    neto = None if motivo else bruto - aplicados
    return {
        "unidadesVendidas": unidades,
        "ventasNetas": netas,
        "costoVendido": costo,
        "margenBruto": bruto,
        "margenBrutoPct": porcentaje(bruto, netas),
        "gastos": aplicados,
        "margenNeto": neto,
        "margenNetoPct": None if neto is None else porcentaje(neto, netas),
        "motivo": motivo,
    }


def top(desde, hasta, cantidad):
    """Los productos activos que más margen bruto dejaron en el rango."""
    vendido = ventas_por_producto(desde, hasta)

    def generado(p):
        neto = p.precio_venta / (1 + p.alicuota_iva / 100)
        return (neto - p.costo_reposicion) * vendido[p.id][0]

    productos = sorted(
        Producto.objects.filter(id__in=vendido, activo=True),
        key=lambda p: (-generado(p), alfabetico(p.nombre)),
    )
    campos = ("producto", "unidadesVendidas", "margenBruto", "margenBrutoPct", "margenBrutoMes")
    filas = [de_producto(p, vendido[p.id][0], None) for p in productos[:cantidad]]
    return [{c: f[c] for c in campos} for f in filas]
