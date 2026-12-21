"""Importación de productos desde una planilla (HU-05): vista previa y confirmación."""

from django.db import connection

from .. import errores, planes, tenant
from ..campos import ahora
from ..models import Movimiento, Producto
from ..planillas import parsear_entero, parsear_monto, resolver_columnas, verificar_tope
from ..productos.serializers import ProductoSerializer
from ..productos.services import bloquear_comercio, normalizar_codigo, registrar_precios

# La web tiene la misma lista en `packages/shared/src/importacion.ts`.
COLUMNAS = {
    "codigo": ["codigo", "código", "sku", "cod", "codigo de producto"],
    "nombre": ["nombre", "descripcion", "descripción", "producto", "articulo", "artículo"],
    "precioVenta": ["precio", "precio de venta", "precio venta", "pvp", "precio con iva"],
    "costoReposicion": ["costo", "costo neto", "costo de reposicion", "costo de reposición", "costo sin iva"],
    "stockInicial": ["stock", "stock inicial", "cantidad", "existencia", "existencias"],
    "stockSeguridad": ["stock minimo", "stock mínimo", "stock de seguridad", "minimo", "mínimo", "stock_minimo"],
    "categoria": ["categoria", "categoría", "rubro", "familia"],
    "alicuotaIva": ["iva", "iva %", "alicuota", "alícuota", "alicuota iva", "alícuota iva"],
}
OBLIGATORIAS = ["codigo", "nombre", "precioVenta"]
DE_BAJA = "El código pertenece a un producto dado de baja: reactivalo primero."


def _por_codigo(codigos):
    return {p.codigo_normalizado: p for p in Producto.objects.filter(codigo_normalizado__in=codigos)}


def vista_previa(matriz, comercio):
    """Valida y clasifica cada fila sin registrar nada (CP-05.1 a CP-05.3)."""
    columnas = resolver_columnas(matriz[0], COLUMNAS)
    faltan = [c for c in OBLIGATORIAS if columnas[c] is None]
    if faltan:
        raise errores.validacion(
            "No encontramos las columnas obligatorias: "
            f"{', '.join(COLUMNAS[c][0] for c in faltan)}. "
            "Descargá la plantilla para ver el formato.",
            {"archivo": f"Faltan las columnas: {', '.join(faltan)}."},
        )
    verificar_tope(len(matriz) - 1)

    def leer(fila):
        return {
            campo: fila[i].strip() if i is not None and i < len(fila) else ""
            for campo, i in columnas.items()
        }

    celdas = [leer(fila) for fila in matriz[1:]]
    # Códigos repetidos: vale la última fila.
    ultima = {normalizar_codigo(c["codigo"]): n for n, c in enumerate(celdas, 1) if c["codigo"]}
    existentes = _por_codigo(ultima)

    filas = []
    for n, fila in enumerate(celdas, 1):
        normalizado = normalizar_codigo(fila["codigo"])
        existente = existentes.get(normalizado)
        datos, error = _validar(fila, existente, comercio)
        if not error and ultima[normalizado] != n:
            error = f"Código repetido: se usa la fila {ultima[normalizado]}."
        de_baja = not error and existente is not None and not existente.activo
        if de_baja:
            error = DE_BAJA
        valida = not error
        filas.append(
            {
                "fila": n,
                "codigo": fila["codigo"],
                "estado": "INVALIDA" if error else "ACTUALIZA" if existente else "NUEVO",
                "datos": datos if valida else None,
                "productoId": existente.id if existente and (valida or de_baja) else None,
                "stockActual": existente.stock_actual if existente and valida else None,
                "error": error,
            }
        )

    estados = [f["estado"] for f in filas]
    activos = Producto.objects.filter(activo=True).count()
    limite = planes.LIMITES[comercio.plan]["productos"]
    resultantes = activos + estados.count("NUEVO")
    return {
        "filas": filas,
        "resumen": {
            "total": len(filas),
            "nuevos": estados.count("NUEVO"),
            "actualizan": estados.count("ACTUALIZA"),
            "invalidas": estados.count("INVALIDA"),
            "productosActualesActivos": activos,
            "productosResultantes": resultantes,
            "limitePlan": limite,
            "superaLimite": limite is not None and resultantes > limite,
        },
    }


