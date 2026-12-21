"""Fuentes de indicadores (INDEC y BCRA) y la tarea diaria que las consulta (HU-15)."""

import json
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.core.management import call_command
from django.test import SimpleTestCase

from inventario.campos import ahora
from inventario.indicadores import fuentes
from inventario.models import IndicadorActualizacion, IndicadorEconomico

from .base import Prueba
from .test_inflacion import FuenteFalsa

DESDE = date(2026, 5, 15)


def respuesta(cuerpo, estado=200):
    r = requests.Response()
    r.status_code, r.encoding = estado, "utf-8"
    r._content = json.dumps(cuerpo).encode()
    return r


def pedir(funcion, **ajustes):
    """Corre la fuente con `requests.get` simulado; devuelve (lecturas, simulacro)."""
    with mock.patch.object(fuentes.requests, "get", **ajustes) as simulacro:
        return funcion(DESDE), simulacro


class Fuentes(SimpleTestCase):
    def assertFalla(self, funcion, mensaje, **ajustes):
        with self.assertRaisesMessage(fuentes.ErrorFuente, mensaje):
            pedir(funcion, **ajustes)

    def test_01_indec_lee_el_ipc_general_y_el_de_bienes_en_una_sola_llamada(self):
        datos = {
            "data": [
                ["2026-07-01", 12076.3937, 11856.4137],
                ["2026-08-01", 12276.766, None],
            ],
            "count": 2,
        }
        with self.settings(INDEC_API_URL="https://indec.test/api"):
            lecturas, get = pedir(fuentes.indec, return_value=respuesta(datos))
        self.assertEqual(
            lecturas,
            [
                ("IPC_GENERAL", date(2026, 7, 1), Decimal("12076.3937")),
                ("IPC_BIENES", date(2026, 7, 1), Decimal("11856.4137")),
                ("IPC_GENERAL", date(2026, 8, 1), Decimal("12276.766")),
            ],
        )
        get.assert_called_once()
        url = get.call_args.args[0]
        self.assertIn("https://indec.test/api/series/?ids=148.3_INIVELNAL_DICI_M_26,", url)
        self.assertIn("start_date=2026-05-01", url)

    def test_02_indec_una_respuesta_con_otra_forma_es_error_de_la_fuente(self):
        self.assertFalla(
            fuentes.indec,
            "la respuesta no tiene la forma esperada",
            return_value=respuesta({"series": []}),
        )

    def test_03_indec_si_no_responde_a_tiempo_falla_sin_colgarse(self):
        self.assertFalla(fuentes.indec, "no respondió a tiempo", side_effect=requests.Timeout)

    def test_04_indec_pasa_un_tiempo_limite_a_la_consulta(self):
        _, get = pedir(fuentes.indec, return_value=respuesta({"data": []}))
        self.assertGreater(get.call_args.kwargs["timeout"], 0)

    def test_05_bcra_lee_inflacion_mensual_interanual_y_dolar_minorista(self):
        def detalle(variable, filas):
            filas = [{"fecha": f, "valor": v} for f, v in filas]
            return respuesta(
                {"status": 200, "results": [{"idVariable": variable, "detalle": filas}]}
            )

        def get(url, **_):
            if "/monetarias/27?" in url:
                return detalle(27, [("2026-08-31", 1.7)])
            if "/monetarias/28?" in url:
                return detalle(28, [("2026-08-31", 33.5)])
            return detalle(4, [("2026-09-25", 1545.12), ("2026-09-24", 1538.39)])

        with self.settings(BCRA_API_URL="https://bcra.test/v4.0"):
            lecturas, simulacro = pedir(fuentes.bcra, side_effect=get)
        self.assertEqual(
            lecturas,
            [
                ("INFLACION_MENSUAL", date(2026, 8, 31), Decimal("1.7")),
                ("INFLACION_INTERANUAL", date(2026, 8, 31), Decimal("33.5")),
                ("USD_MINORISTA", date(2026, 9, 25), Decimal("1545.12")),
                ("USD_MINORISTA", date(2026, 9, 24), Decimal("1538.39")),
            ],
        )
        self.assertEqual(simulacro.call_count, 3)
        self.assertIn("desde=2026-05-15", simulacro.call_args_list[0].args[0])

    def test_06_bcra_una_version_retirada_es_error_de_la_fuente(self):
        retirada = respuesta({"status": 410, "errorMessages": ["Deprecada"]}, 410)
        self.assertFalla(fuentes.bcra, "respondió 410", return_value=retirada)

    def test_07_bcra_una_respuesta_con_otra_forma_es_error_de_la_fuente(self):
        rara = respuesta({"results": [{"idVariable": 27, "detalle": [{"d": 1}]}]})
        self.assertFalla(fuentes.bcra, "la respuesta no tiene la forma esperada", return_value=rara)

    def test_08_bcra_una_caida_de_red_es_error_de_la_fuente(self):
        self.assertFalla(fuentes.bcra, "no se pudo conectar", side_effect=requests.ConnectionError)


class TareaDiaria(Prueba):
    def test_01_consulta_las_fuentes_aunque_el_dato_no_haya_vencido(self):
        falsa = FuenteFalsa()
        falsa.lecturas = [("IPC_GENERAL", date(2026, 8, 1), Decimal("12276.766"))]
        hace_una_hora = ahora() - timedelta(hours=1)
        IndicadorActualizacion.objects.using("duenio").all().delete()
        IndicadorActualizacion.objects.using("duenio").create(
            fuente="PRUEBA", actualizado_en=hace_una_hora, intentado_en=hace_una_hora
        )
        self.addCleanup(IndicadorActualizacion.objects.using("duenio").all().delete)
        self.addCleanup(IndicadorEconomico.objects.using("duenio").all().delete)
        with mock.patch.dict(fuentes.FUENTES, {"PRUEBA": falsa}, clear=True):
            call_command("indicadores")
        self.assertEqual(falsa.llamadas, 1)
        estado = IndicadorActualizacion.objects.using("duenio").get(fuente="PRUEBA")
        self.assertGreater(estado.actualizado_en, hace_una_hora)
        self.assertEqual(IndicadorEconomico.objects.using("duenio").count(), 1)
