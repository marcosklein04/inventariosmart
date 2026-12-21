from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, VistaPublica, permite
from ..validadores import Texto
from . import services


class PorPasos:
    """Llama a la tienda en el medio, así que no va todo en la transacción del pedido: cada paso
    abre la suya (`tenant.en_transaccion`)."""

    @classmethod
    def as_view(cls, **kwargs):
        return transaction.non_atomic_requests(super().as_view(**kwargs))


class VueltaSerializer(serializers.Serializer):
    code = Texto(max_length=500, vacio="Falta el código de autorización.")
    state = Texto(max_length=500, vacio="Falta el estado de la autorización.")


class Integracion(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def get(self, request):
        return Response(services.estado())

    # Sin exigir plan: quien baja a FREE tiene que poder cortar el acceso.
    @permite("DUENIO")
    def delete(self, request):
        services.desconectar()
        return Response(status=204)


class Conectar(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        return Response({"url": services.url_para_conectar()})


class Volver(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        datos = self.cuerpo(VueltaSerializer)
        services.volver(datos["code"], datos["state"])
        return Response(services.estado())


class Sincronizar(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        services.sincronizar()
        return Response(services.estado())


class ActivarStock(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        services.activar_stock()
        return Response(services.estado())


class RegistrarPedido(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        services.registrar(self.kwargs["id"])
        return Response(services.estado())


class Aviso(PorPasos, VistaPublica):
    hacer = staticmethod(services.recibir_aviso)

    def post(self, request):
        # La firma se calcula sobre el cuerpo tal como llegó.
        self.hacer(request.body, request.headers.get("x-linkedstore-hmac-sha256"))
        return Response()


class AvisoCompradores(VistaPublica):
    """`customers/redact` y `customers/data_request`: no se guarda ningún dato de compradores."""

    def post(self, request):
        return Response()
