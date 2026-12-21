from django.urls import path

from .cuenta import views as cuenta

urlpatterns = [
    path("health", cuenta.Health.as_view()),
    path("me", cuenta.Me.as_view()),
    path("me/onboarding", cuenta.Onboarding.as_view()),
    path("comercio", cuenta.MiComercio.as_view()),
    path("users", cuenta.Usuarios.as_view()),
    path("users/<str:id>", cuenta.UsuarioDetalle.as_view()),
    path("plan", cuenta.MiPlan.as_view()),
    path("plan/change", cuenta.CambiarPlan.as_view()),
    path("plan/history", cuenta.HistorialPlan.as_view()),
]
