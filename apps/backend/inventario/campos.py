"""Piezas para que los modelos coincidan con los tipos de PostgreSQL."""

from datetime import timedelta

from django.db import models
from django.utils import timezone


def ahora():
    """Con milisegundos, la precisión de las columnas: lo guardado y lo devuelto son iguales."""
    t = timezone.now()
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


class EnumPg(models.CharField):
    """Columna de un tipo enum de PostgreSQL ya existente."""

    def __init__(self, tipo, opciones=None, **kwargs):
        self.tipo = tipo
        if opciones is not None:
            kwargs["choices"] = opciones.choices
        kwargs.setdefault("max_length", 40)
        super().__init__(**kwargs)

    def deconstruct(self):
        nombre, ruta, args, kwargs = super().deconstruct()
        return nombre, ruta, [self.tipo, *args], kwargs

    def db_type(self, connection):
        return self.tipo

    def cast_db_type(self, connection):
        return self.tipo


class FechaEdicion(models.DateTimeField):
    """`auto_now` con la misma precisión que la columna. Siempre avanza, aunque dos cambios caigan en
    el mismo milisegundo: una orden la usa como versión."""

    def pre_save(self, instancia, add):
        previo = getattr(instancia, self.attname)
        valor = ahora()
        if previo and not add:
            valor = max(valor, previo + timedelta(milliseconds=1))
        setattr(instancia, self.attname, valor)
        return valor
