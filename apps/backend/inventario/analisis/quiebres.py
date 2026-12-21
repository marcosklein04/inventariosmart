"""Pérdidas por falta de stock (HU-18, RN-14). Los quiebres se reconstruyen en cada consulta con el
stock que dejó cada movimiento de los últimos 90 días: nada se guarda."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import connection

from .. import tenant, tiempo
from ..api import iso
from ..calculo import alfabetico, precio_neto, redondear
from ..models import Movimiento, Producto

PERIODOS = [30, 60, 90]
# La demanda se estima siempre con los últimos 90 días.
VENTANA = 90
# Con menos días con stock que estos no hay de dónde estimarla.
MIN_DIAS_CON_STOCK = 7


@dataclass(frozen=True)
class Tramo:
    desde: datetime
    hasta: datetime
    con_stock: bool
    # Sin stock después de haberlo tenido: los ceros previos al primer stock no son quiebre.
    quiebre: bool


def tramos_de_stock(stock, cambios, desde, hasta, tuvo_stock):
    """Parte [desde, hasta] en tramos con y sin stock. `stock` es el que había en `desde` y
    `cambios` son los (instante, stock resultante) posteriores, en orden."""
    tuvo_stock = tuvo_stock or stock > 0
    tramos, inicio = [], desde
    for instante, resultante in [*cambios, (hasta, None)]:
        instante = min(max(instante, inicio), hasta)
        if resultante is not None and (resultante > 0) == (stock > 0):
            continue
        if instante > inicio:
            tramos.append(Tramo(inicio, instante, stock > 0, stock <= 0 and tuvo_stock))
        if resultante is None:
            break
        inicio, stock = instante, resultante
        tuvo_stock = tuvo_stock or stock > 0
    return tramos


def recortar(tramos, desde):
    return [replace(t, desde=max(t.desde, desde)) for t in tramos if t.hasta > desde]


def dias_de(tramos):
    duracion = sum((t.hasta - t.desde for t in tramos), timedelta(0))
    return Decimal(duracion // timedelta(milliseconds=1)) / 86_400_000


def estimar(producto, dias_sin_stock, dias_con_stock, vendidas):
    """RN-14: lo que se habría vendido, a la demanda de los días con stock. Se redondea al final."""
    if dias_con_stock < MIN_DIAS_CON_STOCK or vendidas <= 0:
        campos = ("demandaDiaria", "unidadesPerdidas", "ventaPerdida", "gananciaPerdida")
        return {**dict.fromkeys(campos), "motivo": "SIN_HISTORIAL"}
    demanda = vendidas / dias_con_stock
    unidades = dias_sin_stock * demanda
    neto = precio_neto(producto.precio_venta, producto.alicuota_iva)
    return {
        "demandaDiaria": redondear(demanda, 1),
        "unidadesPerdidas": redondear(unidades, 1),
        "ventaPerdida": redondear(unidades * neto),
        "gananciaPerdida": redondear(unidades * (neto - producto.costo_reposicion)),
        "motivo": None,
    }


def _cambios(inicio):
    """Los movimientos que llevan el stock de cero a positivo o al revés (y el primero de cada
    producto), con lo que se movió y se vendió en la ventana. Los demás no cortan ningún tramo."""
    with connection.cursor() as c:
        c.execute(
            """
            SELECT producto_id, creado_en, stock_resultante, efecto, vendidas FROM (
              SELECT m.producto_id, m.creado_en, m.id, m.stock_resultante,
                     lag(m.stock_resultante) OVER orden AS previo,
                     (sum(m.efecto_stock) OVER producto)::int AS efecto,
                     coalesce(sum(m.cantidad) FILTER (
                       WHERE m.tipo = 'VENTA' AND m.anulado_por_id IS NULL
                     ) OVER producto, 0)::int AS vendidas
              FROM movimiento m WHERE m.comercio_id = %s AND m.creado_en >= %s
              WINDOW orden AS (PARTITION BY m.producto_id ORDER BY m.creado_en, m.id),
                     producto AS (PARTITION BY m.producto_id)
            ) x
            WHERE previo IS NULL OR (stock_resultante > 0) <> (previo > 0)
            ORDER BY creado_en, id
            """,
            [tenant.requerido().comercio_id, inicio],
        )
        return c.fetchall()


def calcular(dias):
    """{ desde, hasta, totales, items }, de mayor a menor ganancia perdida."""
    hasta = tiempo.reloj()
    inicio, desde = hasta - VENTANA * tiempo.DIA, hasta - dias * tiempo.DIA
    productos = list(Producto.objects.filter(activo=True))
    cambios, efecto, vendidas = {}, {}, {}
    for id, instante, resultante, movido, vendido in _cambios(inicio):
        cambios.setdefault(id, []).append((instante, resultante))
        efecto[id], vendidas[id] = movido, vendido

    # Los que arrancan la ventana en 0 son quiebre sólo si tuvieron stock antes.
    al_inicio = {p.id: p.stock_actual - efecto.get(p.id, 0) for p in productos}
    con_historia = set(
        Movimiento.objects.filter(
            producto_id__in=[id for id, stock in al_inicio.items() if stock <= 0],
            creado_en__lt=inicio,
        )
        .values_list("producto_id", flat=True)
        .distinct()
    )

    items = []
    for p in productos:
        tramos = tramos_de_stock(
            al_inicio[p.id], cambios.get(p.id, []), inicio, hasta, p.id in con_historia
        )
        quiebres = [t for t in tramos if t.quiebre]
        del_periodo = recortar(quiebres, desde)
        if not del_periodo:
            continue
        sin_stock = dias_de(del_periodo)
        con_stock = dias_de([t for t in tramos if t.con_stock])
        items.append(
            {
                "producto": {"id": p.id, "codigo": p.codigo, "nombre": p.nombre},
                "quiebres": len(del_periodo),
                "diasSinStock": float(redondear(sin_stock, 1)),
                "enCurso": del_periodo[-1].hasta == hasta,
                # Aunque sea anterior al período.
                "inicioUltimo": iso(quiebres[-1].desde),
                **estimar(p, sin_stock, con_stock, vendidas.get(p.id, 0)),
            }
        )
    # Los que no se pueden calcular van al final, por días sin stock.
    items.sort(
        key=lambda i: (
            i["gananciaPerdida"] is None,
            -(i["gananciaPerdida"] or 0),
            -i["diasSinStock"],
            alfabetico(i["producto"]["nombre"]),
            i["producto"]["id"],
        )
    )

    def total(campo):
        return sum((i[campo] or 0 for i in items), Decimal(0))

    return {
        "desde": desde,
        "hasta": hasta,
        "items": items,
        "totales": {
            "gananciaPerdida": redondear(total("gananciaPerdida")),
            "ventaPerdida": redondear(total("ventaPerdida")),
            "unidadesPerdidas": redondear(total("unidadesPerdidas"), 1),
            "productosAfectados": len(items),
            "enCurso": sum(i["enCurso"] for i in items),
        },
    }
