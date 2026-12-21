from django.db.models import Count
from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, permite
from ..cursor import por_fecha
from ..models import EstadoOrdenCompra, OrdenCompra
from ..validadores import (
    Entero,
    Fecha,
    PaginaSerializer,
    Texto,
    TextoOpcional,
    Uuid,
    sin_repetidos,
)
from . import services


def _cantidad(minimo, bajo):
    return Entero(
        "La cantidad",
        minimo=minimo,
        maximo=1_000_000,
        bajo=bajo,
        alto="La cantidad no puede superar 1.000.000.",
    )


class ItemSerializer(serializers.Serializer):
    productoId = Uuid("Elegí un producto.")
    cantidad = _cantidad(1, "La cantidad debe ser al menos 1.")
    alertaId = Uuid(required=False, allow_null=True)


def _items(serializer, **kwargs):
    return serializer(
        many=True,
        max_length=200,
        error_messages={
            "empty": "La orden necesita al menos un producto.",
            "max_length": "Una orden no puede tener más de 200 productos.",
        },
        **kwargs,
    )


class OrdenSerializer(serializers.Serializer):
    proveedorId = Uuid("Elegí un proveedor.")
    items = _items(ItemSerializer, allow_empty=False)
    notas = TextoOpcional(max_length=500, largo="Las notas no pueden superar los 500 caracteres.")

    def validate_items(self, items):
        return sin_repetidos(items, "Hay productos repetidos en la orden.")


class OrdenPatchSerializer(OrdenSerializer):
    proveedorId = Uuid("Elegí un proveedor.", required=False)
    items = _items(ItemSerializer, allow_empty=False, required=False)
    asunto = Texto(
        required=False,
        max_length=200,
        vacio="El asunto no puede estar vacío.",
        largo="El asunto no puede superar los 200 caracteres.",
    )
    texto = Texto(
        required=False,
        max_length=10_000,
        vacio="El texto no puede estar vacío.",
        largo="El texto no puede superar los 10.000 caracteres.",
    )
    # Descarta el texto editado y vuelve al generado.
    regenerarTexto = serializers.BooleanField(required=False)

    def validate(self, datos):
        if not datos:
            raise serializers.ValidationError("No hay nada para cambiar.")
        return datos


class ConfirmarSerializer(serializers.Serializer):
    canal = serializers.ChoiceField(
        ["EMAIL", "WHATSAPP"],
        required=False,
        error_messages={"invalid_choice": "Elegí correo o WhatsApp."},
    )


class ItemRecibidoSerializer(serializers.Serializer):
    productoId = Uuid("Elegí un producto.")
    cantidad = _cantidad(0, "La cantidad no puede ser negativa.")


class RecepcionSerializer(serializers.Serializer):
    # La versión que se está viendo: evita registrar dos veces la misma entrega.
    actualizadoEn = Fecha(
        error_messages=dict.fromkeys(("invalid", "required", "null"), "Volvé a abrir la orden.")
    )
    items = _items(ItemRecibidoSerializer)
    actualizarCostos = serializers.BooleanField(default=False)
    # Lo que falta no va a llegar: la orden queda RECIBIDA igual.
    cerrar = serializers.BooleanField(default=False)

    def validate(self, datos):
        sin_repetidos(datos["items"], {"items": "Hay productos repetidos."})
        if not datos["cerrar"] and not any(i["cantidad"] > 0 for i in datos["items"]):
            raise serializers.ValidationError(
                {"items": "Indicá cuánto llegó de al menos un producto."}
            )
        return datos


class ConsultaSerializer(PaginaSerializer):
    estado = serializers.ChoiceField([*EstadoOrdenCompra.values, "TODAS"], default="TODAS")


class SugerenciaSerializer(serializers.Serializer):
    severidad = serializers.ChoiceField(["CRITICA", "TODAS"], default="CRITICA")


class Sugerencia(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        return Response(services.sugerir(self.consulta(SugerenciaSerializer)["severidad"]))


class Ordenes(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        q = self.consulta(ConsultaSerializer)
        consulta = OrdenCompra.objects.select_related("proveedor").annotate(cuantos=Count("items"))
        if q["estado"] != "TODAS":
            consulta = consulta.filter(estado=q["estado"])
        filas, siguiente = por_fecha(consulta, "creado_en", q.get("cursor"), q["limit"])
        return Response(
            {
                "items": [services.a_resumen(o, o.cuantos) for o in filas],
                "siguienteCursor": siguiente,
            }
        )

    @permite("DUENIO", plan="PRO")
    def post(self, request):
        orden = services.crear(self.cuerpo(OrdenSerializer), request.user)
        return Response(services.a_orden(orden), status=201)


class OrdenDetalle(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request, id):
        return Response(services.a_orden(services.obtener(self.kwargs["id"])))

    @permite("DUENIO", plan="PRO")
    def patch(self, request, id):
        datos = self.cuerpo(OrdenPatchSerializer)
        return Response(services.a_orden(services.editar(self.kwargs["id"], datos, request.user)))


class Confirmar(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        canal = self.cuerpo(ConfirmarSerializer).get("canal")
        return Response(
            services.a_orden(services.confirmar(self.kwargs["id"], canal, request.user))
        )


class MarcarEnviada(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        return Response(services.a_orden(services.marcar_enviada(self.kwargs["id"])))


class Recibir(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        datos = self.cuerpo(RecepcionSerializer)
        return Response(services.a_orden(services.recibir(self.kwargs["id"], datos)))


class Cancelar(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        return Response(services.a_orden(services.cancelar(self.kwargs["id"])))
