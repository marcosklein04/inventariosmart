"""Fuentes públicas de indicadores: INDEC (datos.gob.ar) y BCRA. Cada una recibe desde qué día y
devuelve [(serie, fecha, valor)]."""

from datetime import date
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

from .. import tiempo
from ..campos import ahora


class ErrorFuente(Exception):
    """No respondió, respondió con error o cambió la forma de la respuesta."""


def _pedir(url):
    try:
        respuesta = requests.get(url, headers={"Accept": "application/json"}, timeout=10)
    except requests.Timeout as exc:
        raise ErrorFuente("no respondió a tiempo") from exc
    except requests.RequestException as exc:
        raise ErrorFuente("no se pudo conectar") from exc
    if not respuesta.ok:
        raise ErrorFuente(f"respondió {respuesta.status_code}")
    try:
        return respuesta.json(parse_float=Decimal)
    except ValueError as exc:
        raise ErrorFuente("la respuesta no es JSON") from exc


def indec(desde):
    """IPC nacional, base diciembre 2016: nivel general y bienes."""
    datos = _pedir(
        f"{settings.INDEC_API_URL}/series/?ids=148.3_INIVELNAL_DICI_M_26,147.3_IBIENESNAL_DICI_T_19"
        f"&start_date={desde:%Y-%m}-01&format=json&metadata=none&limit=1000"
    )
    try:
        return [
            (serie, date.fromisoformat(fecha), Decimal(valor))
            for fecha, general, bienes in datos["data"]
            for serie, valor in (("IPC_GENERAL", general), ("IPC_BIENES", bienes))
            if valor is not None
        ]
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ErrorFuente("la respuesta no tiene la forma esperada") from exc


def bcra(desde):
    """Inflación mensual e interanual, y dólar minorista (diario: alcanza con el último mes)."""
    hoy = ahora().astimezone(tiempo.BUENOS_AIRES).date()
    lecturas = []
    for variable, serie, inicio in (
        (27, "INFLACION_MENSUAL", desde),
        (28, "INFLACION_INTERANUAL", desde),
        (4, "USD_MINORISTA", hoy - 30 * tiempo.DIA),
    ):
        datos = _pedir(
            f"{settings.BCRA_API_URL}/monetarias/{variable}?desde={inicio}&hasta={hoy}&limit=1000"
        )
        try:
            lecturas += [
                (serie, date.fromisoformat(d["fecha"]), Decimal(d["valor"]))
                for r in datos["results"]
                if r["idVariable"] == variable
                for d in r["detalle"]
            ]
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ErrorFuente("la respuesta no tiene la forma esperada") from exc
    return lecturas


FUENTES = {"INDEC": indec, "BCRA": bcra}
