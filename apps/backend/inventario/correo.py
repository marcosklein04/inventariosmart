"""Correo transaccional con el envío de Django: el proveedor se elige con EMAIL_URL."""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

log = logging.getLogger(__name__)


def configurado():
    return settings.CORREO_CONFIGURADO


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
