"""Descargas en .xlsx de los listados, con los mismos permisos y filtros que en pantalla."""

from django.http import HttpResponse

from .. import errores
from ..analisis import rentabilidad
from ..analisis.views import RentabilidadSerializer
from ..api import Vista, permite
from ..models import Producto
from ..movimientos import services as movimientos
from ..movimientos.serializers import ConsultaSerializer as ConsultaMovimientos
from ..productos import services as productos
from ..productos.serializers import ConsultaSerializer as ConsultaProductos
from ..tiempo import BUENOS_AIRES
from .excel import Columna, armar, suma

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TOPE = 10_000
ESTADO = {"OK": ("OK", "ok"), "BAJO": ("Bajo", "warn"), "SIN_STOCK": ("Sin stock", "crit")}
TIPO = {"VENTA": "Venta", "INGRESO": "Ingreso", "AJUSTE": "Ajuste"}
CANAL = {
    "LOCAL": "Local",
    "TIENDANUBE": "Tienda Nube",
    "MERCADOLIBRE": "Mercado Libre",
    "WOOCOMMERCE": "WooCommerce",
}
MOTIVO = {
    "STOCK_INICIAL": "Stock inicial",
    "COMPRA": "Compra a proveedor",
    "DEVOLUCION": "Devolución de cliente",
    "INVENTARIO": "Conteo de inventario",
    "ROTURA": "Rotura o daño",
    "VENCIMIENTO": "Vencimiento",
    "ROBO": "Robo o faltante",
    "USO_INTERNO": "Uso interno",
    "ANULACION": "Anulación",
    "OTRO": "Otro",
}


def completas(consulta):
    """Nunca se entrega una planilla recortada sin avisar."""
    filas = list(consulta[: TOPE + 1])
    if len(filas) > TOPE:
        raise errores.validacion(
            "Son más de 10.000 filas. Acotá la búsqueda o el rango de fechas y volvé a descargar."
        )
    return filas


def descarga(request, titulo, detalle, indicadores, columnas, filas):
    contenido = armar(
        titulo,
        request.user.comercio.nombre,
        " · ".join(d for d in detalle if d),
        indicadores,
        columnas,
        filas,
    )
    nombre = f'attachment; filename="{titulo.lower()}.xlsx"'
    return HttpResponse(
        contenido, content_type=XLSX, headers={"Content-Disposition": nombre}
    )


def pct(valor):
    return None if valor is None else valor / 100


def signo(valor):
    return None if valor is None else "crit" if valor < 0 else "ok"


def busqueda(q):
    return f'Búsqueda: "{q["q"]}"' if q.get("q") else None


class Productos(Vista):
    @permite("DUENIO", "EMPLEADO")
    def get(self, request):
        q = self.consulta(ConsultaProductos)
        filas = completas(productos.filtrar(q).order_by("nombre", "id"))
        ver_costos = request.user.rol != "EMPLEADO"

        def estado(p):
            return ESTADO[movimientos.estado_stock(p.stock_actual, p.stock_seguridad)]

        def a_costo(p):
            return p.costo_reposicion * p.stock_actual

        indicadores = [
            ("Productos", len(filas), "entero"),
            ("Unidades en stock", sum(p.stock_actual for p in filas), "entero"),
            (
                "Para reponer (bajo o sin stock)",
                sum(estado(p) != ESTADO["OK"] for p in filas),
                "entero",
            ),
        ]
        columnas = [
            Columna("Código", 16, lambda p: p.codigo),
            Columna("Producto", 38, lambda p: p.nombre),
            Columna("Categoría", 18, lambda p: p.categoria),
            Columna(
                "Proveedor", 22, lambda p: p.proveedor_principal and p.proveedor_principal.nombre
            ),
            Columna("Precio (con IVA)", 15, lambda p: p.precio_venta, "monto"),
            Columna("IVA", 9, lambda p: pct(p.alicuota_iva), "pct"),
            Columna("Stock", 10, lambda p: p.stock_actual, "entero", total=True),
            Columna("Stock mínimo", 11, lambda p: p.stock_seguridad, "entero"),
            Columna("Estado", 12, lambda p: estado(p)[0], color=lambda p: estado(p)[1]),
        ]
        if ver_costos:
            indicadores.append(
                ("Stock a costo (sin IVA)", suma(a_costo(p) for p in filas), "monto")
            )
            columnas += [
                Columna("Costo (sin IVA)", 15, lambda p: p.costo_reposicion, "monto"),
                Columna("Stock a costo", 17, a_costo, "monto", total=True),
            ]
        detalle = [
            "Productos activos" if q["activo"] == "true" else "Productos dados de baja",
            f"Estado: {ESTADO[q['estado']][0]}" if "estado" in q else None,
            busqueda(q),
        ]
        return descarga(request, "Inventario", detalle, indicadores, columnas, filas)


