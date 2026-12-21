"""El modelo de lenguaje del asistente (HU-08): el pedido a Anthropic y sus fallas."""

import sys
from types import ModuleType, SimpleNamespace
from unittest import mock

from django.test import override_settings

from inventario.asistente import modelo, services
from inventario.asistente.herramientas import DEFINICIONES

from .base import Prueba

CONTEXTO = "Hoy es 2026-10-02."
MENSAJES = [
    {"role": "user", "content": "¿Qué tengo que reponer?"},
    {
        "role": "assistant",
        "content": [
            {"type": "text", "text": "Consulto las alertas."},
            {"type": "tool_use", "id": "h1", "name": "alertas_de_reposicion", "input": {}},
        ],
    },
    {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "h1", "content": "{}", "is_error": False}
        ],
    },
]


def anthropic_falso(respuesta=None):
    """El módulo `anthropic` con un cliente que responde `respuesta` (o lanza `side_effect`)."""
    sdk = ModuleType("anthropic")
    sdk.APIError = type("APIError", (Exception,), {})
    sdk.APIConnectionError = type("APIConnectionError", (sdk.APIError,), {})
    sdk.APITimeoutError = type("APITimeoutError", (sdk.APIConnectionError,), {})
    sdk.APIStatusError = type(
        "APIStatusError",
        (sdk.APIError,),
        {"__init__": lambda self, codigo: setattr(self, "status_code", codigo)},
    )
    crear = mock.Mock(return_value=SimpleNamespace(to_dict=lambda: respuesta))
    sdk.Anthropic = mock.Mock(return_value=SimpleNamespace(messages=SimpleNamespace(create=crear)))
    return sdk, crear


@override_settings(ANTHROPIC_API_KEY="clave-de-prueba", ANTHROPIC_MODEL="claude-sonnet-5")
class ModeloAnthropic(Prueba):
    def responder(self, sdk, permitir=True):
        with mock.patch.dict(sys.modules, {"anthropic": sdk}):
            return modelo.responder(CONTEXTO, MENSAJES, permitir)

    def test_01_arma_el_pedido_con_instrucciones_cacheables_herramientas_y_mensajes(self):
        respuesta = {"content": [{"type": "text", "text": "Tenés 2 alertas."}]}
        sdk, crear = anthropic_falso(respuesta)
        self.assertTrue(modelo.disponible())
        self.assertEqual(self.responder(sdk), respuesta)
        sdk.Anthropic.assert_called_once_with(api_key="clave-de-prueba", timeout=30, max_retries=1)
        crear.assert_called_once_with(
            model="claude-sonnet-5",
            max_tokens=4096,
            system=[
                {
                    "type": "text",
                    "text": modelo.INSTRUCCIONES,
                    "cache_control": {"type": "ephemeral"},
                },
                {"type": "text", "text": CONTEXTO},
            ],
            tools=DEFINICIONES,
            tool_choice={"type": "auto"},
            messages=MENSAJES,
        )

    def test_02_sin_herramientas_permitidas_le_pide_al_modelo_que_responda_con_lo_que_tiene(self):
        sdk, crear = anthropic_falso({"content": []})
        self.responder(sdk, permitir=False)
        self.assertEqual(crear.call_args.kwargs["tool_choice"], {"type": "none"})

    @override_settings(ANTHROPIC_API_KEY="")
    def test_03_sin_clave_no_esta_disponible(self):
        self.assertFalse(modelo.disponible())

    def test_04_convierte_el_tiempo_limite_y_los_errores_del_proveedor_en_error_modelo(self):
        sdk, crear = anthropic_falso()
        fallas = [
            (sdk.APITimeoutError(), "tardó demasiado"),
            (sdk.APIStatusError(529), "respondió 529"),
            (sdk.APIConnectionError("ECONNRESET"), "no respondió"),
        ]
        for falla, mensaje in fallas:
            with self.subTest(mensaje):
                crear.side_effect = falla
                with self.assertRaisesRegex(modelo.ErrorModelo, mensaje):
                    self.responder(sdk)


class Conversar(Prueba):
    """Lo que el servicio saca de la respuesta cruda del modelo."""

    def conversar(self, respuesta):
        with mock.patch.object(modelo, "responder", return_value=respuesta):
            return services._conversar([{"role": "user", "content": "hola"}], CONTEXTO, None)

    def test_01_suma_los_tokens_de_entrada_incluido_el_cache_y_registra_el_modelo(self):
        usuario = {
            "input_tokens": 40,
            "output_tokens": 12,
            "cache_creation_input_tokens": 300,
            "cache_read_input_tokens": None,
        }
        r = self.conversar(
            {
                "model": "claude-sonnet-5",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "Tenés 2 alertas."}],
                "usage": usuario,
            }
        )
        self.assertIncluye(
            r,
            {
                "contenido": "Tenés 2 alertas.",
                "modelo": "claude-sonnet-5",
                "tokens_entrada": 340,
                "tokens_salida": 12,
            },
        )

    def test_02_descarta_el_texto_vacio(self):
        r = self.conversar(
            {
                "model": "m",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "  "}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        )
        self.assertEqual(r["contenido"], services.SIN_RESPUESTA)
