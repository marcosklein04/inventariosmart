from rest_framework import serializers

from ..validadores import (
    Alicuota,
    Entero,
    Monto,
    PaginaSerializer,
    Texto,
    TextoOpcional,
    Uuid,
)


def _codigo(**kwargs):
    return Texto(
        max_length=64,
        vacio="El código es obligatorio.",
        largo="El código no puede superar los 64 caracteres.",
        **kwargs,
    )


def _nombre(**kwargs):
    return Texto(
        min_length=2,
        max_length=120,
        vacio="El nombre debe tener al menos 2 caracteres.",
        largo="El nombre no puede superar los 120 caracteres.",
        **kwargs,
    )


def _categoria():
    return TextoOpcional(
        max_length=60, largo="La categoría no puede superar los 60 caracteres."
    )


def _dias(**kwargs):
    return Entero(
        "Los días de anticipación",
        maximo=90,
        bajo="Los días de anticipación no pueden ser negativos.",
        alto="Los días de anticipación no pueden superar 90.",
        **kwargs,
    )


class ProductoSerializer(serializers.Serializer):
    codigo = _codigo()
    nombre = _nombre()
    categoria = _categoria()
    precioVenta = Monto()
    # Si falta, el IVA por defecto del comercio.
    alicuotaIva = Alicuota(required=False)
    costoReposicion = Monto()
    stockInicial = Entero("El stock inicial", default=0)
    stockSeguridad = Entero("El stock de seguridad", default=0)
    diasAnticipacionAlerta = _dias(default=3)


class ProductoPatchSerializer(serializers.Serializer):
    codigo = _codigo(required=False)
    nombre = _nombre(required=False)
    categoria = _categoria()
    precioVenta = Monto(required=False)
    alicuotaIva = Alicuota(required=False)
    costoReposicion = Monto(required=False)
    stockSeguridad = Entero("El stock de seguridad", required=False)
    diasAnticipacionAlerta = _dias(required=False)
    # null quita el proveedor principal; el costo no cambia.
    proveedorPrincipalId = Uuid("Elegí un proveedor válido.", required=False, allow_null=True)
    activo = serializers.BooleanField(required=False)

    def validate(self, datos):
        if "stockActual" in self.initial_data:
            raise serializers.ValidationError(
                {
                    "stockActual": "El stock no se edita a mano: registrá un movimiento de "
                    "ingreso o ajuste."
                }
            )
        if not datos:
            raise serializers.ValidationError("No hay nada para actualizar.")
        return datos


class ConsultaSerializer(PaginaSerializer):
    q = serializers.CharField(max_length=120, required=False, allow_blank=True)
    estado = serializers.ChoiceField(["SIN_STOCK", "BAJO", "OK"], required=False)
    activo = serializers.ChoiceField(["true", "false"], default="true")
