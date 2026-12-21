from django.core.management.base import BaseCommand

from inventario.alertas import services
from inventario.tareas import por_comercio


class Command(BaseCommand):
    help = "Recalcula las alertas de reposición de los comercios PRO y PREMIUM (todos los días)."

    def handle(self, *args, **opciones):
        hechos, fallidos = por_comercio(
            lambda comercio: services.recalcular(), plan__in=["PRO", "PREMIUM"]
        )
        creadas = sum(h["creadas"] for h in hechos)
        self.stdout.write(f"{len(hechos)} comercios, {creadas} alertas nuevas, {fallidos} fallidos")