class Movimientos(Vista):
    def get(self, request):
        q = self.consulta(ConsultaMovimientos)
        filas = completas(movimientos.filtrar(q).order_by("-fecha", "-id"))

        def importe(m):
            """Lo vendido, con IVA; una venta anulada no suma."""
            if m.tipo != "VENTA" or m.anulado_por_id or m.precio_unitario is None:
                return None
            return m.precio_unitario * m.cantidad

        ventas = [m for m in filas if m.tipo == "VENTA" and not m.anulado_por_id]
        indicadores = [
            ("Movimientos", len(filas), "entero"),
            ("Ventas", len(ventas), "entero"),
            ("Unidades vendidas", sum(m.cantidad for m in ventas), "entero"),
            ("Total vendido (con IVA)", suma(importe(m) for m in ventas), "monto"),
        ]
        columnas = [
            Columna("Fecha", 17, lambda m: m.fecha, "fecha"),
            Columna("Tipo", 11, lambda m: TIPO[m.tipo]),
            Columna("Canal", 13, lambda m: CANAL[m.canal] if m.tipo == "VENTA" else None),
            Columna("Código", 16, lambda m: m.producto.codigo),
            Columna("Producto", 36, lambda m: m.producto.nombre),
            Columna(
                "Cantidad",
                11,
                lambda m: m.efecto_stock,
                "entero",
                color=lambda m: signo(m.efecto_stock),
            ),
            Columna("Stock", 10, lambda m: m.stock_resultante, "entero"),
            Columna("Precio unitario", 15, lambda m: m.precio_unitario, "monto"),
            Columna("Total vendido", 17, importe, "monto", total=True),
            Columna("Motivo", 22, lambda m: MOTIVO.get(m.motivo)),
            Columna("Registró", 20, lambda m: m.usuario.nombre),
            Columna(
                "Situación",
                12,
                lambda m: "Anulado" if m.anulado_por_id else None,
                color=lambda m: "crit",
            ),
            Columna("Observación", 32, lambda m: m.observacion),
        ]

        def dia(campo):
            return f"{q[campo].astimezone(BUENOS_AIRES):%d/%m/%Y}"

        rango = [f"desde el {dia('desde')}"] if "desde" in q else []
        rango += [f"hasta el {dia('hasta')}"] if "hasta" in q else []
        detalle = [
            f"Período: {' '.join(rango)}" if rango else "Historial completo",
            f"Tipo: {TIPO[q['tipo']]}" if "tipo" in q else None,
            f"Producto: {filas[0].producto.nombre}" if "productoId" in q and filas else None,
        ]
        return descarga(request, "Movimientos", detalle, indicadores, columnas, filas)


class Rentabilidad(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        q = self.consulta(RentabilidadSerializer)
        activos = Producto.objects.filter(activo=True)
        lista = completas(productos.buscar(activos, q.get("q")).order_by("nombre", "id"))
        filas = rentabilidad.por_producto(lista, q["periodo"])["items"]
        r = rentabilidad.resumen(q["periodo"])
        neto = "No calculable" if r["margenNeto"] is None else r["margenNeto"]
        indicadores = [
            ("Ventas netas del mes", r["ventasNetas"], "monto"),
            ("Margen bruto del mes", r["margenBruto"], "monto"),
            ("Gastos del mes", r["gastos"], "monto"),
            ("Margen neto del mes", neto, "monto"),
        ]

        def campo(nombre):
            return lambda i: i[nombre]

        columnas = [
            Columna("Código", 16, lambda i: i["producto"]["codigo"]),
            Columna("Producto", 38, lambda i: i["producto"]["nombre"]),
            Columna("Precio (con IVA)", 15, campo("precioVenta"), "monto"),
            Columna("Precio neto", 15, campo("precioNeto"), "monto"),
            Columna("Costo", 15, campo("costoReposicion"), "monto"),
            Columna(
                "Margen bruto",
                15,
                campo("margenBruto"),
                "monto",
                color=lambda i: signo(i["margenBruto"]),
            ),
            Columna("% bruto", 10, lambda i: pct(i["margenBrutoPct"]), "pct"),
            Columna("Unidades vendidas", 12, campo("unidadesVendidas"), "entero", total=True),
            Columna("Bruto del mes", 17, campo("margenBrutoMes"), "monto", total=True),
            Columna(
                "Margen neto",
                15,
                campo("margenNeto"),
                "monto",
                color=lambda i: signo(i["margenNeto"]),
            ),
            Columna("% neto", 10, lambda i: pct(i["margenNetoPct"]), "pct"),
        ]
        anio, mes = q["periodo"].split("-")
        detalle = [
            f"Período {mes}/{anio}",
            "Márgenes sin IVA, con el costo de reposición actual",
            busqueda(q),
        ]
        return descarga(request, "Rentabilidad", detalle, indicadores, columnas, filas)
