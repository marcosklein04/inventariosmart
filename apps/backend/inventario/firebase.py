"""Verificación del ID token de Firebase. Las pruebas la reemplazan (`VERIFICADOR_TOKEN`)."""

from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class Identidad:
    uid: str
    email: str | None
    # Firebase deja crear una cuenta con cualquier email: sólo esto prueba que es de esa persona.
    email_verificado: bool
    nombre: str | None


def verificar(token: str) -> Identidad:
    """Lanza una excepción si el token no es válido, venció o es de otro proyecto."""
    from google.auth.transport import requests
    from google.oauth2 import id_token

    proyecto = settings.FIREBASE_PROJECT_ID
    if not proyecto:
        raise RuntimeError("Falta FIREBASE_PROJECT_ID.")
    datos = id_token.verify_firebase_token(token, requests.Request(), audience=proyecto)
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
