from rest_framework import serializers

from ..models import Plan, Rol

NOMBRE_CORTO = "El nombre del comercio debe tener al menos 2 caracteres."


def _nombre_comercio(**kwargs):
    return serializers.CharField(
        min_length=2,
        max_length=120,
        error_messages={
            "blank": NOMBRE_CORTO,
            "min_length": NOMBRE_CORTO,
            "max_length": "El nombre del comercio no puede superar los 120 caracteres.",
        },
        **kwargs,
    )


class OnboardingSerializer(serializers.Serializer):
    nombreComercio = _nombre_comercio()


class ComercioPatchSerializer(serializers.Serializer):
    nombre = _nombre_comercio(required=False)
    cuit = serializers.RegexField(
        r"^\d{11}\Z",
        required=False,
        allow_null=True,
        error_messages={"invalid": "El CUIT debe tener 11 dígitos, sin guiones."},
    )
    ivaDefault = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=0,
        max_value=100,
        required=False,
        error_messages={
            "invalid": "La alícuota de IVA debe ser un número.",
            "min_value": "La alícuota de IVA no puede ser negativa.",
            "max_value": "La alícuota de IVA no puede superar 100.",
        },
    )

    def validate(self, datos):
        if not datos:
            raise serializers.ValidationError("No hay nada para actualizar.")
        return datos


class InvitacionSerializer(serializers.Serializer):
    email = serializers.EmailField(
        max_length=254, error_messages={"invalid": "El email no tiene un formato válido."}
    )
    rol = serializers.ChoiceField(Rol.choices)

    def validate_email(self, email):
        return email.lower()


class UsuarioPatchSerializer(serializers.Serializer):
    rol = serializers.ChoiceField(Rol.choices, required=False)
    activo = serializers.BooleanField(required=False)

    def validate(self, datos):
        if not datos:
            raise serializers.ValidationError("Indicá el rol o el estado a cambiar.")
        return datos


class PagoPlanSerializer(serializers.Serializer):
    _elegir = "Elegí un plan pago: PRO o PREMIUM."
    plan = serializers.ChoiceField(
        ["PRO", "PREMIUM"],
        error_messages={"invalid_choice": _elegir, "required": _elegir, "null": _elegir},
    )


class CambioPlanSerializer(serializers.Serializer):
    _elegir = "Elegí un plan: FREE, PRO o PREMIUM."
    plan = serializers.ChoiceField(
        Plan.choices,
        error_messages={"invalid_choice": _elegir, "required": _elegir, "null": _elegir},
    )

