from django.urls import include, path, re_path

from inventario.errores import vista_404

urlpatterns = [
    path("api/v1/", include("inventario.urls")),
    re_path("", vista_404),
]
handler404 = "inventario.errores.vista_404"
handler500 = "inventario.errores.vista_500"
