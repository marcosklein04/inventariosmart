from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ..api import Vista, permite
from ..calculo import alfabetico
from ..cursor import por_nombre, por_posicion
from ..models import Proveedor
from ..planillas import leer_archivo
from ..validadores import PaginaSerializer
from . import costos, listas, services
from . import serializers as s


class Proveedores(Vista):
    @permite("DUENIO")
    def get(self, request):
        q = self.consulta(s.ConsultaSerializer)
        consulta = Proveedor.objects.filter(
            activo=q["activo"] == "true", nombre__icontains=q.get("q", "")
        )
        filas, siguiente = por_nombre(consulta, q.get("cursor"), q["limit"])
        return Response(
            {"items": [services.a_proveedor(p) for p in filas], "siguienteCursor": siguiente}
        )

    @permite("DUENIO")
    def post(self, request):
        proveedor = services.guardar(self.cuerpo(s.ProveedorSerializer))
        return Response(services.a_proveedor(proveedor), status=201)


class ProveedorDetalle(Vista):
    @permite("DUENIO")
    def get(self, request, id):
        return Response(services.a_proveedor(costos.proveedor_del_comercio(self.kwargs["id"])))

    @permite("DUENIO")
    def patch(self, request, id):
        datos = self.cuerpo(s.ProveedorPatchSerializer)
        return Response(services.a_proveedor(services.guardar(datos, self.kwargs["id"])))

    @permite("DUENIO")
    def delete(self, request, id):
        """Baja lógica (CP-02.1c): conserva el historial de costos."""
        return Response(services.a_proveedor(services.guardar({"activo": False}, self.kwargs["id"])))


class Costos(Vista):
    @permite("DUENIO")
    def get(self, request, id):
        """La lista vigente: el último costo de cada producto."""
        q = self.consulta(PaginaSerializer)
        proveedor = costos.proveedor_del_comercio(self.kwargs["id"])
        vigentes = costos.con_datos().filter(proveedor=proveedor)
        vigentes = vigentes.order_by("producto_id", "-vigente_desde", "-creado_en").distinct(
            "producto_id"
        )
        # ponytail: ordena en memoria la lista de un proveedor; si pasa de decenas de miles, en SQL.
        filas = sorted(vigentes, key=lambda p: (alfabetico(p.producto.nombre), p.producto_id))
        pagina, siguiente = por_posicion(filas, q.get("cursor"), q["limit"])
        return Response(
            {"items": [costos.a_precio(p) for p in pagina], "siguienteCursor": siguiente}
        )

    @permite("DUENIO")
    def post(self, request, id):
        datos = self.cuerpo(s.CostosSerializer)
        filas, actualizados = costos.registrar(
            self.kwargs["id"], datos["items"], "MANUAL", vigente_desde=datos.get("vigenteDesde")
        )
        return Response(
            {"filas": [costos.a_precio(p) for p in filas], "productosActualizados": actualizados},
            status=201,
        )


class ListaVistaPrevia(Vista):
    parser_classes = [MultiPartParser]

    @permite("DUENIO")
    def post(self, request, id):
        return Response(listas.vista_previa(self.kwargs["id"], leer_archivo(request)))


class ListaConfirmar(Vista):
    @permite("DUENIO")
    def post(self, request, id):
        items = self.cuerpo(s.ListaSerializer)["items"]
        return Response(listas.confirmar(self.kwargs["id"], items), status=201)
