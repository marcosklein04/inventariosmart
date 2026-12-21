from decimal import Decimal

from rest_framework.renderers import JSONRenderer
from rest_framework.utils.encoders import JSONEncoder


class CodificadorJson(JSONEncoder):
    """Los montos viajan como texto ("1234.50"): en un número de JSON se pueden perder centavos."""

    def default(self, obj):
        return str(obj) if isinstance(obj, Decimal) else super().default(obj)


class Json(JSONRenderer):
    encoder_class = CodificadorJson
