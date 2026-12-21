from django.core.management.base import BaseCommand

from inventario.reportes import services


class Command(BaseCommand):
    help = "Genera y envía el reporte de la semana recién cerrada (los lunes)."

    def handle(self, *args, **opciones):
        r = services.correr()
        self.stdout.write(
            f"{r['comercios']} comercios, {r['generados']} reportes, {r['fallidos']} fallidos"
        )
