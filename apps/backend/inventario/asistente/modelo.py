"""El modelo de lenguaje detrás del asistente (HU-08): la API de Anthropic."""

from pathlib import Path

from django.conf import settings

from .herramientas import DEFINICIONES

# Fijas, sin datos del comercio: son iguales para todos y el proveedor las cachea.
INSTRUCCIONES = Path(__file__).with_name("instrucciones.txt").read_text("utf-8").strip()


class ErrorModelo(Exception):
    """No respondió, tardó demasiado o rechazó el pedido."""


def disponible():
    return bool(settings.ANTHROPIC_API_KEY)


def responder(contexto, mensajes, permitir_herramientas):
    """La respuesta de la Messages API como dict. Sin `permitir_herramientas`, el modelo tiene que
    responder con lo que ya obtuvo."""
    # Se importa acá porque tarda en cargar y sólo lo usa el asistente.
    import anthropic

    cliente = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=30, max_retries=1)
    try:
        return cliente.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=4096,
            system=[
                {"type": "text", "text": INSTRUCCIONES, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": contexto},
            ],
            tools=DEFINICIONES,
            tool_choice={"type": "auto" if permitir_herramientas else "none"},
            messages=mensajes,
        ).to_dict()
    except anthropic.APITimeoutError as exc:
        raise ErrorModelo("tardó demasiado en responder") from exc
    except anthropic.APIStatusError as exc:
        raise ErrorModelo(f"respondió {exc.status_code}") from exc
    except anthropic.APIError as exc:
        raise ErrorModelo("no respondió") from exc
