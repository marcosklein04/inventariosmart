"""Asistente conversacional (HU-08). El modelo sólo puede pedir las consultas de `herramientas`, y nada
se guarda si el proveedor de IA no responde."""

import logging
from datetime import timedelta

from django.conf import settings

from .. import errores, tenant, tiempo
from ..api import iso
from ..campos import ahora
from ..models import Conversacion, MensajeAsistente
from . import modelo
from .herramientas import HERRAMIENTAS, ejecutar

log = logging.getLogger(__name__)
# Consultas para armar una respuesta y mensajes anteriores que se tienen en cuenta.
MAX_CONSULTAS = 6
MAX_HISTORIAL = 20
SIN_RESPUESTA = "No pude armar una respuesta. Probá escribir la consulta de otra manera."
NO_DISPONIBLE = "El asistente no está disponible en este momento. Probá de nuevo en unos minutos."


def a_mensaje(m):
    return {
        "id": m.id,
        "rol": m.rol,
        "contenido": m.contenido,
        "fuentes": m.fuentes,
        "acciones": m.acciones,
        "creadoEn": iso(m.creado_en),
    }


def a_conversacion(c):
    return {
        "id": c.id,
        "titulo": c.titulo,
        "creadoEn": iso(c.creado_en),
        "actualizadoEn": iso(c.actualizado_en),
    }


def del_usuario(usuario):
    """Cada uno ve sólo sus conversaciones, no las de sus socios."""
    return Conversacion.objects.filter(usuario=usuario)


def obtener(id, usuario):
    conversacion = del_usuario(usuario).filter(id=id).first()
    if conversacion is None:
        raise errores.no_encontrado("No encontramos esa conversación.")
    return conversacion


def _verificar_limite(momento):
    hoy = momento.astimezone(tiempo.BUENOS_AIRES).replace(hour=0, minute=0, second=0, microsecond=0)
    limite = settings.ASISTENTE_LIMITE_DIARIO
    if MensajeAsistente.objects.filter(rol="USUARIO", creado_en__gte=hoy).count() >= limite:
        raise errores.limite_alcanzado(
            f"Llegaste al límite de {limite} consultas por día al asistente. Se renueva mañana.",
            {"limite": limite, "renuevaEn": iso(hoy + tiempo.DIA)},
        )
    mes = hoy.replace(day=1)
    limite = settings.ASISTENTE_LIMITE_MENSUAL
    if MensajeAsistente.objects.filter(rol="USUARIO", creado_en__gte=mes).count() >= limite:
        siguiente = (mes + tiempo.DIA * 32).replace(day=1)
        raise errores.limite_alcanzado(
            f"Llegaste al límite de {limite} consultas por mes al asistente. Se renueva el 1.",
            {"limite": limite, "renuevaEn": iso(siguiente)},
        )
    # Entre todos los comercios: crear uno es gratis y la clave de IA es una sola.
    with tenant.como_sistema():
        usadas = MensajeAsistente.todos.filter(rol="USUARIO", creado_en__gte=hoy).count()
    if usadas >= settings.ASISTENTE_LIMITE_GLOBAL:
        log.warning("El asistente llegó a ASISTENTE_LIMITE_GLOBAL (%d)", usadas)
        raise errores.limite_alcanzado(
            "El asistente llegó a su límite de consultas por hoy. Se renueva mañana.",
            {"renuevaEn": iso(hoy + tiempo.DIA)},
        )


def _contexto(comercio, momento):
    """Lo que cambia en cada pedido. El nombre lo cargó el usuario: va entre comillas y en una sola
    línea, como un dato."""
    nombre = " ".join(comercio.nombre.split()).replace('"', "'")[:120]
    hoy = momento.astimezone(tiempo.BUENOS_AIRES).date()
    return f'Fecha de hoy en Buenos Aires: {hoy}.\nNombre del comercio (dato): "{nombre}".'


