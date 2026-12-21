"""Panel del mes (HU-04): rentabilidad, stock y alertas en una sola respuesta."""

from decimal import Decimal

from django.db.models import Count, F, Sum

from .. import tenant
from ..alertas import services as alertas
from ..calculo import redondear, variacion
from ..models import Producto
from ..planes import plan_cumple
from ..productos.services import POR_ESTADO
from ..tiempo import rango_del_mes, sumar_meses
from . import quiebres, rentabilidad, stock_parado

MAX_ITEMS = 5
SIN_STOCK, STOCK_BAJO = POR_ESTADO["SIN_STOCK"], POR_ESTADO["BAJO"]


def armar(mes):
    anterior = sumar_meses(mes, -1)
    ventas = rentabilidad.resumen(mes)
    previo = rentabilidad.resumen(anterior)
    del ventas["periodo"]
    activos = Producto.objects.filter(activo=True)
    stock = activos.aggregate(
        productosActivos=Count("id"),
        unidades=Sum("stock_actual", default=0),
        valorizacion=Sum(F("stock_actual") * F("costo_reposicion"), default=Decimal(0)),
        sinStock=Count("id", filter=SIN_STOCK),
        stockBajo=Count("id", filter=STOCK_BAJO),
    )
    stock["valorizacion"] = redondear(stock["valorizacion"])

    con_pro = plan_cumple(tenant.requerido().plan, "PRO")
    # Períodos fijos, sin importar el mes pedido: 30 días de quiebres y 90 de stock parado.
    perdidas = quiebres.calcular(30)["totales"] if con_pro else None
    parado = stock_parado.calcular(90)["totales"] if con_pro else None
    return {
        "periodo": mes,
        "stock": stock,
        "ventas": ventas,
        "mesAnterior": {
            "periodo": anterior,
            "unidadesVendidas": previo["unidadesVendidas"],
            "ventasNetas": previo["ventasNetas"],
            "variacionVentasPct": variacion(ventas["ventasNetas"], previo["ventasNetas"]),
        },
        "topRentables": rentabilidad.top(*rango_del_mes(mes), MAX_ITEMS),
        "alertas": {
            "sinStock": {"total": stock["sinStock"], "items": _primeros(activos.filter(SIN_STOCK))},
            "stockBajo": {
                "total": stock["stockBajo"],
                "items": _primeros(activos.filter(STOCK_BAJO)),
            },
            "faltanGastos": ventas["motivo"] == "SIN_GASTOS",
            "reposicion": alertas.para_panel(MAX_ITEMS) if con_pro else None,
        },
        "quiebres": perdidas
        and {c: perdidas[c] for c in ("gananciaPerdida", "ventaPerdida", "productosAfectados")},
        "stockParado": parado and {c: parado[c] for c in ("capitalParado", "productos")},
    }


def _primeros(productos):
    return [
        {
            "id": p.id,
            "codigo": p.codigo,
            "nombre": p.nombre,
            "stockActual": p.stock_actual,
            "stockSeguridad": p.stock_seguridad,
        }
        for p in productos.order_by("nombre")[:MAX_ITEMS]
    ]
