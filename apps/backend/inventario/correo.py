"""Correo transaccional con el envío de Django: el proveedor se elige con EMAIL_URL."""

import logging

from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from . import errores, tiempo
from .campos import ahora

log = logging.getLogger(__name__)
# Destinatarios por día y por comercio: el dueño elige a quién le escribe.
LIMITE_DIARIO = 100


def configurado():
    return settings.CORREO_CONFIGURADO


def usar_cupo(comercio_id, destinatarios):
    """Descuenta del cupo diario, o corta el pedido si no alcanza.

    ponytail: la cuenta vive en la memoria del proceso y se pierde al reiniciar; si hace falta
    exacta, CACHES con Redis."""
    clave = f"correos:{comercio_id}:{ahora().astimezone(tiempo.BUENOS_AIRES).date()}"
    cache.add(clave, 0, 2 * 24 * 3600)
    if cache.incr(clave, destinatarios) > LIMITE_DIARIO:
        raise errores.limite_alcanzado(
            f"Llegaste al límite de {LIMITE_DIARIO} correos por día. Se renueva mañana."
        )


def enviar(para, asunto, texto, html, responder_a=None):
    """True si el proveedor aceptó el envío. Nunca lanza: un correo caído no corta la operación."""
    correo = EmailMultiAlternatives(
        # Un salto de línea en un nombre no puede agregar cabeceras.
        " ".join(asunto.split()),
        texto,
        settings.DEFAULT_FROM_EMAIL,
        para,
        reply_to=[responder_a] if responder_a else None,
    )
    correo.attach_alternative(html, "text/html")
    try:
        return correo.send() == 1
    except Exception:
        log.warning("No se pudo enviar el correo a %d destinatarios", len(para), exc_info=True)
        return False


def armar(plantilla, asunto, **datos):
    """Asunto, texto y HTML a partir de templates/correos/<plantilla>.{txt,html}."""
    datos["web"] = settings.WEB_URL.rstrip("/")
    return {
        "asunto": asunto,
        "texto": render_to_string(f"correos/{plantilla}.txt", datos).strip(),
        "html": render_to_string(f"correos/{plantilla}.html", datos),
    }
