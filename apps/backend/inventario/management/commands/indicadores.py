from django.core.management.base import BaseCommand

from inventario.indicadores import services


class Command(BaseCommand):
    help = "Actualiza la inflación y el dólar desde INDEC y BCRA (una vez por día)."

    def handle(self, *args, **opciones):
        services.actualizar(forzar=True)
