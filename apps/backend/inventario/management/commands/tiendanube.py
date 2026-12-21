import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from inventario.tiendanube import services


class Command(BaseCommand):
    """El stock se manda cada 15 segundos en lugar de con cada movimiento: así alcanza a todo lo que
    lo cambia sin que ninguno dependa de la tienda. Los pedidos entran por los avisos; la vuelta de
    cada 10 minutos trae los que se perdieron."""

    help = "Mantiene al día las tiendas de Tienda Nube. Queda corriendo."

    def handle(self, *args, **opciones):
        pausadas, vuelta = {}, 0
        while True:
            close_old_connections()
            tarea = services.sincronizar if vuelta % 40 == 0 else services.enviar_stock
            services.en_cada_tienda(tarea, pausadas)
            vuelta += 1
            time.sleep(15)
