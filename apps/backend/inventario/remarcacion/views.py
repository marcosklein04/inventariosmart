from rest_framework import serializers
from rest_framework.response import Response

from ..api import Vista, permite
from ..cursor import por_fecha
from ..models import CriterioRemarcacion
from ..validadores import Mes, Monto, PaginaSerializer, Uuid, sin_repetidos
from . import services

MAX_PRODUCTOS = 5000


class Porciento(serializers.Field):
    """Un número mayor a 0. Se guarda como llegó: queda en los parámetros del lote."""

    def __init__(self, falta, bajo, maximo, alto, **kwargs):
        self.maximo = maximo
        super().__init__(
            error_messages={"invalid": falta, "null": falta, "bajo": bajo, "alto": alto}, **kwargs
        )

    def to_internal_value(self, dato):
        if isinstance(dato, bool) or not isinstance(dato, (int, float)) or dato != dato:
            self.fail("invalid")
        if dato <= 0:
            self.fail("bajo")
        if dato > self.maximo:
            self.fail("alto")
        return dato


def _criterio():
    mensaje = "Elegí un criterio de remarcación."
    return serializers.ChoiceField(
        CriterioRemarcacion.values,
        error_messages=dict.fromkeys(("invalid_choice", "required", "null"), mensaje),
    )


def _redondeo(**kwargs):
    return serializers.ChoiceField(
        list(services.MULTIPLOS),
        error_messages={"invalid_choice": "Elegí un redondeo válido."},
        **kwargs,
    )


class ParametrosSerializer(serializers.Serializer):
    porcentaje = Porciento(
        "Indicá el porcentaje.",
        "El porcentaje debe ser mayor a 0.",
        500,
        "El porcentaje no puede superar 500.",
        required=False,
    )
    margen = Porciento(
        "Indicá el margen objetivo.",
        "El margen debe ser mayor a 0.",
        95,
        "El margen no puede superar 95 %.",
        required=False,
    )
    redondeo = _redondeo(required=False)
    permitirBajas = serializers.BooleanField(required=False)
    # Período de la comparación con la inflación; por defecto, el de esa pantalla.
    desde = Mes(required=False)
    hasta = Mes(required=False)


class VistaPreviaSerializer(ParametrosSerializer):
    criterio = _criterio()
    # Sin indicarlos, todos los activos.
    productoIds = serializers.ListField(
        child=Uuid("Producto inválido."),
        required=False,
        allow_empty=False,
        max_length=MAX_PRODUCTOS,
        error_messages={
            "empty": "Elegí al menos un producto.",
            "max_length": f"Hasta {MAX_PRODUCTOS} productos por remarcación.",
        },
    )
    estado = serializers.ChoiceField(["ATRASADO", "ALINEADO", "ADELANTADO"], required=False)
    redondeo = _redondeo(default="NINGUNO")
    permitirBajas = serializers.BooleanField(default=False)

    def validate(self, datos):
        propio = {"PORCENTAJE": "porcentaje", "MARGEN_OBJETIVO": "margen"}.get(datos["criterio"])
        if propio and propio not in datos:
            raise serializers.ValidationError(
                {propio: self.fields[propio].error_messages["invalid"]}
            )
        return {c: v for c, v in datos.items() if c == propio or c not in ("porcentaje", "margen")}


class ItemSerializer(serializers.Serializer):
    productoId = Uuid("Producto inválido.")
    # El que se vio en la vista previa: si cambió, no se aplica nada.
    precioActual = Monto()
    precioNuevo = Monto()

    def validate(self, datos):
        if datos["precioNuevo"] <= 0:
            raise serializers.ValidationError(
                {"precioNuevo": "El precio nuevo debe ser mayor a 0."}
            )
        if datos["precioNuevo"] == datos["precioActual"]:
            raise serializers.ValidationError(
                {"precioNuevo": "El precio nuevo es igual al actual."}
            )
        return datos


class AplicarSerializer(serializers.Serializer):
    criterio = _criterio()
    parametros = ParametrosSerializer(default=dict)
    items = ItemSerializer(
        many=True,
        allow_empty=False,
        max_length=MAX_PRODUCTOS,
        error_messages={
            "empty": "Elegí al menos un producto para remarcar.",
            "max_length": f"Hasta {MAX_PRODUCTOS} productos por remarcación.",
        },
    )

    def validate_items(self, items):
        return sin_repetidos(items, "Hay productos repetidos.")


class VistaPrevia(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def post(self, request):
        return Response(services.vista_previa(self.cuerpo(VistaPreviaSerializer)))


class Aplicar(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request):
        lote = services.aplicar(self.cuerpo(AplicarSerializer))
        return Response(services.a_detalle(services.obtener(lote.id)), status=201)


class Lotes(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request):
        q = self.consulta(PaginaSerializer)
        filas, siguiente = por_fecha(
            services.con_datos(), "creado_en", q.get("cursor"), q["limit"]
        )
        return Response(
            {"items": [services.a_lote(x) for x in filas], "siguienteCursor": siguiente}
        )


class LoteDetalle(Vista):
    @permite("DUENIO", "CONTADOR", plan="PRO")
    def get(self, request, id):
        return Response(services.a_detalle(services.obtener(self.kwargs["id"])))


class Deshacer(Vista):
    @permite("DUENIO", plan="PRO")
    def post(self, request, id):
        lote, omitidos = services.deshacer(self.kwargs["id"])
        detalle = services.a_detalle(services.obtener(lote.id))
        return Response({**detalle, "productosOmitidos": omitidos})
