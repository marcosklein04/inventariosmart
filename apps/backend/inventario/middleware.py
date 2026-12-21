import ipaddress

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse

from . import errores, tenant

VENTANA = 60
LIMITE = 120


class TenantMiddleware:
    """El comercio de un pedido no queda para el siguiente que atienda el mismo hilo."""

    def __init__(self, siguiente):
        self.siguiente = siguiente

    def __call__(self, request):
        tenant.salir()
        try:
            return self.siguiente(request)
        finally:
            tenant.salir()


class CorsMiddleware:
    """Permite a la web en otro puerto o dominio (CORS_ORIGINS). En el servidor comparten dominio."""

    def __init__(self, siguiente):
        self.siguiente = siguiente

    def __call__(self, request):
        origen = request.headers.get("Origin")
        previa = request.method == "OPTIONS" and "Access-Control-Request-Method" in request.headers
        respuesta = HttpResponse(status=204) if previa else self.siguiente(request)
        respuesta.headers["Vary"] = "Origin"
        if origen in settings.CORS_ORIGINS:
            respuesta.headers["Access-Control-Allow-Origin"] = origen
            if previa:
                respuesta.headers["Access-Control-Allow-Methods"] = "GET,POST,PATCH,DELETE,OPTIONS"
                respuesta.headers["Access-Control-Allow-Headers"] = (
                    "Authorization,Content-Type,Idempotency-Key"
                )
        return respuesta


def ip_cliente(request):
    """Detrás de nginx, la que informa el proxy. Sólo se le cree a una dirección privada."""
    ip = request.META["REMOTE_ADDR"]
    if ipaddress.ip_address(ip).is_private:
        ip = request.headers.get("X-Forwarded-For", ip).split(",")[-1].strip()
    return ip


class LimiteMiddleware:
    """120 pedidos por minuto por cliente y ruta.

    ponytail: la cuenta vive en la memoria del proceso; con más de un proceso de gunicorn, cada uno
    lleva la suya. Si hace falta exacta, CACHES con Redis.
    """

    def __init__(self, siguiente):
        self.siguiente = siguiente

    def __call__(self, request):
        respuesta = self.siguiente(request)
        restantes = getattr(request, "pedidos_restantes", None)
        if restantes is not None:
            respuesta.headers["X-RateLimit-Limit-global"] = LIMITE
            respuesta.headers["X-RateLimit-Remaining-global"] = max(restantes, 0)
        return respuesta

    def process_view(self, request, vista, args, kwargs):
        clase = getattr(vista, "view_class", None)
        if clase is None or getattr(clase, "sin_limite", False):
            return None
        clave = f"limite:{clase.__name__}:{request.method}:{ip_cliente(request)}"
        cache.add(clave, 0, VENTANA)
        try:
            usados = cache.incr(clave)
        except ValueError:  # venció entre las dos líneas
            usados = 1
        request.pedidos_restantes = LIMITE - usados
        if usados > LIMITE:
            return JsonResponse(
                errores.generico(429).cuerpo(), status=429, headers={"Retry-After": VENTANA}
            )
        return None
