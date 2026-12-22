import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from inventario.tiendas import services


class Command(BaseCommand):
    """El stock se manda cada 15 segundos en lugar de con cada movimiento: así alcanza a todo lo que
    lo cambia sin que ninguno dependa de la tienda. Los pedidos de Tienda Nube entran por sus
    avisos; los de Mercado Libre y WooCommerce se leen cada minuto."""

    help = "Mantiene al día las tiendas online. Queda corriendo."

    def handle(self, *args, **opciones):
        pausadas, vuelta = {}, 0
        while True:
            close_old_connections()
            services.en_cada_tienda(lambda p: services.una_vuelta(p, vuelta), pausadas)
            vuelta += 1
            time.sleep(15)
