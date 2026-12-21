"""Comparador de proveedores (HU-12, RN-13). Se calcula al leer, con el último costo de cada
proveedor activo: una lista recién importada ya cuenta (CP-12.4)."""

from decimal import Decimal

from .. import tiempo
from ..api import iso
from ..calculo import alfabetico, redondear
from ..models import Producto
from ..proveedores import costos
from .rentabilidad import ventas_por_producto

# RN-13: cuánto pesa cada parte en el puntaje.
PRECIO, PLAZO, CONFIABILIDAD = Decimal("0.60"), Decimal("0.25"), Decimal("0.15")


def puntuar(precios, principal_id):
    """Los proveedores de un insumo, de mayor a menor puntaje. Cada parte va de 0 a 100 contra el
    mejor de los comparados; el plazo suma 1 para admitir entrega en el día."""
    precios = [p for p in precios if p.costo_neto > 0]
    if not precios:
        return []
    costo_minimo = min(p.costo_neto for p in precios)
    plazo_minimo = min(p.proveedor.lead_time_dias for p in precios)
    filas = []
    for p in precios:
        proveedor = p.proveedor
        precio = 100 * costo_minimo / p.costo_neto
        plazo = Decimal(100 * (plazo_minimo + 1)) / (proveedor.lead_time_dias + 1)
        confiabilidad = Decimal(100 * proveedor.confiabilidad) / 5
        filas.append(
            {
                "proveedor": {"id": proveedor.id, "nombre": proveedor.nombre},
                "costoNeto": redondear(p.costo_neto),
                "vigenteDesde": iso(p.vigente_desde),
                "leadTimeDias": proveedor.lead_time_dias,
                "confiabilidad": proveedor.confiabilidad,
                "diferenciaPct": redondear((p.costo_neto / costo_minimo - 1) * 100),
                "esPrincipal": proveedor.id == principal_id,
                "puntajePrecio": redondear(precio),
                "puntajePlazo": redondear(plazo),
                "puntajeConfiabilidad": redondear(confiabilidad),
                "puntaje": redondear(
                    PRECIO * precio + PLAZO * plazo + CONFIABILIDAD * confiabilidad
                ),
            }
        )
    filas.sort(
        key=lambda f: (
            -f["puntaje"],
            f["costoNeto"],
            f["leadTimeDias"],
            -f["confiabilidad"],
            alfabetico(f["proveedor"]["nombre"]),
            f["proveedor"]["id"],
        )
    )
    return filas


def comparar(producto, precios, unidades):
    proveedores = puntuar(precios, producto.proveedor_principal_id)
    mejor = proveedores[0] if proveedores else None
    barato = next((p for p in proveedores if p["diferenciaPct"] == 0), None)
    principal = next((p for p in proveedores if p["esPrincipal"]), None)
    diferencia = principal["costoNeto"] - mejor["costoNeto"] if principal else 0
    return {
        "producto": {"id": producto.id, "codigo": producto.codigo, "nombre": producto.nombre},
        "proveedores": proveedores,
        "recomendado": _resumir(mejor),
        "masBarato": _resumir(barato),
        "principal": _resumir(principal),
        "comparable": len(proveedores) >= 2,
        "cambiaProveedor": mejor is not None and not mejor["esPrincipal"],
        "unidades30d": unidades,
        "ahorroEstimado": redondear(diferencia * unidades)
        if diferencia > 0 and unidades > 0
        else None,
    }


def _resumir(p):
    return p and {**p["proveedor"], "costoNeto": p["costoNeto"], "puntaje": p["puntaje"]}


def _comparar_varios(productos, precios):
    hasta = tiempo.ahora()
    vendido = ventas_por_producto(hasta - 30 * tiempo.DIA, None)
    return [comparar(p, precios.get(p.id, []), vendido.get(p.id, (0, 0))[0]) for p in productos]


def de_producto(producto):
    """Proveedores de un insumo (CP-12.1)."""
    return _comparar_varios([producto], costos.vigentes([producto.id]))[0]


def resumen(solo_oportunidades=False, texto=""):
    """Insumos con dos o más proveedores, por ahorro estimado (CP-12.3): (items, totales)."""
    precios = costos.vigentes()
    productos = Producto.objects.filter(activo=True, id__in=precios)
    comparables = [
        {**c, "proveedores": len(c["proveedores"])}
        for c in _comparar_varios(productos, precios)
        if c.pop("comparable")
    ]
    totales = {
        "comparables": len(comparables),
        "conCambio": sum(c["cambiaProveedor"] for c in comparables),
        "ahorroEstimado": redondear(sum(c["ahorroEstimado"] or 0 for c in comparables)),
    }
    busqueda = alfabetico(texto)
    items = [
        c
        for c in comparables
        if (c["cambiaProveedor"] or not solo_oportunidades)
        and any(busqueda in alfabetico(c["producto"][campo]) for campo in ("codigo", "nombre"))
    ]
    items.sort(
        key=lambda c: (
            -(c["ahorroEstimado"] or -1),
            not c["cambiaProveedor"],
            alfabetico(c["producto"]["nombre"]),
            c["producto"]["id"],
        )
    )
    return items, totales
