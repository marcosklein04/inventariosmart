"""Gastos operativos y su prorrateo por unidad vendida (HU-13, RN-02)."""

from django.db.models import Q, Sum

from .. import errores
from ..api import iso
from ..calculo import redondear
from ..models import Gasto
from ..movimientos.services import ventas
from ..tiempo import a_mes, meses_entre, primer_dia, rango_del_mes


def a_gasto(g):
    return {
        "id": g.id,
        "concepto": g.concepto,
        "tipo": g.tipo,
        "importe": redondear(g.importe),
        "periodo": a_mes(g.periodo),
        "periodicidad": g.periodicidad,
        "fin": a_mes(g.fin) if g.fin else None,
        "notas": g.notas,
        "usuario": {"id": g.usuario_id, "nombre": g.usuario.nombre},
        "creadoEn": iso(g.creado_en),
        "actualizadoEn": iso(g.actualizado_en),
    }


def obtener(id):
    gasto = Gasto.objects.select_related("usuario").filter(id=id).first()
    if gasto is None:
        raise errores.no_encontrado("No encontramos ese gasto en tu comercio.")
    return gasto


def del_mes(mes, tipo=None):
    """[(gasto, importe que aporta al mes)] (CP-13.2). Uno anual aporta un doceavo."""
    inicio = primer_dia(mes)
    consulta = Gasto.objects.select_related("usuario").filter(
        Q(fin=None) | Q(fin__gte=inicio), periodo__lte=inicio
    )
    if tipo:
        consulta = consulta.filter(tipo=tipo)
    salida = []
    for g in consulta.order_by("tipo", "concepto"):
        if g.periodicidad == "MENSUAL":
            salida.append((g, redondear(g.importe)))
        elif g.periodicidad == "UNICO" and g.periodo == inicio:
            salida.append((g, redondear(g.importe)))
        elif g.periodicidad == "ANUAL" and meses_entre(a_mes(g.periodo), mes) < 12:
            salida.append((g, redondear(g.importe / 12)))
    return salida


def totalizar(gastos):
    fijos = redondear(sum(importe for g, importe in gastos if g.tipo == "FIJO"))
    variables = redondear(sum(importe for g, importe in gastos if g.tipo == "VARIABLE"))
    return {"fijos": fijos, "variables": variables, "total": fijos + variables}


def resumen(mes):
    """Total del mes, unidades vendidas y gasto por unidad (CP-13.3, CP-13.5)."""
    totales = totalizar(del_mes(mes))
    desde, hasta = rango_del_mes(mes)
    unidades = ventas(desde, hasta).aggregate(n=Sum("cantidad"))["n"] or 0
    motivo = "SIN_GASTOS" if totales["total"] <= 0 else "SIN_VENTAS" if unidades <= 0 else None
    return {
        "periodo": mes,
        "totalFijos": totales["fijos"],
        "totalVariables": totales["variables"],
        "total": totales["total"],
        "unidadesVendidas": unidades,
        "gastoPorUnidad": None if motivo else redondear(totales["total"] / unidades),
        "motivo": motivo,
    }
