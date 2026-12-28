"""Indicadores económicos oficiales (HU-15, RNF-08). Se guardan y se sirven desde la base: las
fuentes se consultan una vez por día y, si fallan, queda el último dato."""

import logging
from datetime import timedelta

from django.db import connection

from .. import tenant, tiempo
from ..api import iso
from ..calculo import CIEN, redondear
from ..campos import ahora
from ..models import IndicadorActualizacion, IndicadorEconomico
from . import fuentes

log = logging.getLogger(__name__)
VIGENCIA = timedelta(hours=24)
# Pasado este tiempo sin una consulta exitosa, el dato se informa como desactualizado.
TOLERANCIA = timedelta(hours=48)
# Tras una falla no se insiste en cada pedido.
REINTENTO = timedelta(minutes=15)
# Los 24 meses de la comparación más la base.
MESES_HISTORIA = 25
CANDADO = 150915


def _estados():
    return IndicadorActualizacion.objects.in_bulk(list(fuentes.FUENTES))


def _vencidas():
    momento, estados = ahora(), _estados()

    def vencio(nombre):
        e = estados.get(nombre)
        if e is None:
            return True
        if e.ultimo_error is not None:
            return e.intentado_en is None or momento - e.intentado_en >= REINTENTO
        return e.actualizado_en is None or momento - e.actualizado_en > VIGENCIA

    return [nombre for nombre in fuentes.FUENTES if vencio(nombre)]


def actualizar(forzar=False):
    """Consulta las fuentes cuyo dato venció (o todas, con `forzar`). Nunca lanza."""
    try:
        if not forzar and not _vencidas():
            return
        with tenant.como_sistema():
            with connection.cursor() as c:
                c.execute("SELECT pg_try_advisory_xact_lock(%s)", [CANDADO])
                # Otro pedido ya las está consultando: mientras tanto sirve lo guardado.
                if not c.fetchone()[0]:
                    return
            # ponytail: consulta dentro del pedido (una vez por día, si la tarea diaria no corrió).
            for nombre in fuentes.FUENTES if forzar else _vencidas():
                _consultar(nombre)
    except Exception:
        log.warning("No se pudieron actualizar los indicadores", exc_info=True)


def _consultar(nombre):
    desde = tiempo.primer_dia(tiempo.sumar_meses(tiempo.mes_actual(), -MESES_HISTORIA))
    momento = ahora()
    estado = {"intentado_en": momento}
    try:
        lecturas = fuentes.FUENTES[nombre](desde)
    except fuentes.ErrorFuente as exc:
        log.warning("La fuente de indicadores %s %s", nombre, exc)
        estado["ultimo_error"] = f"{nombre}: {exc}"[:300]
    else:
        estado |= {"actualizado_en": momento, "ultimo_error": None}
        unicas = {(serie, fecha): valor for serie, fecha, valor in lecturas}
        IndicadorEconomico.objects.bulk_create(
            [
                IndicadorEconomico(
                    serie=serie,
                    fecha=fecha,
                    valor=redondear(valor, 4),
                    # El organismo que la publica: es lo que se cita junto al dato.
                    fuente="INDEC" if serie.startswith("IPC") else "BCRA",
                )
                for (serie, fecha), valor in unicas.items()
            ],
            update_conflicts=True,
            unique_fields=["serie", "fecha"],
            update_fields=["valor", "fuente", "actualizado_en"],
        )
    IndicadorActualizacion.objects.update_or_create(fuente=nombre, defaults=estado)


def _vigencia():
    estados = _estados().values()
    exitosas = [e.actualizado_en for e in estados if e.actualizado_en]
    limite = ahora() - TOLERANCIA
    al_dia = len(estados) == len(fuentes.FUENTES) and all(
        e.ultimo_error is None and e.actualizado_en and e.actualizado_en >= limite for e in estados
    )
    return {
        "actualizadoEn": iso(min(exitosas)) if exitosas else None,
        "desactualizado": not al_dia,
    }


def obtener():
    """El último valor de cada serie."""
    actualizar()
    ultimos = {
        i.serie: i
        for i in IndicadorEconomico.objects.order_by("serie", "-fecha").distinct("serie")
    }

    def valor(serie):
        i = ultimos.get(serie)
        return i and {"valor": redondear(i.valor), "fecha": i.fecha.isoformat(), "fuente": i.fuente}

    general, _ = ipc_mensual()
    periodo = next(reversed(general), None)
    return {
        "inflacionMensual": valor("INFLACION_MENSUAL"),
        "inflacionInteranual": valor("INFLACION_INTERANUAL"),
        "dolarMinorista": valor("USD_MINORISTA"),
        "ipc": periodo
        and {"valor": redondear(general[periodo]), "periodo": periodo, "fuente": "INDEC"},
        **_vigencia(),
    }


def ipc_mensual():
    """({mes: IPC general}, {mes: IPC bienes}) en orden de fecha."""
    general, bienes = {}, {}
    for i in IndicadorEconomico.objects.filter(serie__in=["IPC_GENERAL", "IPC_BIENES"]).order_by(
        "fecha"
    ):
        (general if i.serie == "IPC_GENERAL" else bienes)[tiempo.a_mes(i.fecha)] = i.valor
    # datos.gob.ar suma el último IPC semanas después de que el INDEC lo publica; el BCRA republica
    # antes la variación mensual. Con ella se estiran los meses que siguen al último índice.
    ultimo = next(reversed(general), None)
    for i in IndicadorEconomico.objects.filter(serie="INFLACION_MENSUAL").order_by("fecha"):
        mes = tiempo.a_mes(i.fecha)
        if ultimo and mes == tiempo.sumar_meses(ultimo, 1):
            general[mes] = general[ultimo] * (1 + i.valor / CIEN)
            ultimo = mes
    return general, bienes
