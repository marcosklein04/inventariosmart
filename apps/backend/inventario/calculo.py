"""Cuentas compartidas: redondeo de montos, márgenes (RN-01 a RN-03) y orden alfabético."""

import unicodedata
from decimal import ROUND_HALF_UP, Decimal

CIEN = Decimal(100)


def redondear(numero, decimales=2):
    # El + 0 evita el "-0.00".
    return Decimal(numero).quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP) + 0


def precio_neto(con_iva, alicuota):
    """RN-03: el precio sin el IVA incluido."""
    return redondear(con_iva / (1 + alicuota / CIEN))


def porcentaje(parte, base):
    """None si la base no es positiva."""
    return redondear(parte / base * CIEN) if base > 0 else None


def variacion(actual, anterior):
    return porcentaje(actual - anterior, anterior)


def con_coma(numero):
    """ "2.000,00", para los textos."""
    return f"{redondear(numero):,.2f}".translate(str.maketrans(",.", ".,"))


def en_pesos(monto):
    return f"$ {con_coma(monto)}"


def alfabetico(texto):
    """Clave de orden sin distinguir tildes ni mayúsculas."""
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)
    ).casefold()
