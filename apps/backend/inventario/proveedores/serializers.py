from rest_framework import serializers

from ..planillas import LIMITE_FILAS
from ..validadores import (
    Entero,
    Fecha,
    Monto,
    PaginaSerializer,
    Texto,
    TextoOpcional,
    Uuid,
)


def _opcional(maximo, que):
    return TextoOpcional(
        max_length=maximo, largo=f"{que} no puede superar los {maximo} caracteres."
    )


def _nombre(**kwargs):
    return Texto(
        min_length=2,
        max_length=120,
        vacio="El nombre debe tener al menos 2 caracteres.",
        largo="El nombre no puede superar los 120 caracteres.",
        **kwargs,
    )


def _plazo(**kwargs):
    return Entero(
        "El plazo de entrega",
        maximo=365,
        alto="El plazo de entrega no puede superar los 365 días.",
        **kwargs,
    )


def _confiabilidad(**kwargs):
    rango = "La confiabilidad va de 1 a 5."
    return Entero("La confiabilidad", minimo=1, maximo=5, bajo=rango, alto=rango, **kwargs)


class ProveedorSerializer(serializers.Serializer):
    nombre = _nombre()
    contacto = _opcional(120, "El contacto")
    email = TextoOpcional(max_length=254)
    telefono = _opcional(40, "El teléfono")
    canalPreferido = serializers.ChoiceField(
        ["EMAIL", "WHATSAPP"],
        required=False,
        allow_null=True,
        error_messages={"invalid_choice": "Elegí correo o WhatsApp."},
    )
    cuit = TextoOpcional()
    leadTimeDias = _plazo(default=7)
    confiabilidad = _confiabilidad(default=3)
    notas = _opcional(500, "Las notas")

    def validate_email(self, valor):
        if valor:
            serializers.EmailField(
                error_messages={"invalid": "El email no es válido."}
            ).run_validation(valor)
        return valor

    def validate_cuit(self, valor):
        if valor and not (len(valor) == 11 and valor.isascii() and valor.isdigit()):
            raise serializers.ValidationError("El CUIT debe tener 11 dígitos, sin guiones.")
        return valor


class ProveedorPatchSerializer(ProveedorSerializer):
    nombre = _nombre(required=False)
    leadTimeDias = _plazo(required=False)
    confiabilidad = _confiabilidad(required=False)
    activo = serializers.BooleanField(required=False)

    def validate(self, datos):
        if not datos:
            raise serializers.ValidationError("No hay nada para actualizar.")
        return datos


class ConsultaSerializer(PaginaSerializer):
    q = serializers.CharField(max_length=120, required=False, allow_blank=True)
    activo = serializers.ChoiceField(["true", "false"], default="true")


class CostoSerializer(serializers.Serializer):
    productoId = Uuid("Elegí un producto.")
    costoNeto = Monto()


def _costos(maximo, vacio, largo):
    return CostoSerializer(
        many=True,
        allow_empty=False,
        max_length=maximo,
        error_messages={"empty": vacio, "max_length": largo},
    )


def _por_producto(items, repetidos):
    costos = {i["productoId"]: i["costoNeto"] for i in items}
    if len(costos) != len(items):
        raise serializers.ValidationError(repetidos)
    return costos


class CostosSerializer(serializers.Serializer):
    items = _costos(
        500,
        "Cargá al menos un costo.",
        "Hasta 500 costos por carga manual; para más, importá una lista.",
    )
    vigenteDesde = Fecha(
        pasada=True,
        required=False,
        error_messages={"futura": "La fecha de vigencia no puede ser futura."},
    )

    def validate_items(self, items):
        return _por_producto(items, "Hay productos repetidos en la carga.")


class ListaSerializer(serializers.Serializer):
    items = _costos(
        LIMITE_FILAS,
        "No hay costos para importar.",
        f"Hasta {LIMITE_FILAS} filas por importación.",
    )

    def validate_items(self, items):
        return _por_producto(items, "Hay productos repetidos en la importación.")
