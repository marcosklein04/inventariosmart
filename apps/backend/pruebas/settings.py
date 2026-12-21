"""Sólo para las pruebas: tokens simulados y rutas de prueba. Nunca se usa en el servidor."""

from config.settings import *  # noqa: F403

VERIFICADOR_TOKEN = "pruebas.dobles.verificar"
ROOT_URLCONF = "pruebas.urls"
DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405
