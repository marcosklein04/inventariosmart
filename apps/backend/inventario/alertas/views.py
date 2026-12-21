from django.db.models import Q
from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, permite
from ..cursor import codificar, decodificar, invalido
from ..models import EstadoAlerta
from ..validadores import PaginaSerializer
from . import services


class ConsultaSerializer(PaginaSerializer):
    estado = serializers.ChoiceField([*EstadoAlerta.values, "TODAS"], default="ACTIVA")


class AccionSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(
        ["ATENDER", "POSPONER"],
        error_messages=dict.fromkeys(
            ("invalid_choice", "required", "null"), "La acción debe ser ATENDER o POSPONER."
        ),
    )


class Alertas(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        q = self.consulta(ConsultaSerializer)
        consulta = services.listar(q["estado"])
        if "cursor" in q:
            cobertura, id_ = decodificar(q["cursor"], 2)
            try:
                cobertura, id_ = int(cobertura), serializers.UUIDField().to_internal_value(id_)
            except (ValueError, serializers.ValidationError) as exc:
                raise invalido() from exc
            consulta = consulta.filter(
                Q(cobertura__gt=cobertura) | Q(cobertura=cobertura, id__gt=id_)
            )
        filas = list(consulta[: q["limit"] + 1])
        pagina = filas[: q["limit"]]
        siguiente = None
        if len(filas) > q["limit"]:
            siguiente = codificar(str(pagina[-1].cobertura), str(pagina[-1].id))
        return Response(
            {"items": [services.a_alerta(a) for a in pagina], "siguienteCursor": siguiente}
        )


class ResumenAlertas(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        return Response(services.resumen())


class Recalcular(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        return Response(services.recalcular())


class AlertaDetalle(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request, id):
        return Response(services.a_alerta(services.obtener(self.kwargs["id"])))

    @permite("DUENIO", plan="PRO")
    def patch(self, request, id):
        accion = self.cuerpo(AccionSerializer)["accion"]
        return Response(services.a_alerta(services.accionar(self.kwargs["id"], accion)))
