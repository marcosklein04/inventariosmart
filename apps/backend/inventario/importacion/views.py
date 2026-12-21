from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ..api import Vista, permite
from ..planillas import LIMITE_FILAS, leer_archivo
from ..productos.serializers import ProductoSerializer
from ..productos.services import normalizar_codigo
from . import services


class FilaSerializer(serializers.Serializer):
    fila = serializers.IntegerField()
    codigo = serializers.CharField(allow_blank=True)
    estado = serializers.ChoiceField(["NUEVO", "ACTUALIZA"])
    datos = ProductoSerializer()


class ConfirmarSerializer(serializers.Serializer):
    filas = FilaSerializer(
        many=True,
        allow_empty=False,
        max_length=LIMITE_FILAS,
        error_messages={
            "empty": "No hay productos para importar.",
            "max_length": f"Hasta {LIMITE_FILAS} filas por importación.",
        },
    )

    def validate_filas(self, filas):
        if len({normalizar_codigo(f["datos"]["codigo"]) for f in filas}) != len(filas):
            raise serializers.ValidationError("Hay códigos repetidos en la importación.")
        return filas


class VistaPrevia(Vista):
    parser_classes = [MultiPartParser]

    @permite("DUENIO")
    def post(self, request):
        return Response(services.vista_previa(leer_archivo(request), request.user.comercio))


class Confirmar(Vista):
    @permite("DUENIO")
    def post(self, request):
        filas = self.cuerpo(ConfirmarSerializer)["filas"]
        return Response(services.confirmar(filas), status=201)
