"""Recorrido de los comercios para las tareas programadas (management/commands)."""

import logging

from . import tenant
from .models import Comercio

log = logging.getLogger(__name__)


def por_comercio(tarea, **filtros):
    """Corre `tarea(comercio)` en cada comercio, cada uno en su transacción: si uno falla, los demás
    siguen. Devuelve ([resultados], cantidad de fallidos)."""
    with tenant.como_sistema():
        comercios = list(Comercio.objects.filter(**filtros).order_by("creado_en"))
    resultados, fallidos = [], 0
    for c in comercios:
        try:
            with tenant.como_comercio(tenant.Tenant(c.id, None, "DUENIO", c.plan)):
                resultados.append(tarea(c))
        except Exception:
            fallidos += 1
            log.warning("Falló la tarea en el comercio %s", c.id, exc_info=True)
    return resultados, fallidos
