from rest_framework import serializers

from ..models import TipoMovimiento
from ..validadores import Entero, Fecha, PaginaSerializer, Uuid, cantidad, observacion

MOTIVOS = {
    "INGRESO": ("COMPRA", "DEVOLUCION", "OTRO"),
    "AJUSTE": ("INVENTARIO", "ROTURA", "VENCIMIENTO", "ROBO", "USO_INTERNO", "OTRO"),
}


class MovimientoSerializer(serializers.Serializer):
    _tipo = "El tipo debe ser VENTA, INGRESO o AJUSTE."
    tipo = serializers.ChoiceField(
        TipoMovimiento.choices,
        error_messages={"invalid_choice": _tipo, "required": _tipo, "null": _tipo},
    )
    productoId = Uuid("Elegí un producto.")
    cantidad = Entero("La cantidad", minimo=None)
    motivo = serializers.JSONField(required=False)
    fecha = Fecha(pasada=True, required=False)
    observacion = observacion()

    def validate(self, datos):
        tipo, mal = datos["tipo"], {}
        if tipo == "AJUSTE" and datos["cantidad"] == 0:
            mal["cantidad"] = "Indicá cuánto suma (positivo) o resta (negativo) el ajuste."
        if tipo != "AJUSTE" and datos["cantidad"] <= 0:
            mal["cantidad"] = "La cantidad debe ser mayor a 0."
        if tipo == "VENTA":
            datos.pop("motivo", None)
        elif tipo == "AJUSTE" and datos.get("motivo") not in MOTIVOS["AJUSTE"]:
            mal["motivo"] = "Elegí el motivo del ajuste."
        elif "motivo" in datos and datos["motivo"] not in MOTIVOS[tipo]:
            mal["motivo"] = "Elegí un motivo válido para un ingreso."
        if mal:
            raise serializers.ValidationError(mal)
        return datos


class ItemVentaSerializer(serializers.Serializer):
    productoId = Uuid("Elegí un producto.")
    cantidad = cantidad()


class VentaSerializer(serializers.Serializer):
    items = ItemVentaSerializer(
        many=True,
        allow_empty=False,
        max_length=100,
        error_messages={
            "empty": "Agregá al menos un producto.",
            "max_length": "Una venta puede tener hasta 100 productos.",
        },
    )
    fecha = Fecha(pasada=True, required=False)
    observacion = observacion()

    def validate_items(self, items):
        if len({i["productoId"] for i in items}) != len(items):
            raise serializers.ValidationError("Hay un producto repetido en la venta.")
        return items


class AnulacionSerializer(serializers.Serializer):
    observacion = observacion()


class ConsultaSerializer(PaginaSerializer):
    productoId = Uuid("El producto no es válido.", required=False)
    tipo = serializers.ChoiceField(TipoMovimiento.choices, required=False)
    desde = Fecha(required=False)
    hasta = Fecha(required=False)

    def validate(self, q):
        if "desde" in q and "hasta" in q and q["hasta"] < q["desde"]:
            raise serializers.ValidationError(
                {"hasta": 'La fecha "hasta" no puede ser anterior a "desde".'}
            )
        return q
