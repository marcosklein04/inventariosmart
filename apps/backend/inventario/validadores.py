"""Campos de entrada compartidos. Son estrictos con el tipo: "5" no es un número."""

import re
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .calculo import redondear

ENTERO_MAX = 2_147_483_647
CENTAVO = Decimal("0.01")


class Texto(serializers.CharField):
    """Con `vacio`, ese mensaje vale para el campo vacío y para el largo mínimo."""

    def __init__(self, *, vacio=None, largo=None, **kwargs):
        mensajes = kwargs.pop("error_messages", {})
        if vacio:
            mensajes |= {"blank": vacio, "min_length": vacio}
        if largo:
            mensajes["max_length"] = largo
        super().__init__(error_messages=mensajes, **kwargs)

    def to_internal_value(self, dato):
        if not isinstance(dato, str):
            self.fail("invalid")
        return super().to_internal_value(dato)


class TextoOpcional(Texto):
    """Vacío es lo mismo que null."""

    def __init__(self, **kwargs):
        super().__init__(required=False, allow_null=True, allow_blank=True, **kwargs)

    def run_validation(self, dato=serializers.empty):
        return super().run_validation(dato) or None


class Monto(serializers.Field):
    """Pesos: número o texto, sin signo y con hasta 2 decimales."""

    default_error_messages = {
        "invalid": "Ingresá un monto en pesos, sin signo y con hasta 2 decimales.",
    }

    def to_internal_value(self, dato):
        if isinstance(dato, bool) or not isinstance(dato, (int, float, str, Decimal)):
            self.fail("invalid")
        texto = str(dato).strip().replace(",", ".")
        if not re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,2})?", texto):
            self.fail("invalid")
        return Decimal(texto).quantize(CENTAVO)

    def to_representation(self, valor):
        return pesos(valor)


class Entero(serializers.Field):
    def __init__(self, que, *, minimo=0, maximo=ENTERO_MAX, bajo=None, alto=None, **kwargs):
        self.minimo, self.maximo = minimo, maximo
        entero = f"{que} debe ser un número entero."
        super().__init__(
            error_messages={
                "invalid": entero,
                "null": entero,
                "bajo": bajo or f"{que} no puede ser negativo.",
                "alto": alto or f"{que} es demasiado grande.",
            },
            **kwargs,
        )

    def to_internal_value(self, dato):
        es_entero = isinstance(dato, int) and not isinstance(dato, bool)
        if not es_entero and not (isinstance(dato, float) and dato.is_integer()):
            self.fail("invalid")
        if self.minimo is not None and dato < self.minimo:
            self.fail("bajo")
        if abs(dato) > self.maximo:
            self.fail("alto")
        return int(dato)

    def to_representation(self, valor):
        return valor


def cantidad(**kwargs):
    return Entero("La cantidad", minimo=1, bajo="La cantidad debe ser mayor a 0.", **kwargs)


class Alicuota(serializers.Field):
    default_error_messages = {
        "invalid": "La alícuota de IVA debe ser un número.",
        "bajo": "La alícuota de IVA no puede ser negativa.",
        "alto": "La alícuota de IVA no puede superar 100.",
    }

    def to_internal_value(self, dato):
        if isinstance(dato, bool) or not isinstance(dato, (int, float, Decimal)) or dato != dato:
            self.fail("invalid")
        if dato < 0:
            self.fail("bajo")
        if dato > 100:
            self.fail("alto")
        return Decimal(str(dato)).quantize(CENTAVO)

    def to_representation(self, valor):
        return float(valor)


class Uuid(serializers.UUIDField):
    def __init__(self, mensaje="El identificador no es válido.", **kwargs):
        super().__init__(error_messages={"invalid": mensaje, "null": mensaje}, **kwargs)

    def to_internal_value(self, dato):
        if not isinstance(dato, str) or len(dato) != 36:
            self.fail("invalid", value=dato)
        return super().to_internal_value(dato)


class Fecha(serializers.Field):
    """ISO 8601 con zona horaria. Con `pasada`, no puede ser futura."""

    default_error_messages = {
        "invalid": "La fecha debe estar en formato ISO 8601.",
        "futura": "La fecha no puede ser futura.",
    }

    def __init__(self, *, pasada=False, **kwargs):
        self.pasada = pasada
        super().__init__(**kwargs)

    def to_internal_value(self, dato):
        try:
            fecha = datetime.fromisoformat(dato)
        except (TypeError, ValueError):
            self.fail("invalid")
        if fecha.tzinfo is None:
            self.fail("invalid")
        # Cinco minutos de tolerancia: el reloj de quien carga puede estar adelantado.
        if self.pasada and fecha > timezone.now() + timedelta(minutes=5):
            self.fail("futura")
        return fecha.replace(microsecond=fecha.microsecond // 1000 * 1000)


class Mes(serializers.RegexField):
    def __init__(self, **kwargs):
        mensaje = "Indicá el mes en formato AAAA-MM."
        super().__init__(
            r"^\d{4}-(0[1-9]|1[0-2])$",
            error_messages={"invalid": mensaje, "blank": mensaje, "null": mensaje},
            **kwargs,
        )


class Dias(serializers.ChoiceField):
    """Uno de los períodos que ofrece la pantalla."""

    def __init__(self, opciones, **kwargs):
        *primeras, ultima = opciones
        mensaje = f"Elegí {', '.join(map(str, primeras))} o {ultima} días."
        super().__init__(opciones, error_messages={"invalid_choice": mensaje}, **kwargs)


class PaginaSerializer(serializers.Serializer):
    cursor = serializers.CharField(max_length=400, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=25)


def observacion():
    return TextoOpcional(
        max_length=200, largo="La observación no puede superar los 200 caracteres."
    )


def sin_repetidos(items, mensaje):
    if len({i["productoId"] for i in items}) != len(items):
        raise serializers.ValidationError(mensaje)
    return items


def pesos(valor):
    """Con dos decimales. Un Decimal viaja como texto: "1234.50"."""
    return None if valor is None else redondear(valor)
