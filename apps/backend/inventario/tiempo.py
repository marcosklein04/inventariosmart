"""Fechas del negocio: rigen las de Buenos Aires. Un mes viaja como "2026-12"."""

from datetime import date, datetime, timedelta, timezone

from .campos import ahora

DIA = timedelta(days=1)
SIEMPRE = datetime(1970, 1, 1, tzinfo=timezone.utc)
# Argentina no tiene horario de verano: el desfase es fijo.
BUENOS_AIRES = timezone(timedelta(hours=-3))


def reloj():
    """La hora de los cálculos que dependen del momento de la consulta. Las pruebas la fijan."""
    return ahora()


def mes_actual():
    return a_mes(ahora().astimezone(BUENOS_AIRES))


def a_mes(fecha):
    return f"{fecha:%Y-%m}"


def primer_dia(mes):
    return date.fromisoformat(f"{mes}-01")


def sumar_meses(mes, cantidad):
    total = int(mes[:4]) * 12 + int(mes[5:]) - 1 + cantidad
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def meses_entre(a, b):
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:]) - int(a[5:])


def inicio_de_mes(mes):
    return datetime.combine(primer_dia(mes), datetime.min.time(), BUENOS_AIRES)


def rango_del_mes(mes):
    return inicio_de_mes(mes), inicio_de_mes(sumar_meses(mes, 1))
