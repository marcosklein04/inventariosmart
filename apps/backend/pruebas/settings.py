"""Sólo para las pruebas: tokens, correo y hora simulados. Nunca se usa en el servidor."""

import os
from pathlib import Path

from config.settings import *  # noqa: F403

VERIFICADOR_TOKEN = "pruebas.dobles.verificar"
ROOT_URLCONF = "pruebas.urls"
MIDDLEWARE.append("pruebas.dobles.configurar")  # noqa: F405
DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405
EMAIL_BACKEND = "pruebas.dobles.Correo"
CORREO_CONFIGURADO = True
# Por esta carpeta la prueba fija la hora o rechaza correos, y lee los que salieron.
CARPETA_PRUEBAS = Path(os.environ["CARPETA_PRUEBAS"])
LOGGING["loggers"] = {"django.request": {"level": "CRITICAL"}}  # noqa: F405
