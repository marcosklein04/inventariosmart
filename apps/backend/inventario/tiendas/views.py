from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, VistaPublica, permite
from ..validadores import Texto, TextoOpcional
from . import services


class PorPasos:
    """Llama a la tienda en el medio, así que no va todo en la transacción del pedido: cada paso
    abre la suya (`tenant.en_transaccion`)."""

    @classmethod
    def as_view(cls, **kwargs):
        return transaction.non_atomic_requests(super().as_view(**kwargs))


class ConectarSerializer(serializers.Serializer):
    # Sólo WooCommerce: la dirección de la tienda.
    url = TextoOpcional(max_length=300)


class VueltaSerializer(serializers.Serializer):
    code = Texto(max_length=500, vacio="Falta el código de autorización.")
    state = Texto(max_length=500, vacio="Falta el estado de la autorización.")


class Integraciones(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def get(self, request):
        return Response(services.estados())


class Integracion(PorPasos, Vista):
    # Sin exigir plan: quien baja a FREE tiene que poder cortar el acceso.
    @permite("DUENIO")
    def delete(self, request, plataforma):
        services.desconectar(plataforma)
        return Response(status=204)


class Conectar(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, plataforma):
        url = self.cuerpo(ConectarSerializer).get("url")
        return Response({"url": services.url_para_conectar(plataforma, url)})


class Volver(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, plataforma):
        datos = self.cuerpo(VueltaSerializer)
        services.volver(plataforma, datos["code"], datos["state"])
        return Response(services.estados())


class Sincronizar(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, plataforma):
        services.sincronizar(plataforma)
        return Response(services.estados())


class ActivarStock(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, plataforma):
        services.activar_stock(plataforma)
        return Response(services.estados())


class RegistrarPedido(PorPasos, Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, plataforma, id):
        services.registrar(plataforma, self.kwargs["id"])
        return Response(services.estados())


class Aviso(PorPasos, VistaPublica):
    """Avisos de Tienda Nube."""

    hacer = staticmethod(services.recibir_aviso)

    def post(self, request):
        # La firma se calcula sobre el cuerpo tal como llegó.
        self.hacer(request.body, request.headers.get("x-linkedstore-hmac-sha256"))
        return Response()


class AvisoCompradores(VistaPublica):
    """`customers/redact` y `customers/data_request` de Tienda Nube: no se guarda ningún dato de
    compradores."""

    def post(self, request):
        return Response()


class ClavesWoo(PorPasos, VistaPublica):
    def post(self, request):
        services.recibir_claves(request.body)
        return Response()
