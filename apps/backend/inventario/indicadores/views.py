from rest_framework.response import Response

from ..api import Vista
from . import services


class Indicadores(Vista):
    def get(self, request):
        return Response(services.obtener())
