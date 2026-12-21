"""Paginación por cursor: { items, siguienteCursor }. El cursor es la fecha y el id del último."""

import base64
import json
import uuid
from datetime import datetime

from django.db.models import Q

from . import errores
from .api import iso


def codificar(*partes):
    texto = json.dumps(partes, separators=(",", ":"), ensure_ascii=False)
    return base64.urlsafe_b64encode(texto.encode()).decode().rstrip("=")


def invalido():
    return errores.validacion(
        "El cursor de paginación no es válido.", {"cursor": "Cursor inválido."}
    )


def decodificar(cursor, cantidad):
    try:
        partes = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except ValueError as exc:
        raise invalido() from exc
    if (
        not isinstance(partes, list)
        or len(partes) != cantidad
        or not all(isinstance(p, str) for p in partes)
    ):
        raise invalido()
    return partes


def por_fecha(consulta, campo, cursor, limite):
    """Una página del más nuevo al más viejo. Devuelve (filas, siguiente_cursor)."""
    if cursor:
        iso_fecha, id_ = decodificar(cursor, 2)
        try:
            fecha, id_ = datetime.fromisoformat(iso_fecha), uuid.UUID(id_)
        except ValueError as exc:
            raise invalido() from exc
        if fecha.tzinfo is None:
            raise invalido()
        consulta = consulta.filter(Q(**{f"{campo}__lt": fecha}) | Q(**{campo: fecha, "id__lt": id_}))
    filas = list(consulta.order_by(f"-{campo}", "-id")[: limite + 1])
    pagina = filas[:limite]
    if len(filas) <= limite:
        return pagina, None
    return pagina, codificar(iso(getattr(pagina[-1], campo)), str(pagina[-1].id))
