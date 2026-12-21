"""Stock parado (HU-19, RN-15): productos activos con stock y sin ventas en el período."""

from decimal import Decimal

from django.db.models import Max

from .. import tiempo
from ..api import iso
from ..calculo import alfabetico, porcentaje, redondear
from ..models import Producto
from ..movimientos.services import ventas

PERIODOS = [30, 60, 90, 180]


def calcular(dias):
    """{ desde, hasta, totales, items }, de mayor a menor capital parado."""
    hasta = tiempo.reloj()
    desde = hasta - dias * tiempo.DIA
    productos = list(Producto.objects.filter(activo=True))
    vendieron = set(ventas(desde).values_list("producto_id", flat=True).distinct())
    parados = [
        p
        for p in productos
        if p.stock_actual > 0 and p.creado_en < desde and p.id not in vendieron
    ]
    ultimas = dict(
        ventas(tiempo.SIEMPRE)
        .filter(producto_id__in=[p.id for p in parados])
        .values_list("producto_id")
        .annotate(Max("fecha"))
    )
    items = [
        {
            "producto": {"id": p.id, "codigo": p.codigo, "nombre": p.nombre},
            "stock": p.stock_actual,
            "costoReposicion": redondear(p.costo_reposicion),
            "capitalParado": redondear(p.stock_actual * p.costo_reposicion),
            "ultimaVenta": iso(ultimas.get(p.id)),
            "diasSinVender": max(0, (hasta - ultimas.get(p.id, p.creado_en)).days),
        }
        for p in parados
    ]
    items.sort(
        key=lambda i: (
            -i["capitalParado"],
            -i["diasSinVender"],
            alfabetico(i["producto"]["nombre"]),
            i["producto"]["id"],
        )
    )
    capital = sum((i["capitalParado"] for i in items), Decimal(0))
    valorizacion = sum((p.stock_actual * p.costo_reposicion for p in productos), Decimal(0))
    return {
        "desde": desde,
        "hasta": hasta,
        "items": items,
        "totales": {
            "capitalParado": redondear(capital),
            "productos": len(items),
            "unidades": sum(i["stock"] for i in items),
            "porcentajeDelStock": porcentaje(capital, valorizacion),
        },
    }
