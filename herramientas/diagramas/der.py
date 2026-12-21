"""Genera docs/diagramas/der.mmd (Mermaid erDiagram) desde los modelos de apps/backend.

Uso, desde la raíz: python herramientas/diagramas/der.py && node herramientas/diagramas/renderizar.mjs der
"""

import os
import re
import sys
from pathlib import Path

import django

sys.path.insert(0, "apps/backend")
os.environ.setdefault("SECRET_KEY", "x")
os.environ.setdefault("DATABASE_URL", "postgresql://localhost/x")  # no se conecta
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
django.setup()

from django.apps import apps  # noqa: E402
from django.db import connection  # noqa: E402

TIPOS = {
    "numeric": "decimal",
    "integer": "int",
    "boolean": "bool",
    "timestamp with time zone": "timestamptz",
}
tablas, relaciones = [], []
modelos = list(apps.get_app_config("inventario").get_models())
for modelo in modelos:
    tabla = modelo._meta.db_table
    columnas = []
    for campo in modelo._meta.local_fields:
        tipo = re.sub(r"\(.*?\)", "", campo.db_type(connection)).strip('"')
        lista = tipo.endswith("[]")
        tipo = tipo.removesuffix("[]")
        tipo = TIPOS.get(tipo, tipo) + ("_array" if lista else "")
        claves = [
            clave
            for clave, si in [
                ("PK", campo.primary_key),
                ("FK", campo.is_relation),
                ("UK", campo.unique and not campo.primary_key),
            ]
            if si
        ]
        opcional = ' "opcional"' if campo.null else ""
        columnas.append(f"        {tipo} {campo.column} {','.join(claves)}{opcional}".rstrip())
        # Todas las tablas de negocio llevan comercio_id: se dibuja sólo comercio-usuario para que
        # el diagrama se lea.
        if campo.is_relation and (campo.name != "comercio" or tabla == "usuario"):
            izquierda = "|o" if campo.null else "||"
            derecha = "o|" if campo.unique else "o{"
            otra = campo.related_model._meta.db_table
            relaciones.append(f'    {otra} {izquierda}--{derecha} {tabla} : "{campo.name}"')
    tablas.append(f"    {tabla} {{\n" + "\n".join(columnas) + "\n    }")

Path("docs/diagramas/der.mmd").write_text(
    "%% Generado con herramientas/diagramas/der.py desde los modelos de Django (no editar a mano).\n"
    "%% Todas las tablas con comercio_id FK referencian a comercio; sólo se dibuja comercio-usuario.\n"
    "erDiagram\n" + "\n".join(relaciones + tablas) + "\n",
    encoding="utf-8",
    newline="\n",
)
print(len(modelos), "tablas,", len(relaciones), "relaciones")
