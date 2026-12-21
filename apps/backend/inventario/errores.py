"""Forma única de error de la API: { code, message, details }, con el mensaje en español."""

import logging

from django.core.exceptions import RequestDataTooBig
from django.http import Http404, JsonResponse
from rest_framework import exceptions as drf
from rest_framework.response import Response
from rest_framework.views import set_rollback

log = logging.getLogger("inventario")

GENERICOS = {
    400: ("VALIDACION", "Los datos enviados no son válidos."),
    401: ("NO_AUTENTICADO", "Tenés que iniciar sesión para continuar."),
    403: ("SIN_PERMISO", "No tenés permiso para realizar esta acción."),
    404: ("NO_ENCONTRADO", "No encontramos lo que buscás."),
    413: ("VALIDACION", "El pedido es demasiado grande."),
    415: ("VALIDACION", "Los datos enviados no son válidos."),
    429: ("ERROR_INTERNO", "Demasiadas solicitudes. Esperá un momento y volvé a intentar."),
    500: (
        "ERROR_INTERNO",
        "Ocurrió un error inesperado. Ya quedó registrado; intentá de nuevo en unos minutos.",
    ),
}


class ErrorApi(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details

    def cuerpo(self):
        cuerpo = {"code": self.code, "message": self.message}
        return cuerpo if self.details is None else {**cuerpo, "details": self.details}


def no_autenticado(mensaje=GENERICOS[401][1]):
    return ErrorApi(401, "NO_AUTENTICADO", mensaje)


def sin_permiso(mensaje=GENERICOS[403][1]):
    return ErrorApi(403, "SIN_PERMISO", mensaje)


def no_encontrado(mensaje=GENERICOS[404][1]):
    return ErrorApi(404, "NO_ENCONTRADO", mensaje)


def conflicto(mensaje, details=None):
    return ErrorApi(409, "CONFLICTO", mensaje, details)


def email_sin_verificar():
    return ErrorApi(
        409,
        "EMAIL_SIN_VERIFICAR",
        "Te invitaron a un comercio con este email. Para entrar, pedí el correo de verificación y "
        "abrí el enlace.",
    )


def plan_requerido(plan_minimo, mensaje=None):
    return ErrorApi(
        402,
        "PLAN_REQUERIDO",
        mensaje or f"Esta función está disponible a partir del plan {plan_minimo}.",
        {"planMinimo": plan_minimo},
    )


def limite_alcanzado(mensaje, details=None):
    return ErrorApi(429, "LIMITE_ALCANZADO", mensaje, details)


def servicio_no_disponible(mensaje):
    return ErrorApi(503, "SERVICIO_NO_DISPONIBLE", mensaje)


def validacion(mensaje=GENERICOS[400][1], details=None):
    return ErrorApi(400, "VALIDACION", mensaje, details)


def generico(status):
    return ErrorApi(status, *GENERICOS.get(status, GENERICOS[500]))


def por_campo(errores, prefijo=""):
    """Los errores de un serializer como { "items.0.cantidad": "mensaje" }: el primero de cada campo."""
    if isinstance(errores, dict):
        pares = errores.items()
    elif errores and all(isinstance(e, (dict, list)) for e in errores):
        pares = enumerate(errores)
    else:
        return {prefijo or "_": str(errores[0])} if errores else {}
    salida = {}
    for clave, valor in pares:
        ruta = prefijo if clave == "_" else f"{prefijo}.{clave}" if prefijo else str(clave)
        salida |= {k: v for k, v in por_campo(valor, ruta).items() if k not in salida}
    return salida


def normalizar(exc) -> ErrorApi:
    if isinstance(exc, ErrorApi):
        return exc
    if isinstance(exc, drf.ValidationError):
        return validacion(details=por_campo(exc.detail))
    if isinstance(exc, (Http404, drf.MethodNotAllowed)):
        return generico(404)
    if isinstance(exc, RequestDataTooBig):
        return generico(413)
    if isinstance(exc, drf.APIException) and exc.status_code < 500:
        return generico(exc.status_code)
    log.error("Error no controlado", exc_info=exc)
    return generico(500)


def manejador(exc, contexto):
    """EXCEPTION_HANDLER de DRF. Un error deshace todo lo que hizo el pedido."""
    set_rollback()
    error = normalizar(exc)
    return Response(error.cuerpo(), status=error.status)


def vista_404(request, exception=None, **_):
    error = generico(404)
    return JsonResponse(error.cuerpo(), status=404)


def vista_500(request):
    error = generico(500)
    return JsonResponse(error.cuerpo(), status=500)
