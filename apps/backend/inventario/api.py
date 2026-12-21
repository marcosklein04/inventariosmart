"""Base de las vistas: permisos por método, cuerpo validado y campos que un EMPLEADO no ve."""

import re
import uuid
from datetime import UTC

from rest_framework.response import Response
from rest_framework.views import APIView

from . import errores, tenant
from .acceso import FirebaseAuth
from .planes import plan_cumple

SENSIBLE = re.compile(r"^(costo|margen)", re.IGNORECASE)


def permite(*roles, plan=None):
    """`@permite("DUENIO", plan="PRO")` sobre un método; sin roles, cualquiera del comercio."""

    def decorar(metodo):
        metodo.roles, metodo.plan = roles, plan
        return metodo

    return decorar


class Vista(APIView):
    authentication_classes = [FirebaseAuth]
    permission_classes = []

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        metodo = getattr(self, request.method.lower(), None)
        roles, plan = getattr(metodo, "roles", ()), getattr(metodo, "plan", None)
        if roles and request.user.rol not in roles:
            raise errores.sin_permiso()
        if plan and not plan_cumple(request.user.comercio.plan, plan):
            raise errores.plan_requerido(plan)
        for nombre, valor in kwargs.items():
            if nombre == "id" or nombre.endswith("_id"):
                self.kwargs[nombre] = leer_uuid(valor)

    def finalize_response(self, request, response, *args, **kwargs):
        quien = tenant.actual()
        if quien and quien.rol == "EMPLEADO" and isinstance(response, Response):
            response.data = omitir_sensibles(response.data)
        return super().finalize_response(request, response, *args, **kwargs)

    def cuerpo(self, serializer):
        return self._validar(serializer, self.request.data)

    def consulta(self, serializer):
        return self._validar(serializer, self.request.query_params.dict())

    @staticmethod
    def _validar(serializer, datos):
        s = serializer(data=datos)
        s.is_valid(raise_exception=True)
        return s.validated_data


class VistaPublica(Vista):
    authentication_classes = []


def leer_uuid(valor):
    try:
        leido = uuid.UUID(valor)
    except ValueError:
        leido = None
    if leido is None or leido.version != 4:
        raise errores.validacion()
    return leido


def omitir_sensibles(valor):
    """Costos y márgenes no le llegan a un EMPLEADO, en ninguna respuesta (CP-11.4b)."""
    if isinstance(valor, (list, tuple)):
        return [omitir_sensibles(v) for v in valor]
    if isinstance(valor, dict):
        return {k: omitir_sensibles(v) for k, v in valor.items() if not SENSIBLE.match(str(k))}
    return valor


def iso(fecha):
    """2026-12-21T15:46:47.811Z, como la espera la web."""
    if fecha is None:
        return None
    return fecha.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{fecha.microsecond // 1000:03d}Z"


def sin_ceros(numero):
    """21.00 → "21"; 10.50 → "10.5"."""
    return f"{numero.normalize():f}"
