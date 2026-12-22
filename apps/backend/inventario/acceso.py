"""Quién hace el pedido y qué puede hacer. La persona se resuelve contra la base en cada pedido:
un cambio de rol, de plan o una baja rigen enseguida."""

import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.module_loading import import_string
from rest_framework.authentication import BaseAuthentication

from . import errores, pagos, tenant
from .firebase import Identidad
from .models import Comercio, Usuario

log = logging.getLogger("inventario.acceso")


class FirebaseAuth(BaseAuthentication):
    def authenticate(self, request):
        esquema, _, token = request.headers.get("Authorization", "").partition(" ")
        if esquema.lower() != "bearer" or not token.strip():
            raise errores.no_autenticado()
        try:
            identidad = import_string(settings.VERIFICADOR_TOKEN)(token.strip())
        except Exception as exc:
            log.debug("Token rechazado: %s", exc)
            raise errores.no_autenticado(
                "La sesión no es válida o venció. Volvé a iniciar sesión."
            ) from exc

        usuario = resolver(identidad)
        if not usuario.activo:
            raise errores.sin_permiso(
                "Tu acceso a este comercio fue dado de baja. Hablá con el dueño."
            )
        if usuario.comercio.plan_vence:
            # Canceló la suscripción: terminado lo pagado, vuelve a FREE.
            with tenant.como_sistema():
                pagos.vencer(Comercio.objects.select_for_update().get(id=usuario.comercio_id), usuario.id)
                usuario.comercio.refresh_from_db()
        tenant.entrar(
            tenant.Tenant(usuario.comercio_id, usuario.id, usuario.rol, usuario.comercio.plan)
        )
        return usuario, None


def resolver(identidad: Identidad) -> Usuario:
    """Usuario existente, invitación pendiente que se vincula, o comercio nuevo (CP-11.2, 11.3b)."""
    with tenant.como_sistema():
        usuario = _por_uid(identidad.uid)
        if usuario:
            return usuario
        try:
            with transaction.atomic():
                return _vincular_o_crear(identidad)
        except IntegrityError:
            # Dos pedidos a la vez de alguien nuevo: el otro ya lo creó (CP-11.2b).
            usuario = _por_uid(identidad.uid)
            if usuario:
                return usuario
            raise


def _por_uid(uid):
    return Usuario.todos.select_related("comercio").filter(firebase_uid=uid).first()


def _vincular_o_crear(identidad):
    email = (identidad.email or "").strip().lower()
    if not email:
        raise errores.conflicto(
            "Tu cuenta no tiene un email verificado; no podemos crear el comercio."
        )
    # Sin esto, cualquiera que conozca un email se queda con su invitación (CP-11.3g) o crea un
    # comercio con él y bloquea que lo inviten (CP-11.2e).
    if not identidad.email_verificado:
        raise errores.email_sin_verificar()
    usuario = Usuario.todos.select_related("comercio").filter(email=email).first()
    if usuario:
        if usuario.firebase_uid and usuario.firebase_uid != identidad.uid:
            raise errores.conflicto("Ese email ya está asociado a otra cuenta de InventarioSmart.")
        usuario.firebase_uid = identidad.uid
        usuario.nombre = usuario.nombre or identidad.nombre
        usuario.save(update_fields=["firebase_uid", "nombre"])
        log.info("Invitación vinculada al comercio %s", usuario.comercio_id)
        return usuario

    comercio = Comercio.objects.create(
        nombre=f"Comercio de {identidad.nombre or email.split('@')[0]}"[:120]
    )
    log.info("Comercio creado: %s", comercio.id)
    return Usuario.todos.create(
        comercio=comercio, firebase_uid=identidad.uid, email=email, nombre=identidad.nombre
    )
