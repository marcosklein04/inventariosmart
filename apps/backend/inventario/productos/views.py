from django.db.models import F, Q
from rest_framework.response import Response

from ..api import Vista, iso, permite, sin_ceros
from ..cursor import por_fecha, por_nombre
from ..models import PrecioVentaHistorial, Producto
from ..proveedores import costos
from ..validadores import PaginaSerializer, pesos
from . import serializers as s
from . import services

POR_ESTADO = {
    "SIN_STOCK": Q(stock_actual__lte=0),
    "BAJO": Q(stock_actual__gt=0, stock_actual__lte=F("stock_seguridad")),
    "OK": Q(stock_actual__gt=F("stock_seguridad")),
}


class Productos(Vista):
    @permite("DUENIO", "EMPLEADO")
    def get(self, request):
        q = self.consulta(s.ConsultaSerializer)
        consulta = Producto.objects.select_related("proveedor_principal").filter(
            activo=q["activo"] == "true"
        )
        if q.get("q"):
            consulta = consulta.filter(
                Q(codigo_normalizado__startswith=services.normalizar_codigo(q["q"]))
                | Q(nombre__icontains=q["q"])
            )
        if "estado" in q:
            consulta = consulta.filter(POR_ESTADO[q["estado"]])
        filas, siguiente = por_nombre(consulta, q.get("cursor"), q["limit"])
        return Response(
            {"items": [services.a_producto(p) for p in filas], "siguienteCursor": siguiente}
        )

    @permite("DUENIO")
    def post(self, request):
        producto = services.crear(self.cuerpo(s.ProductoSerializer))
        return Response(services.a_producto(producto), status=201)


class ProductoDetalle(Vista):
    @permite("DUENIO", "EMPLEADO")
    def get(self, request, id):
        return Response(services.a_producto(services.obtener(self.kwargs["id"])))

    @permite("DUENIO")
    def patch(self, request, id):
        datos = self.cuerpo(s.ProductoPatchSerializer)
        return Response(services.a_producto(services.actualizar(self.kwargs["id"], datos)))

    @permite("DUENIO")
    def delete(self, request, id):
        return Response(services.a_producto(services.dar_de_baja(self.kwargs["id"])))


class HistorialCostos(Vista):
    @permite("DUENIO")
    def get(self, request, id):
        q = self.consulta(PaginaSerializer)
        producto = services.obtener(self.kwargs["id"])
        filas, siguiente = por_fecha(
            costos.con_datos().filter(producto=producto), "vigente_desde", q.get("cursor"), q["limit"]
        )
        return Response({"items": [costos.a_precio(p) for p in filas], "siguienteCursor": siguiente})


class HistorialPrecios(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request, id):
        q = self.consulta(PaginaSerializer)
        producto = services.obtener(self.kwargs["id"])
        consulta = PrecioVentaHistorial.objects.select_related("usuario").filter(producto=producto)
        filas, siguiente = por_fecha(consulta, "vigente_desde", q.get("cursor"), q["limit"])
        items = [
            {
                "id": h.id,
                "precioVenta": pesos(h.precio_venta),
                "alicuotaIva": sin_ceros(h.alicuota_iva),
                "vigenteDesde": iso(h.vigente_desde),
                "origen": h.origen,
                "usuario": h.usuario and {"id": h.usuario.id, "nombre": h.usuario.nombre},
            }
            for h in filas
        ]
        return Response({"items": items, "siguienteCursor": siguiente})
