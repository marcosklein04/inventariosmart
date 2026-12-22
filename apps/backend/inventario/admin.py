"""Admin de Django: para mirar los datos de todos los comercios. Sólo se edita el comercio.

Lo demás es de lectura: un movimiento, un producto o un usuario cambiados por fuera de la API dejan
el stock y los permisos inconsistentes.
"""

from functools import wraps

from django.apps import apps
from django.contrib import admin
from django.core.cache import cache
from django.http import HttpResponse

from . import tenant
from .middleware import ip_cliente

INTENTOS = 10  # de ingreso por IP cada 10 minutos


class Sitio(admin.AdminSite):
    site_header = site_title = "InventarioSmart · Admin"
    index_title = "Datos"

    def admin_view(self, view, cacheable=False):
        interna = super().admin_view(view, cacheable)

        # La base sólo deja ver un comercio por transacción (RLS): el admin los ve todos.
        @wraps(interna)
        def envuelta(request, *args, **kwargs):
            ficha = tenant._admin.set(True)
            try:
                with tenant.como_sistema():
                    return interna(request, *args, **kwargs)
            finally:
                tenant._admin.reset(ficha)

        return envuelta

    def login(self, request, extra_context=None):
        if request.method == "POST":
            clave = f"admin-login:{ip_cliente(request)}"
            cache.add(clave, 0, 600)
            if cache.incr(clave) > INTENTOS:
                return HttpResponse("Demasiados intentos. Probá en 10 minutos.", status=429)
        return super().login(request, extra_context)


sitio = Sitio(name="admin")


class Lectura(admin.ModelAdmin):
    def get_list_display(self, request):
        campos = self.model._meta.concrete_fields
        return [f.name for f in campos if not f.is_relation and f.name != "id"][:6]

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ComercioAdmin(admin.ModelAdmin):
    list_display = ["nombre", "plan", "cuit", "creado_en"]
    list_filter = ["plan"]
    search_fields = ["nombre", "cuit"]
    ordering = ["-creado_en"]

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for modelo in apps.get_app_config("inventario").get_models():
    sitio.register(modelo, ComercioAdmin if modelo.__name__ == "Comercio" else Lectura)
