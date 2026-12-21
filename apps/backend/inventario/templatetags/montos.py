from decimal import Decimal

from django import template

from ..calculo import con_coma, en_pesos

register = template.Library()


@register.filter
def monto(valor):
    return "—" if valor is None else en_pesos(Decimal(valor))


@register.filter
def pct(valor):
    return "—" if valor is None else f"{con_coma(Decimal(valor))} %"
