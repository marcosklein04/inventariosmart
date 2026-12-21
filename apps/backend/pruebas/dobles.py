import json
from datetime import datetime

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from rest_framework.response import Response

from inventario import correo, tiempo
from inventario.api import Vista, VistaPublica
from inventario.firebase import Identidad
from inventario.reportes import services as reportes


def control():
    archivo = settings.CARPETA_PRUEBAS / "control.json"
    return json.loads(archivo.read_text("utf-8")) if archivo.exists() else {}


def reloj():
    fijo = control().get("reloj")
    return datetime.fromisoformat(fijo) if fijo else tiempo.ahora()


tiempo.reloj = reloj
correo.configurado = lambda: control().get("configurado", True)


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


TAREAS = {
    "reportes": lambda semana, comercios: reportes.correr(semana, id__in=comercios),
}


class Tarea(VistaPublica):
    """Corre una tarea programada desde la prueba: { nombre, argumentos }."""

    def post(self, request):
        return Response(TAREAS[request.data["nombre"]](*request.data["argumentos"]))
