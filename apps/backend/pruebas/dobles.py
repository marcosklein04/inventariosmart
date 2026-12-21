from rest_framework.response import Response

from inventario.api import Vista
from inventario.firebase import Identidad


def verificar(token):
    """`sim:<uid>:<email>[:<nombre>]`; con `simnv:` el email no está verificado."""
    prefijo, uid, email, nombre = (token.split(":") + ["", "", ""])[:4]
    if prefijo not in ("sim", "simnv") or not uid:
        raise ValueError("token inválido")
    return Identidad(uid, email or None, prefijo == "sim", nombre or None)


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
