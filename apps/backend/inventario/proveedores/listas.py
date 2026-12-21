"""Listas de precios de un proveedor en una planilla: vista previa y confirmación (HU-02)."""

import uuid

from .. import errores
from ..models import Producto
from ..planillas import parsear_monto, resolver_columnas, verificar_tope
from ..productos.services import normalizar_codigo
from ..validadores import pesos
from . import costos

COLUMNAS = {
    "codigo": ["codigo", "cod", "sku", "codigo de producto", "codigo producto"],
    "costo": [
        "costo",
        "costo neto",
        "costo_neto",
        "costoneto",
        "precio",
        "precio neto",
        "precio_neto",
        "costo sin iva",
        "precio sin iva",
    ],
}


def leer(matriz):
    """[(código, costo)] como textos. Sin encabezados reconocibles, las dos primeras columnas."""
    columnas = resolver_columnas(matriz[0], COLUMNAS)
    codigo, costo, inicio = columnas["codigo"], columnas["costo"], 1
    if codigo is None or costo is None:
        if len(matriz[0]) < 2:
            raise errores.validacion(
                "No encontramos las columnas de código y costo. La planilla necesita al menos dos "
                "columnas: código de producto y costo neto.",
                {"archivo": "Faltan las columnas de código y costo."},
            )
        codigo, costo = 0, 1
        # La primera fila es un dato, salvo que su costo no sea un número.
        inicio = 1 if parsear_monto(matriz[0][1]) is None else 0
    datos = matriz[inicio:]
    verificar_tope(len(datos))
    return [
        tuple(fila[i].strip() if i < len(fila) else "" for i in (codigo, costo)) for fila in datos
    ]


def vista_previa(proveedor_id, matriz):
    """Clasifica cada fila sin registrar nada (CP-02.4d)."""
    costos.proveedor_activo(proveedor_id)
    filas = leer(matriz)
    # Códigos repetidos: vale la última fila.
    ultima = {normalizar_codigo(codigo): n for n, (codigo, _) in enumerate(filas, 1) if codigo}
    productos = {
        p.codigo_normalizado: p for p in Producto.objects.filter(codigo_normalizado__in=ultima)
    }
    ultimos = costos.ultimos_costos(proveedor_id, [p.id for p in productos.values()])

    salida = []
    for n, (codigo, texto) in enumerate(filas, 1):
        normalizado = normalizar_codigo(codigo)
        costo = parsear_monto(texto)
        producto = productos.get(normalizado)
        fila = {
            "fila": n,
            "codigo": codigo,
            "costoNeto": None,
            "estado": "INVALIDA",
            "productoId": None,
            "nombre": None,
            "costoAnterior": None,
            "error": None,
        }
        salida.append(fila)
        if not normalizado:
            fila["error"] = "Falta el código de producto."
            continue
        if costo is None:
            fila["error"] = f'Costo inválido: "{texto}". Ingresá un número sin signo.'
            continue
        fila["costoNeto"] = pesos(costo)
        if ultima[normalizado] != n:
            fila["error"] = f"Código repetido: se usa la fila {ultima[normalizado]}."
            continue
        if producto is None:
            fila["estado"] = "SIN_PRODUCTO"
            continue
        fila |= {"productoId": producto.id, "nombre": producto.nombre}
        if not producto.activo:
            fila["error"] = "El producto está dado de baja."
            continue
        anterior = ultimos.get(producto.id)
        fila["costoAnterior"] = pesos(anterior)
        fila["estado"] = (
            "NUEVO" if anterior is None else "IGUAL" if anterior == costo else "CAMBIA"
        )

    estados = [f["estado"] for f in salida]
    return {
        "filas": salida,
        "resumen": {
            "total": len(salida),
            "nuevos": estados.count("NUEVO"),
            "cambios": estados.count("CAMBIA"),
            "iguales": estados.count("IGUAL"),
            "sinProducto": estados.count("SIN_PRODUCTO"),
            "invalidas": estados.count("INVALIDA"),
        },
    }


def confirmar(proveedor_id, nuevos):
    """Registra los costos como un lote, salvo los que ya son vigentes (CP-02.4e)."""
    costos.proveedor_activo(proveedor_id)
    ultimos = costos.ultimos_costos(proveedor_id, nuevos)
    cambian = {id: costo for id, costo in nuevos.items() if ultimos.get(id) != costo}
    lote = uuid.uuid4()
    filas, actualizados = (
        costos.registrar(proveedor_id, cambian, "IMPORT", lote_id=lote) if cambian else ([], 0)
    )
    return {"loteId": lote, "insertados": len(filas), "productosActualizados": actualizados}
