from django.urls import path

from config.urls import handler404, handler500, urlpatterns as rutas

from .dobles import Sensible, Tarea

urlpatterns = [
    path("api/v1/_test/sensible", Sensible.as_view()),
    path("api/v1/_test/tarea", Tarea.as_view()),
    *rutas,
]
__all__ = ["handler404", "handler500", "urlpatterns"]
