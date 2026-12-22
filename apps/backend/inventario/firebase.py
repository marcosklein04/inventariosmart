"""Verificación del ID token de Firebase. Las pruebas la reemplazan (`VERIFICADOR_TOKEN`)."""

import time
from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class Identidad:
    uid: str
    email: str | None
    # Firebase deja crear una cuenta con cualquier email: sólo esto prueba que es de esa persona.
    email_verificado: bool
    nombre: str | None


_certificados = {"vence": 0.0, "respuesta": None}


def _pedir_certificados(url, method="GET", **_):
    """Los de Google, guardados una hora. google-auth los pide antes de mirar el token: sin esto, cada
    token inventado cuesta una llamada. Google publica los nuevos antes de empezar a usarlos."""
    from google.auth.transport import requests

    if _certificados["vence"] < time.monotonic():
        respuesta = requests.Request()(url, method=method, timeout=5)
        if respuesta.status != 200:
            return respuesta
        _certificados.update(vence=time.monotonic() + 3600, respuesta=respuesta)
    return _certificados["respuesta"]


def verificar(token: str) -> Identidad:
    """Lanza una excepción si el token no es válido, venció o es de otro proyecto."""
    from google.oauth2 import id_token

    proyecto = settings.FIREBASE_PROJECT_ID
    if not proyecto:
        raise RuntimeError("Falta FIREBASE_PROJECT_ID.")
    datos = id_token.verify_firebase_token(token, _pedir_certificados, audience=proyecto)
    if not datos or datos.get("iss") != f"https://securetoken.google.com/{proyecto}":
        raise ValueError("El token no es de este proyecto.")
    if not datos.get("sub"):
        raise ValueError("El token no identifica a nadie.")
    return Identidad(
        uid=datos["sub"],
        email=datos.get("email"),
        email_verificado=datos.get("email_verified") is True,
        nombre=datos.get("name"),
    )
