import json
from datetime import date, datetime
from decimal import Decimal

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from rest_framework.response import Response

from inventario import correo, tenant, tiempo
from inventario.api import Vista, VistaPublica
from inventario.asistente import modelo
from inventario.firebase import Identidad
from inventario.indicadores import fuentes
from inventario.reportes import services as reportes
from inventario.tiendanube import services as tiendanube
from inventario.tiendanube.views import PorPasos


def control():
    archivo = settings.CARPETA_PRUEBAS / "control.json"
    return json.loads(archivo.read_text("utf-8")) if archivo.exists() else {}


def reloj():
    fijo = control().get("reloj")
    return datetime.fromisoformat(fijo) if fijo else tiempo.ahora()


tiempo.reloj = reloj
correo.configurado = lambda: control().get("configurado", True)


def fuente(desde):
    """Los indicadores que indique la prueba. Anota cada llamada."""
    with open(settings.CARPETA_PRUEBAS / "fuente.txt", "a") as f:
        f.write(".")
    if control().get("fallar"):
        raise fuentes.ErrorFuente("respondió 500")
    return [
        (x["serie"], date.fromisoformat(x["fecha"]), Decimal(str(x["valor"])))
        for x in control().get("lecturas", [])
        if x["fecha"] >= f"{desde:%Y-%m}"
    ]


fuentes.FUENTES = {"PRUEBA": fuente}


def responder(contexto, mensajes, permitir_herramientas):
    """El modelo de IA lo simula la prueba, en su proceso: acá sólo se traducen los formatos."""

    def bloque(b):
        if b["type"] == "text":
            return {"tipo": "texto", "texto": b["text"]}
        return {"tipo": "herramienta", "id": b["id"], "nombre": b["name"], "entrada": b["input"]}

    def mensaje(m):
        contenido = m["content"]
        if m["role"] == "assistant":
            if isinstance(contenido, str):
                contenido = [{"type": "text", "text": contenido}]
            return {"rol": "asistente", "bloques": [bloque(b) for b in contenido]}
        if isinstance(contenido, str):
            return {"rol": "usuario", "contenido": contenido}
        resultados = [
            {"id": r["tool_use_id"], "contenido": r["content"], "error": r["is_error"]}
            for r in contenido
        ]
        return {"rol": "resultados", "resultados": resultados}

    r = requests.post(
        control()["modelo"],
        json={
            "sistema": modelo.INSTRUCCIONES,
            "contexto": contexto,
            "mensajes": [mensaje(m) for m in mensajes],
            "herramientas": [
                {"nombre": h["name"], "descripcion": h["description"], "esquema": h["input_schema"]}
                for h in modelo.DEFINICIONES
            ],
            "permitirHerramientas": permitir_herramientas,
        },
    )
    if not r.ok:
        raise modelo.ErrorModelo("respondió 500")
    r = r.json()
    contenido = [
        {"type": "text", "text": b["texto"]}
        if b["tipo"] == "texto"
        else {"type": "tool_use", "id": b["id"], "name": b["nombre"], "input": b["entrada"]}
        for b in r["bloques"]
    ]
    pide = any(b["type"] == "tool_use" for b in contenido)
    return {
        "content": contenido,
        "stop_reason": "tool_use" if pide else "end_turn",
        "model": r["modelo"],
        "usage": {"input_tokens": r["tokensEntrada"], "output_tokens": r["tokensSalida"]},
    }


modelo.responder = responder
modelo.disponible = lambda: requests.get(control()["modelo"]).json()


class Correo(BaseEmailBackend):
    """Anota los correos en vez de enviarlos; rechaza los que la prueba le indique."""

    def send_messages(self, correos):
        for c in correos:
            datos = {
                "para": c.to,
                "asunto": c.subject,
                "texto": c.body,
                "html": c.alternatives[0][0],
                "responderA": c.reply_to[0] if c.reply_to else None,
            }
            with open(settings.CARPETA_PRUEBAS / "correos.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(datos) + "\n")
            if set(c.to) & set(control().get("rechazarA", [])):
                raise OSError("rechazado por la prueba")
        return len(correos)


def verificar(token):
    """`sim:<uid>:<email>[:<nombre>]`; con `simnv:` el email no está verificado."""
    prefijo, uid, email, nombre = (token.split(":") + ["", "", ""])[:4]
    if prefijo not in ("sim", "simnv") or not uid:
        raise ValueError("token inválido")
    return Identidad(uid, email or None, prefijo == "sim", nombre or None)


class Sensible(Vista):
    """Recurso con campos que un EMPLEADO no ve (CP-11.4b)."""

    def get(self, request):
        return Response(
            {
                "nombre": "Filtro Aire FA-220",
                "precioVenta": "3900.00",
                "costo": "2340.00",
                "margenBruto": "38.4",
                "margenNeto": "28.9",
                "proveedor": {"nombre": "AutoParts", "costoUltimaLista": "2340.00"},
                "historial": [{"fecha": "2026-09-01", "costo": "2200.00"}],
            }
        )


def enviar_stock(quien):
    with tenant.en_nombre_de(
        tenant.Tenant(quien["comercioId"], quien["usuarioId"], quien["rol"], quien["plan"])
    ):
        tiendanube.enviar_stock()


def configurar(seguir):
    """Middleware: aplica la configuración que indique la prueba."""

    def atender(request):
        for nombre, valor in control().get("config", {}).items():
            setattr(settings, nombre, valor)
        return seguir(request)

    return atender


TAREAS = {
    "tiendanube-stock": enviar_stock,
    "reportes": lambda semana, comercios: reportes.correr(semana, id__in=comercios),
}


class Tarea(PorPasos, VistaPublica):
    """Corre una tarea programada desde la prueba: { nombre, argumentos }."""

    def post(self, request):
        return Response(TAREAS[request.data["nombre"]](*request.data["argumentos"]))
