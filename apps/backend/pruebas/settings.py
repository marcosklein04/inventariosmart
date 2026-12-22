"""Sólo para las pruebas: tokens y servicios externos simulados. Nunca se usa en el servidor."""

import os

os.environ.setdefault("SECRET_KEY", "solo-para-pruebas")

from config.settings import *  # noqa: E402, F403

TEST_RUNNER = "pruebas.base.Corredor"
VERIFICADOR_TOKEN = "pruebas.base.verificar"
ROOT_URLCONF = "pruebas.urls"
CORREO_CONFIGURADO = True
ASISTENTE_LIMITE_DIARIO = 50
ASISTENTE_LIMITE_GLOBAL = 500
LOGGING["root"]["level"] = "ERROR"  # noqa: F405
LOGGING["loggers"] = {"django.request": {"level": "CRITICAL"}}  # noqa: F405
