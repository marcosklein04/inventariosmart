from rest_framework import serializers
from rest_framework.response import Response

from .. import tenant
from ..api import Vista, permite
from ..models import Gasto, PeriodicidadGasto, TipoGasto
from ..tiempo import a_mes, mes_actual, primer_dia
from ..validadores import Mes, Monto, Texto, TextoOpcional
from . import services


class ConsultaSerializer(serializers.Serializer):
    periodo = Mes(default=mes_actual)
    tipo = serializers.ChoiceField(TipoGasto.choices, required=False)


class GastoSerializer(serializers.Serializer):
    concepto = Texto(
        min_length=2,
        max_length=120,
        vacio="El concepto debe tener al menos 2 caracteres.",
        largo="El concepto no puede superar los 120 caracteres.",
    )
    tipo = serializers.ChoiceField(TipoGasto.choices)
    importe = Monto()
    periodo = Mes()
    periodicidad = serializers.ChoiceField(PeriodicidadGasto.choices)
    fin = Mes(required=False, allow_null=True)
    notas = TextoOpcional(max_length=300, largo="Las notas no pueden superar los 300 caracteres.")

    def validate_importe(self, valor):
        if valor <= 0:
            raise serializers.ValidationError("El importe debe ser mayor a 0.")
        return valor

    def validate(self, datos):
        if not datos:
            raise serializers.ValidationError("No hay nada para actualizar.")
        # Contra lo que queda guardado: en una edición faltan los campos que no cambian.
        previo = self.instance
        queda = {
            "periodo": previo and a_mes(previo.periodo),
            "periodicidad": previo and previo.periodicidad,
            "fin": previo and previo.fin and a_mes(previo.fin),
            **datos,
        }
        if queda["fin"] and queda["periodicidad"] == "UNICO":
            raise serializers.ValidationError({"fin": "Un gasto único no lleva fin."})
        if queda["fin"] and queda["fin"] < queda["periodo"]:
            raise serializers.ValidationError(
                {"fin": "El fin no puede ser anterior al mes de inicio."}
            )
        for campo in ("periodo", "fin"):
            if datos.get(campo):
                datos[campo] = primer_dia(datos[campo])
        return datos


class Gastos(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        q = self.consulta(ConsultaSerializer)
        gastos = services.del_mes(q["periodo"], q.get("tipo"))
        return Response(
            {
                "periodo": q["periodo"],
                "items": [
                    {**services.a_gasto(g), "importeMes": importe} for g, importe in gastos
                ],
                "totales": services.totalizar(gastos),
            }
        )

    @permite("DUENIO")
    def post(self, request):
        quien = tenant.requerido()
        gasto = Gasto.objects.create(
            comercio_id=quien.comercio_id,
            usuario=request.user,
            **self.cuerpo(GastoSerializer),
        )
        return Response(services.a_gasto(gasto), status=201)


class ResumenGastos(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        return Response(services.resumen(self.consulta(ConsultaSerializer)["periodo"]))


class GastoDetalle(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request, id):
        return Response(services.a_gasto(services.obtener(self.kwargs["id"])))

    @permite("DUENIO")
    def patch(self, request, id):
        gasto = services.obtener(self.kwargs["id"])
        s = GastoSerializer(gasto, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        for campo, valor in s.validated_data.items():
            setattr(gasto, campo, valor)
        gasto.save()
        return Response(services.a_gasto(gasto))

    @permite("DUENIO")
    def delete(self, request, id):
        """Borrado físico: los gastos no forman parte del historial inmutable."""
        services.obtener(self.kwargs["id"]).delete()
        return Response(status=204)
