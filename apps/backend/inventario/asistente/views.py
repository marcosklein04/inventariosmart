from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, permite
from ..cursor import por_fecha
from ..validadores import PaginaSerializer, Texto, Uuid
from . import services


class MensajeSerializer(serializers.Serializer):
    conversacionId = Uuid("La conversación no es válida.", required=False)
    mensaje = Texto(
        max_length=1000,
        vacio="Escribí tu consulta.",
        largo="La consulta no puede superar los 1000 caracteres.",
        error_messages={"required": "Escribí tu consulta."},
    )


class Mensajes(Vista):
    @permite("DUENIO", plan="PREMIUM")
    def post(self, request):
        datos = self.cuerpo(MensajeSerializer)
        conversacion, mensaje = services.responder(
            datos["mensaje"], datos.get("conversacionId"), request.user
        )
        return Response(
            {"conversacionId": conversacion.id, "mensaje": services.a_mensaje(mensaje)}, status=201
        )


class Conversaciones(Vista):
    @permite("DUENIO", plan="PREMIUM")
    def get(self, request):
        q = self.consulta(PaginaSerializer)
        filas, siguiente = por_fecha(
            services.del_usuario(request.user), "actualizado_en", q.get("cursor"), q["limit"]
        )
        return Response(
            {
                "items": [services.a_conversacion(c) for c in filas],
                "siguienteCursor": siguiente,
            }
        )


class ConversacionDetalle(Vista):
    @permite("DUENIO", plan="PREMIUM")
    def get(self, request, id):
        conversacion = services.obtener(self.kwargs["id"], request.user)
        mensajes = conversacion.mensajes.order_by("creado_en", "id")
        return Response(
            {
                **services.a_conversacion(conversacion),
                "mensajes": [services.a_mensaje(m) for m in mensajes],
            }
        )