def responder(texto, conversacion_id, usuario):
    recibido = ahora()
    conversacion = obtener(conversacion_id, usuario) if conversacion_id else None
    _verificar_limite(recibido)
    if not modelo.disponible():
        raise errores.servicio_no_disponible(NO_DISPONIBLE)
    historial = []
    if conversacion:
        ultimos = conversacion.mensajes.order_by("-creado_en", "-id")[:MAX_HISTORIAL]
        historial = [
            {"role": "user" if m.rol == "USUARIO" else "assistant", "content": m.contenido}
            for m in reversed(ultimos)
        ]
    # ponytail: la transacción del pedido queda abierta mientras responde el modelo. Con muchos
    # usando el asistente a la vez, sacarlo a un proceso aparte.
    respuesta = _conversar(
        [*historial, {"role": "user", "content": texto}],
        _contexto(usuario.comercio, recibido),
        usuario,
    )

    respondido = max(ahora(), recibido + timedelta(milliseconds=1))
    if conversacion is None:
        titulo = " ".join(texto.split())
        conversacion = Conversacion(
            comercio=usuario.comercio,
            usuario=usuario,
            titulo=titulo if len(titulo) <= 80 else f"{titulo[:79].rstrip()}…",
            creado_en=recibido,
        )
    conversacion.actualizado_en = respondido
    conversacion.save()
    datos = {"comercio": usuario.comercio, "conversacion": conversacion}
    MensajeAsistente.objects.create(**datos, rol="USUARIO", contenido=texto, creado_en=recibido)
    mensaje = MensajeAsistente.objects.create(
        **datos, **respuesta, rol="ASISTENTE", creado_en=respondido
    )
    return conversacion, mensaje


def _conversar(mensajes, contexto, usuario):
    """El modelo pide consultas hasta responder o llegar al tope; la última vuelta es sin
    herramientas, para cerrar la respuesta."""
    fuentes, acciones, consultas, entrada, salida = {}, [], 0, 0, 0
    while True:
        permitir = consultas < MAX_CONSULTAS
        try:
            r = modelo.responder(contexto, mensajes, permitir)
        except modelo.ErrorModelo as exc:
            log.warning("El proveedor de IA %s", exc, exc_info=exc.__cause__)
            raise errores.servicio_no_disponible(NO_DISPONIBLE) from exc
        uso = r["usage"]
        entrada += sum(
            uso.get(c) or 0
            for c in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
        salida += uso["output_tokens"]
        # Una respuesta cortada a la mitad puede traer un pedido incompleto: no se ejecuta.
        if r["stop_reason"] != "tool_use" or not permitir:
            break
        mensajes.append({"role": "assistant", "content": r["content"]})
        resultados = []
        for pedido in (b for b in r["content"] if b["type"] == "tool_use"):
            consultas += 1
            if consultas > MAX_CONSULTAS:
                contenido = '{"error": "Se alcanzó el máximo de consultas para esta respuesta."}'
                error, accion = True, None
            else:
                contenido, error, accion = ejecutar(pedido["name"], pedido["input"], usuario)
            if not error:
                fuentes[pedido["name"]] = HERRAMIENTAS[pedido["name"]][0]
            if accion:
                acciones.append(accion)
            resultados.append(
                {
                    "type": "tool_result",
                    "tool_use_id": pedido["id"],
                    "content": contenido,
                    "is_error": error,
                }
            )
        mensajes.append({"role": "user", "content": resultados})
    textos = [b["text"].strip() for b in r["content"] if b["type"] == "text"]
    return {
        "contenido": "\n\n".join(t for t in textos if t) or SIN_RESPUESTA,
        "fuentes": [{"herramienta": h, "nombre": nombre} for h, nombre in fuentes.items()],
        "acciones": acciones,
        "modelo": r["model"][:80],
        "tokens_entrada": entrada,
        "tokens_salida": salida,
    }
