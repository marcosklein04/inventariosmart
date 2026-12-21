import re

from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, permite
from ..models import Comercio, ReporteSemanal
from . import services

MAX_EXTRA = 5


class SemanaField(serializers.CharField):
    def to_internal_value(self, dato):
        if not isinstance(dato, str) or not re.fullmatch(r"[0-9]{4}-W[0-9]{2}", dato):
            raise serializers.ValidationError(
                "La semana debe tener el formato AAAA-Www (por ejemplo 2026-W38)."
            )
        try:
            services.lunes_de(dato)
        except ValueError as exc:
            raise serializers.ValidationError("Esa semana no existe en ese año.") from exc
        return dato


class GenerarSerializer(serializers.Serializer):
    semana = SemanaField(default=services.semana_actual)
    # true: envía el correo aunque ya se haya enviado.
    enviar = serializers.BooleanField(default=False)


class ConsultaSerializer(serializers.Serializer):
    cursor = serializers.CharField(max_length=400, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=52, default=12)


class AjustesSerializer(serializers.Serializer):
    activo = serializers.BooleanField(required=False)
    destinatariosExtra = serializers.ListField(
        child=serializers.CharField(allow_blank=True),
        required=False,
        max_length=MAX_EXTRA,
        error_messages={"max_length": f"Hasta {MAX_EXTRA} destinatarios extra."},
    )

    def validate_destinatariosExtra(self, correos):
        try:
            for c in correos:
                serializers.EmailField().run_validation(c)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError("Alguno de los correos no es válido.") from exc
        if len({c.lower() for c in correos}) != len(correos):
            raise serializers.ValidationError("Hay correos repetidos.")
        return correos

    def validate(self, datos):
        if not datos:
            raise serializers.ValidationError("No hay nada para cambiar.")
        return datos


class Ajustes(Vista):
    @staticmethod
    def _respuesta(comercio):
        return Response(
            {
                "activo": comercio.reportes_activos,
                "destinatariosExtra": comercio.reportes_destinatarios,
            }
        )

    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        return self._respuesta(request.user.comercio)

    @permite("DUENIO", plan="PRO")
    def patch(self, request):
        datos = self.cuerpo(AjustesSerializer)
        comercio = Comercio.objects.get(id=request.user.comercio_id)
        comercio.reportes_activos = datos.get("activo", comercio.reportes_activos)
        comercio.reportes_destinatarios = datos.get(
            "destinatariosExtra", comercio.reportes_destinatarios
        )
        comercio.save(update_fields=["reportes_activos", "reportes_destinatarios"])
        return self._respuesta(comercio)


class Reportes(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        q = self.consulta(ConsultaSerializer)
        services.generar_ultima_cerrada()
        consulta = ReporteSemanal.objects.order_by("-semana")
        if "cursor" in q:
            consulta = consulta.filter(semana__lt=q["cursor"])
        filas = list(consulta[: q["limit"] + 1])
        pagina = filas[: q["limit"]]
        return Response(
            {
                "items": [services.a_resumen(r) for r in pagina],
                "siguienteCursor": pagina[-1].semana if len(filas) > q["limit"] else None,
            }
        )


class GenerarReporte(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        datos = self.cuerpo(GenerarSerializer)
        automatico = "una_vez" if request.user.comercio.reportes_activos else "nunca"
        reporte = services.generar(datos["semana"], "siempre" if datos["enviar"] else automatico)
        return Response(services.a_reporte(reporte))


class ReporteDetalle(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request, id):
        return Response(services.a_reporte(services.obtener(self.kwargs["id"])))


class ReenviarReporte(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        reporte = services.obtener(self.kwargs["id"])
        services.enviar_reporte(reporte)
        return Response(services.a_reporte(reporte))
