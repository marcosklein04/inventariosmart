from django.urls import path

from .alertas import views as alertas
from .analisis import views as analisis
from .asistente import views as asistente
from .cuenta import views as cuenta
from .exportar import views as exportar
from .gastos import views as gastos
from .importacion import views as importacion
from .indicadores import views as indicadores
from .movimientos import views as movimientos
from .ordenes import views as ordenes
from .productos import views as productos
from .proveedores import views as proveedores
from .remarcacion import views as remarcacion
from .reportes import views as reportes
from .tiendanube import services as tienda_nube
from .tiendanube import views as tiendanube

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
    path("suppliers", proveedores.Proveedores.as_view()),
    path("suppliers/<str:id>", proveedores.ProveedorDetalle.as_view()),
    path("suppliers/<str:id>/prices", proveedores.Costos.as_view()),
    path("suppliers/<str:id>/price-list/preview", proveedores.ListaVistaPrevia.as_view()),
    path("suppliers/<str:id>/price-list", proveedores.ListaConfirmar.as_view()),
    path("expenses", gastos.Gastos.as_view()),
    path("expenses/summary", gastos.ResumenGastos.as_view()),
    path("expenses/<str:id>", gastos.GastoDetalle.as_view()),
    path("dashboard", analisis.Panel.as_view()),
    path("profitability/products", analisis.Rentabilidad.as_view()),
    path("profitability/summary", analisis.ResumenRentabilidad.as_view()),
    path("stockouts", analisis.Quiebres.as_view()),
    path("dead-stock", analisis.StockParado.as_view()),
    path("alerts", alertas.Alertas.as_view()),
    path("alerts/summary", alertas.ResumenAlertas.as_view()),
    path("alerts/recalculate", alertas.Recalcular.as_view()),
    path("alerts/<str:id>", alertas.AlertaDetalle.as_view()),
    path("purchase-orders", ordenes.Ordenes.as_view()),
    path("purchase-orders/suggest", ordenes.Sugerencia.as_view()),
    path("purchase-orders/<str:id>", ordenes.OrdenDetalle.as_view()),
    path("purchase-orders/<str:id>/confirm", ordenes.Confirmar.as_view()),
    path("purchase-orders/<str:id>/mark-sent", ordenes.MarcarEnviada.as_view()),
    path("purchase-orders/<str:id>/receive", ordenes.Recibir.as_view()),
    path("purchase-orders/<str:id>/cancel", ordenes.Cancelar.as_view()),
    path("reports/settings", reportes.Ajustes.as_view()),
    path("reports/weekly", reportes.Reportes.as_view()),
    path("reports/weekly/generate", reportes.GenerarReporte.as_view()),
    path("reports/weekly/<str:id>", reportes.ReporteDetalle.as_view()),
    path("reports/weekly/<str:id>/resend", reportes.ReenviarReporte.as_view()),
    path("supplier-comparison", analisis.Comparador.as_view()),
    path("products/<str:id>/supplier-comparison", analisis.ComparadorProducto.as_view()),
    path("indicators", indicadores.Indicadores.as_view()),
    path("insights/inflation", analisis.Inflacion.as_view()),
    path("repricing/preview", remarcacion.VistaPrevia.as_view()),
    path("repricing/apply", remarcacion.Aplicar.as_view()),
    path("repricing/batches", remarcacion.Lotes.as_view()),
    path("repricing/batches/<str:id>", remarcacion.LoteDetalle.as_view()),
    path("repricing/batches/<str:id>/revert", remarcacion.Deshacer.as_view()),
    path("assistant/messages", asistente.Mensajes.as_view()),
    path("assistant/conversations", asistente.Conversaciones.as_view()),
    path("assistant/conversations/<str:id>", asistente.ConversacionDetalle.as_view()),
    path("integrations/tiendanube", tiendanube.Integracion.as_view()),
    path("integrations/tiendanube/connect", tiendanube.Conectar.as_view()),
    path("integrations/tiendanube/callback", tiendanube.Volver.as_view()),
    path("integrations/tiendanube/sync", tiendanube.Sincronizar.as_view()),
    path("integrations/tiendanube/stock", tiendanube.ActivarStock.as_view()),
    path("integrations/tiendanube/orders/<str:id>/register", tiendanube.RegistrarPedido.as_view()),
    path("integrations/tiendanube/webhook", tiendanube.Aviso.as_view()),
    path(
        "integrations/tiendanube/webhook/store-redact",
        tiendanube.Aviso.as_view(hacer=tienda_nube.borrar_tienda),
    ),
    path("integrations/tiendanube/webhook/customers", tiendanube.AvisoCompradores.as_view()),
    path("export/products", exportar.Productos.as_view()),
    path("export/movements", exportar.Movimientos.as_view()),
    path("export/profitability", exportar.Rentabilidad.as_view()),
    path("import/preview", importacion.VistaPrevia.as_view()),
    path("import/commit", importacion.Confirmar.as_view()),
]
