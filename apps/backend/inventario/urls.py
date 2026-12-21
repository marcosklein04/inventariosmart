from django.urls import path

from .cuenta import views as cuenta
from .importacion import views as importacion
from .movimientos import views as movimientos
from .productos import views as productos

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
    path("products", productos.Productos.as_view()),
    path("products/<str:id>", productos.ProductoDetalle.as_view()),
    path("products/<str:id>/prices", productos.HistorialCostos.as_view()),
    path("products/<str:id>/price-history", productos.HistorialPrecios.as_view()),
    path("movements", movimientos.Movimientos.as_view()),
    path("movements/sale", movimientos.Venta.as_view()),
    path("movements/<str:id>", movimientos.MovimientoDetalle.as_view()),
    path("movements/<str:id>/anular", movimientos.Anular.as_view()),
    path("import/preview", importacion.VistaPrevia.as_view()),
    path("import/commit", importacion.Confirmar.as_view()),
]
