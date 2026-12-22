from django.db import models

from . import tenant


class DelComercioManager(models.Manager):
    """Sólo las filas del comercio del pedido. `todos` no filtra: es para tareas de sistema."""

    def get_queryset(self):
        if tenant.en_admin():
            return super().get_queryset()
        return super().get_queryset().filter(comercio_id=tenant.requerido().comercio_id)
