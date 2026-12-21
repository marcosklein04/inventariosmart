"""docs/openapi.json, de donde sale el cliente de la web, tiene las mismas rutas que la API."""

import json
import re
from pathlib import Path

from django.test import SimpleTestCase

from inventario.urls import urlpatterns

CONTRATO = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"
METODOS = ("get", "post", "patch", "put", "delete")


class Contrato(SimpleTestCase):
    def test_las_rutas_y_metodos_coinciden(self):
        def normal(ruta):
            return re.sub(r"[<{][^>}]+[>}]", "{}", ruta)

        documentadas = {
            (metodo, normal(ruta))
            for ruta, metodos in json.loads(CONTRATO.read_text("utf-8"))["paths"].items()
            for metodo in metodos
        }
        reales = {
            (metodo, normal(f"/api/v1/{ruta.pattern}"))
            for ruta in urlpatterns
            for metodo in METODOS
            if hasattr(ruta.callback.view_class, metodo)
            # Los avisos de Tienda Nube no son para los clientes de la API.
            and "webhook" not in str(ruta.pattern)
        }
        self.assertEqual(documentadas - reales, set(), "faltan en la API")
        self.assertEqual(reales - documentadas, set(), "faltan en docs/openapi.json")
