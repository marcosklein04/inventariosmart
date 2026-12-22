from django.conf import settings
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path

from inventario.admin import sitio
from inventario.errores import vista_404

urlpatterns = [
    path("api/v1/", include("inventario.urls")),
    path(f"api/{settings.ADMIN_URL}/", sitio.urls),
    # ponytail: los estilos del admin los sirve Django; son pocos y los usa una sola persona.
    re_path(r"^api/estaticos/(?P<path>.*)$", serve, {"insecure": True}),
    re_path("", vista_404),
]
handler404 = "inventario.errores.vista_404"
handler500 = "inventario.errores.vista_500"
