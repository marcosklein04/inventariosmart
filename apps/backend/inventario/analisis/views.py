from rest_framework import serializers
from rest_framework.response import Response

from .. import tiempo
from ..api import Vista, iso, permite
from ..cursor import por_nombre, por_posicion
from ..models import Producto
from ..productos.services import buscar, obtener
from ..tiempo import mes_actual
from ..validadores import Dias, Mes, PaginaSerializer
from . import comparador, inflacion, panel, quiebres, rentabilidad, stock_parado


class MesSerializer(serializers.Serializer):
    periodo = Mes(default=mes_actual)


class RentabilidadSerializer(PaginaSerializer, MesSerializer):
    q = serializers.CharField(max_length=120, required=False, allow_blank=True)


class QuiebresSerializer(PaginaSerializer):
    dias = Dias(quiebres.PERIODOS, default=30)


class StockParadoSerializer(PaginaSerializer):
    dias = Dias(stock_parado.PERIODOS, default=90)


class ComparadorSerializer(PaginaSerializer):
    soloOportunidades = serializers.ChoiceField(["true", "false"], default="false")
    q = serializers.CharField(max_length=120, default="", allow_blank=True)


class Panel(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        return Response(panel.armar(self.consulta(MesSerializer)["periodo"]))


class Rentabilidad(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        q = self.consulta(RentabilidadSerializer)
        consulta = buscar(Producto.objects.filter(activo=True), q.get("q"))
        productos, siguiente = por_nombre(consulta, q.get("cursor"), q["limit"])
        return Response(
            {**rentabilidad.por_producto(productos, q["periodo"]), "siguienteCursor": siguiente}
        )


class ResumenRentabilidad(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        return Response(rentabilidad.resumen(self.consulta(MesSerializer)["periodo"]))


def _paginado(q, calculo):
    items, siguiente = por_posicion(calculo["items"], q.get("cursor"), q["limit"])
    return Response(
        {
            "dias": q["dias"],
            "desde": iso(calculo["desde"]),
            "hasta": iso(calculo["hasta"]),
            "totales": calculo["totales"],
            "items": items,
            "siguienteCursor": siguiente,
        }
    )


class Quiebres(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        q = self.consulta(QuiebresSerializer)
        return _paginado(q, quiebres.calcular(q["dias"]))


class StockParado(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        q = self.consulta(StockParadoSerializer)
        return _paginado(q, stock_parado.calcular(q["dias"]))


class Comparador(Vista):
    @permite("DUENIO", plan="PREMIUM")
    def get(self, request):
        q = self.consulta(ComparadorSerializer)
        items, totales = comparador.resumen(q["soloOportunidades"] == "true", q["q"])
        pagina, siguiente = por_posicion(items, q.get("cursor"), q["limit"])
        return Response({"items": pagina, "siguienteCursor": siguiente, "totales": totales})


class ComparadorProducto(Vista):
    @permite("DUENIO", plan="PREMIUM")
    def get(self, request, id):
        return Response(comparador.de_producto(obtener(self.kwargs["id"])))


class InflacionSerializer(serializers.Serializer):
    desde = Mes(required=False)
    hasta = Mes(required=False)

    def validate(self, datos):
        if len(datos) == 2:
            if datos["desde"] > datos["hasta"]:
                raise serializers.ValidationError(
                    {"desde": "El mes inicial no puede ser posterior al final."}
                )
            if tiempo.meses_entre(datos["desde"], datos["hasta"]) + 1 > inflacion.MESES_MAX:
                raise serializers.ValidationError({"hasta": inflacion.MUY_LARGO})
        return datos


class Inflacion(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        return Response(inflacion.comparar(**self.consulta(InflacionSerializer)))
