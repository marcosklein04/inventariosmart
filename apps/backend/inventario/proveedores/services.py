"""Proveedores (HU-02)."""

from .. import errores, tenant
from ..api import iso
from ..models import Proveedor
from . import whatsapp
from .costos import proveedor_del_comercio

COLUMNAS = {
    "nombre": "nombre",
    "contacto": "contacto",
    "email": "email",
    "telefono": "telefono",
    "canalPreferido": "canal_preferido",
    "cuit": "cuit",
    "leadTimeDias": "lead_time_dias",
    "confiabilidad": "confiabilidad",
    "notas": "notas",
    "activo": "activo",
}


def contacto_de(p):
    return {
        "whatsapp": whatsapp.normalizar(p.telefono),
        "canalPreferido": p.canal_preferido,
        "canal": whatsapp.canal_de(p),
    }


def a_proveedor(p):
    return {
        "id": p.id,
        "nombre": p.nombre,
        "contacto": p.contacto,
        "email": p.email,
        "telefono": p.telefono,
        **contacto_de(p),
        "cuit": p.cuit,
        "leadTimeDias": p.lead_time_dias,
        "confiabilidad": p.confiabilidad,
        "notas": p.notas,
        "activo": p.activo,
        "creadoEn": iso(p.creado_en),
        "actualizadoEn": iso(p.actualizado_en),
    }


def guardar(datos, id=None):
    """Alta, edición y reactivación (CP-02.1 a CP-02.3)."""
    if id is None:
        proveedor = Proveedor(comercio_id=tenant.requerido().comercio_id)
    else:
        proveedor = proveedor_del_comercio(id)
    for campo, valor in datos.items():
        setattr(proveedor, COLUMNAS[campo], valor)

    normalizado = proveedor.nombre.upper()
    if normalizado != proveedor.nombre_normalizado:
        _verificar_nombre_libre(normalizado)
        proveedor.nombre_normalizado = normalizado
    # Contra lo que queda guardado: borrar el teléfono con WhatsApp preferido también falla.
    if datos.keys() & {"canalPreferido", "email", "telefono"}:
        error = whatsapp.error_de_preferido(proveedor)
        if error:
            raise errores.validacion(error, {"canalPreferido": error})
    proveedor.save()
    return proveedor


def _verificar_nombre_libre(normalizado):
    otro = Proveedor.objects.filter(nombre_normalizado=normalizado).first()
    if otro is None:
        return
    raise errores.conflicto(
        f"Ya existe un proveedor llamado {otro.nombre}."
        if otro.activo
        else f"{otro.nombre} es un proveedor dado de baja. Reactivalo en lugar de crear otro.",
        {"proveedorId": otro.id, "activo": otro.activo},
    )