def _validar(fila, existente, comercio):
    """(datos, None) o (None, error). Lo que la planilla no trae se conserva (CP-05.1b)."""

    def leido(campo, parsear, si_falta):
        texto = fila[campo]
        if not texto:
            return si_falta
        valor = parsear(texto)
        return texto if valor is None else valor  # el texto crudo falla con el mensaje del campo

    entrada = {
        "codigo": fila["codigo"],
        "nombre": fila["nombre"],
        "categoria": fila["categoria"] or (existente.categoria if existente else None),
        "alicuotaIva": leido(
            "alicuotaIva",
            parsear_monto,
            existente.alicuota_iva if existente else comercio.iva_default,
        ),
        "costoReposicion": leido(
            "costoReposicion", parsear_monto, existente.costo_reposicion if existente else 0
        ),
        "stockInicial": leido("stockInicial", parsear_entero, 0),
        "stockSeguridad": leido(
            "stockSeguridad", parsear_entero, existente.stock_seguridad if existente else 0
        ),
    }
    if fila["precioVenta"]:
        entrada["precioVenta"] = leido("precioVenta", parsear_monto, None)
    s = ProductoSerializer(data=entrada)
    if s.is_valid():
        return s.data, None
    return None, " ".join(f"{campo}: {e[0]}" for campo, e in list(s.errors.items())[:2])


def confirmar(filas):
    """Crea los nuevos con su stock inicial y actualiza los existentes (CP-05.4)."""
    quien = tenant.requerido()
    comercio = bloquear_comercio()
    existentes = _por_codigo([normalizar_codigo(f["datos"]["codigo"]) for f in filas])

    nuevos, ingresos, cambios, precios, detalles = [], [], [], [], []
    for fila in filas:
        datos = fila["datos"]
        normalizado = normalizar_codigo(datos["codigo"])
        producto = existentes.get(normalizado)
        if producto and not producto.activo:
            detalles.append({"fila": fila["fila"], "codigo": fila["codigo"], "motivo": DE_BAJA})
            continue
        es_nuevo = producto is None
        if es_nuevo:
            producto = Producto(
                comercio=comercio,
                codigo=datos["codigo"],
                codigo_normalizado=normalizado,
                stock_actual=datos["stockInicial"],
            )
        previo = (producto.precio_venta, producto.alicuota_iva)
        producto.nombre = datos["nombre"]
        producto.categoria = datos.get("categoria")
        producto.precio_venta = datos["precioVenta"]
        producto.alicuota_iva = datos.get("alicuotaIva", comercio.iva_default)
        producto.costo_reposicion = datos["costoReposicion"]
        producto.stock_seguridad = datos["stockSeguridad"]
        if es_nuevo or previo != (producto.precio_venta, producto.alicuota_iva):
            precios.append(producto)
        if not es_nuevo:
            cambios.append(producto)
            continue
        nuevos.append(producto)
        if producto.stock_actual > 0:
            ingresos.append(
                Movimiento(
                    comercio=comercio,
                    producto=producto,
                    usuario_id=quien.usuario_id,
                    tipo="INGRESO",
                    cantidad=producto.stock_actual,
                    efecto_stock=producto.stock_actual,
                    stock_resultante=producto.stock_actual,
                    motivo="STOCK_INICIAL",
                )
            )

    limite = planes.LIMITES[comercio.plan]["productos"]
    if limite is not None and nuevos:
        total = Producto.objects.filter(activo=True).count() + len(nuevos)
        if total > limite:
            raise errores.plan_requerido(
                "PRO",
                f"El plan {comercio.plan} admite hasta {limite} productos activos y la importación "
                f"dejaría {total}. Pasá al plan PRO o importá menos productos.",
            )
    Producto.objects.bulk_create(nuevos)
    Movimiento.objects.bulk_create(ingresos)
    _actualizar(cambios)
    registrar_precios(precios, "IMPORT")
    return {
        "creados": len(nuevos),
        "actualizados": len(cambios),
        "omitidos": len(detalles),
        "detalles": detalles,
    }


def _actualizar(productos):
    """Una sola sentencia para miles de filas: `bulk_update` es mucho más lento. El stock no se
    toca (RN-07)."""
    if not productos:
        return
    with connection.cursor() as c:
        c.execute(
            """
            UPDATE producto p SET nombre = v.nombre, precio_venta = v.precio,
              costo_reposicion = v.costo, categoria = v.categoria, alicuota_iva = v.iva,
              stock_seguridad = v.seguridad, actualizado_en = %s
            FROM unnest(%s::uuid[], %s::text[], %s::numeric[], %s::numeric[], %s::text[],
              %s::numeric[], %s::int[]) AS v(id, nombre, precio, costo, categoria, iva, seguridad)
            WHERE p.id = v.id AND p.comercio_id = %s
            """,
            [
                ahora(),
                [p.id for p in productos],
                [p.nombre for p in productos],
                [p.precio_venta for p in productos],
                [p.costo_reposicion for p in productos],
                [p.categoria for p in productos],
                [p.alicuota_iva for p in productos],
                [p.stock_seguridad for p in productos],
                tenant.requerido().comercio_id,
            ],
        )
