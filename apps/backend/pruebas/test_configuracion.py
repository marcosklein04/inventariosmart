"""Lectura de la configuración desde variables de entorno."""

import importlib.util
import os
from pathlib import Path
from unittest import mock

import environ
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

import config

BASE = {"SECRET_KEY": "x", "DATABASE_URL": "postgresql://u:p@localhost:5432/db"}


def cargar(**entorno):
    """Los ajustes que resultan de ese entorno (sin leer el .env), no los de la prueba en curso."""
    entorno = {k: v for k, v in {**BASE, **entorno}.items() if v is not None}
    ruta = Path(config.__file__).with_name("settings.py")
    with (
        mock.patch.dict(os.environ, entorno, clear=True),
        mock.patch.object(environ.Env, "read_env"),
    ):
        especificacion = importlib.util.spec_from_file_location("ajustes_de_prueba", ruta)
        ajustes = importlib.util.module_from_spec(especificacion)
        especificacion.loader.exec_module(ajustes)
    return ajustes


class Configuracion(SimpleTestCase):
    def test_1_aplica_valores_por_defecto(self):
        a = cargar()
        self.assertEqual(a.CORS_ORIGINS, ["http://localhost:5173"])
        self.assertEqual(a.LOGGING["root"]["level"], "INFO")

    def test_2_separa_cors_origins_por_coma_y_recorta_espacios(self):
        a = cargar(CORS_ORIGINS="https://a.example, http://localhost:5173 ,")
        self.assertEqual(a.CORS_ORIGINS, ["https://a.example", "http://localhost:5173"])

    def test_3_falla_con_un_mensaje_claro_si_falta_database_url(self):
        with self.assertRaisesRegex(ImproperlyConfigured, "DATABASE_URL"):
            cargar(DATABASE_URL=None)

    def test_4_el_asistente_es_opcional_con_modelo_y_limite_por_defecto(self):
        a = cargar()
        self.assertEqual(a.ANTHROPIC_API_KEY, "")
        self.assertEqual(a.ANTHROPIC_MODEL, "claude-sonnet-5")
        self.assertEqual(a.ASISTENTE_LIMITE_DIARIO, 20)
        self.assertEqual(a.ASISTENTE_LIMITE_MENSUAL, 300)
        self.assertEqual(a.ASISTENTE_LIMITE_GLOBAL, 2000)
        self.assertEqual(cargar(ANTHROPIC_API_KEY="").ANTHROPIC_API_KEY, "")

    def test_5_toma_la_clave_el_modelo_y_el_limite_del_asistente(self):
        a = cargar(
            ANTHROPIC_API_KEY=" clave-de-prueba ",
            ANTHROPIC_MODEL="claude-opus-5-5",
            ASISTENTE_LIMITE_DIARIO="30",
        )
        self.assertEqual(a.ANTHROPIC_API_KEY, "clave-de-prueba")
        self.assertEqual(a.ANTHROPIC_MODEL, "claude-opus-5-5")
        self.assertEqual(a.ASISTENTE_LIMITE_DIARIO, 30)

    def test_6_rechaza_un_limite_diario_del_asistente_menor_a_uno(self):
        with self.assertRaisesRegex(ImproperlyConfigured, "ASISTENTE_LIMITE_DIARIO"):
            cargar(ASISTENTE_LIMITE_DIARIO="0")
        with self.assertRaisesRegex(ImproperlyConfigured, "ASISTENTE_LIMITE_GLOBAL"):
            cargar(ASISTENTE_LIMITE_GLOBAL="0")
        with self.assertRaisesRegex(ImproperlyConfigured, "ASISTENTE_LIMITE_MENSUAL"):
            cargar(ASISTENTE_LIMITE_MENSUAL="0")

    def test_7_muchos_clientes_no_borran_la_cuenta_de_pedidos_de_otro(self):
        self.addCleanup(cache.clear)
        cache.set("limite:propio", 120)
        for i in range(5000):
            cache.set(f"limite:{i}", 1)
        self.assertEqual(cache.get("limite:propio"), 120)
