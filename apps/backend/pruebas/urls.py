from django.urls import path
from rest_framework.response import Response

from config.urls import handler404, handler500, urlpatterns as rutas
from inventario.api import Vista


class Sensible(Vista):
    """Recurso con campos que un EMPLEADO no ve (CP-11.4b)."""

    def get(self, request):
        return Response(
            {
                "nombre": "Filtro Aire FA-220",
                "precioVenta": "3900.00",
                "costo": "2340.00",
                "margenBruto": "38.4",
                "margenNeto": "28.9",
                "proveedor": {"nombre": "AutoParts", "costoUltimaLista": "2340.00"},
                "historial": [{"fecha": "2026-09-01", "costo": "2200.00"}],
            }
        )


urlpatterns = [path("api/v1/_test/sensible", Sensible.as_view()), *rutas]
__all__ = ["handler404", "handler500", "urlpatterns"]
