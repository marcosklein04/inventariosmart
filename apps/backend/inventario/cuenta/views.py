"""Cuenta: quién soy, comercio, usuarios del equipo y plan (HU-11, HU-14)."""

from django.db import IntegrityError, connection, transaction
from django.utils.decorators import method_decorator
from rest_framework.response import Response

from .. import errores, pagos, planes, tenant
from ..api import Vista, VistaPublica, iso, permite, sin_ceros
from ..campos import ahora
from ..cursor import por_fecha
from ..models import CambioPlan, Comercio, Producto, Usuario
from ..validadores import PaginaSerializer
from . import serializers as s


@method_decorator(transaction.non_atomic_requests, name="dispatch")
class Health(VistaPublica):
    def get(self, request):
        try:
            with connection.cursor() as c:
                c.execute("SELECT 1")
            db = "ok"
        except Exception:
            db = "error"
        return Response({"status": "ok", "db": db, "version": "0.1.0", "timestamp": iso(ahora())})


def a_comercio(c):
    return {
        "id": c.id,
        "nombre": c.nombre,
        "cuit": c.cuit,
        "plan": c.plan,
        "ivaDefault": sin_ceros(c.iva_default),
        "moneda": c.moneda,
        "onboardingPendiente": c.onboarding_pendiente,
    }


def a_usuario(u):
    estado = "INVITADO" if not u.firebase_uid else "ACTIVO" if u.activo else "INACTIVO"
    return {
        "id": u.id,
        "email": u.email,
        "nombre": u.nombre,
        "rol": u.rol,
        "activo": u.activo,
        "estado": estado,
        "creadoEn": iso(u.creado_en),
    }


def a_me(usuario):
    comercio = a_comercio(usuario.comercio)
    return {
        "usuario": a_usuario(usuario),
        "comercio": comercio,
        "rol": usuario.rol,
        "plan": comercio["plan"],
        "onboardingPendiente": comercio["onboardingPendiente"],
    }


class Me(Vista):
    def get(self, request):
        return Response(a_me(request.user))


class Onboarding(Vista):
    @permite("DUENIO")
    def post(self, request):
        comercio = request.user.comercio
        comercio.nombre = self.cuerpo(s.OnboardingSerializer)["nombreComercio"]
        comercio.onboarding_pendiente = False
        comercio.save(update_fields=["nombre", "onboarding_pendiente"])
        return Response(a_me(request.user))


class MiComercio(Vista):
    @permite("DUENIO", "CONTADOR")
    def get(self, request):
        return Response(a_comercio(request.user.comercio))

    @permite("DUENIO")
    def patch(self, request):
        datos = self.cuerpo(s.ComercioPatchSerializer)
        comercio = request.user.comercio
        columnas = {"nombre": "nombre", "cuit": "cuit", "ivaDefault": "iva_default"}
        for campo, valor in datos.items():
            setattr(comercio, columnas[campo], valor)
        comercio.save(update_fields=[columnas[c] for c in datos])
        return Response(a_comercio(comercio))


class Usuarios(Vista):
    @permite("DUENIO")
    def get(self, request):
        return Response([a_usuario(u) for u in Usuario.objects.order_by("creado_en")])

    @permite("DUENIO")
    def post(self, request):
        """Invitación por email (CP-11.3)."""
        datos = self.cuerpo(s.InvitacionSerializer)
        quien = tenant.requerido()
        _verificar_lugar(quien.plan, Usuario.objects.count(), "invitar")
        try:
            with transaction.atomic():
                usuario = Usuario.objects.create(comercio_id=quien.comercio_id, **datos)
        except IntegrityError as exc:
            raise errores.conflicto(
                "Ese email ya está en uso en InventarioSmart.", {"email": datos["email"]}
            ) from exc
        return Response(a_usuario(usuario), status=201)


def _verificar_lugar(plan, ocupados, accion):
    limite = planes.LIMITES[plan]["usuarios"]
    if limite is not None and ocupados >= limite:
        raise errores.plan_requerido(
            "PRO",
            f"El plan {plan} admite {limite} usuario. Pasá al plan PRO para {accion} a tu equipo.",
        )


class UsuarioDetalle(Vista):
    @permite("DUENIO")
    def patch(self, request, id):
        """Cambio de rol o de estado (CP-11.3c), sin dejar al comercio sin dueño (CP-11.3d)."""
        datos = self.cuerpo(s.UsuarioPatchSerializer)
        # Con las filas de los dueños bloqueadas, dos cambios a la vez no dejan cero.
        duenios = set(
            Usuario.objects.select_for_update()
            .filter(rol="DUENIO", activo=True)
            .order_by("id")
            .values_list("id", flat=True)
        )
        usuario = Usuario.objects.filter(id=self.kwargs["id"]).first()
        if usuario is None:
            raise errores.no_encontrado("No encontramos ese usuario en tu comercio.")

        # Reactivar ocupa un lugar del plan, igual que invitar (CP-11.7c).
        if datos.get("activo") and not usuario.activo:
            activos = Usuario.objects.filter(activo=True).count()
            _verificar_lugar(tenant.requerido().plan, activos, "reactivar")

        deja_de_ser_duenio = datos.get("rol", "DUENIO") != "DUENIO" or datos.get("activo") is False
        if deja_de_ser_duenio and duenios == {usuario.id}:
            raise errores.validacion(
                "El comercio necesita al menos un dueño activo.",
                {"_": "Asigná el rol DUENIO a otra persona antes de cambiar este usuario."},
            )
        for campo, valor in datos.items():
            setattr(usuario, campo, valor)
        usuario.save(update_fields=list(datos))
        return Response(a_usuario(usuario))


def _uso():
    return {
        "productos": Producto.objects.filter(activo=True).count(),
        "usuarios": Usuario.objects.filter(activo=True).count(),
    }


def _detalle(comercio, uso):
    plan = comercio.plan
    return {
        "plan": plan,
        "limites": planes.LIMITES[plan],
        "uso": uso,
        "funcionalidades": planes.funcionalidades_de(plan),
        "precios": planes.PRECIOS,
        "pruebaDias": planes.PRUEBA_DIAS if pagos.con_prueba(comercio) else 0,
        "pagosDisponibles": pagos.disponible(),
        "suscripcionActiva": bool(comercio.suscripcion_id),
        # Canceló: el plan sigue hasta acá y después pasa a FREE.
        "vence": iso(comercio.plan_vence) if comercio.plan_vence else None,
    }


class MiPlan(Vista):
    def get(self, request):
        return Response(_detalle(request.user.comercio, _uso()))


class PagarPlan(Vista):
    """Lleva al dueño a Mercado Pago a suscribirse; el plan cambia cuando llega el aviso."""

    @permite("DUENIO")
    def post(self, request):
        nuevo = self.cuerpo(s.PagoPlanSerializer)["plan"]
        if not pagos.disponible():
            raise errores.servicio_no_disponible("Los pagos todavía no están habilitados.")
        comercio = request.user.comercio
        if comercio.plan == nuevo and comercio.suscripcion_id:
            raise errores.conflicto(
                f"Ya pagás el plan {planes.NOMBRE[nuevo]}.", {"motivo": "MISMO_PLAN", "excesos": []}
            )
        return Response({"url": pagos.crear(comercio, nuevo, request.user)})


class AvisoPago(VistaPublica):
    """Avisos de Mercado Pago sobre las suscripciones."""

    def post(self, request):
        pagos.recibir_aviso(request.query_params, request.headers, request.data)
        return Response()


class CambiarPlan(Vista):
    @permite("DUENIO")
    def post(self, request):
        nuevo = self.cuerpo(s.CambioPlanSerializer)["plan"]
        if nuevo != "FREE":
            raise errores.conflicto(
                f"El plan {planes.NOMBRE[nuevo]} se paga con Mercado Pago.",
                {"motivo": "REQUIERE_PAGO", "excesos": []},
            )
        quien = tenant.requerido()
        # El mismo bloqueo que usan las altas de productos: no entra uno entre el conteo y el cambio.
        comercio = Comercio.objects.select_for_update().get(id=quien.comercio_id)
        uso = _uso()
        rechazo = planes.rechazo_de_cambio(comercio.plan, nuevo, uso)
        if rechazo:
            mensaje, motivo, excesos = rechazo
            raise errores.conflicto(mensaje, {"motivo": motivo, "excesos": excesos})
        if comercio.suscripcion_id:
            # Deja de cobrarse; lo ya pagado se usa hasta el fin del período.
            comercio.plan_vence = pagos.cancelar(comercio.suscripcion_id)
            comercio.suscripcion_id = None
            comercio.save(update_fields=["suscripcion_id", "plan_vence"])
            if comercio.plan_vence > ahora():
                return Response(_detalle(comercio, uso))
            comercio.plan_vence = None
        CambioPlan.objects.create(
            comercio=comercio,
            usuario_id=quien.usuario_id,
            plan_anterior=comercio.plan,
            plan_nuevo=nuevo,
        )
        comercio.plan = nuevo
        comercio.save(update_fields=["plan", "plan_vence"])
        return Response(_detalle(comercio, uso))


class HistorialPlan(Vista):
    @permite("DUENIO")
    def get(self, request):
        q = self.consulta(PaginaSerializer)
        filas, siguiente = por_fecha(
            CambioPlan.objects.select_related("usuario"), "creado_en", q.get("cursor"), q["limit"]
        )
        items = [
            {
                "id": f.id,
                "planAnterior": f.plan_anterior,
                "planNuevo": f.plan_nuevo,
                "usuario": {"id": f.usuario.id, "nombre": f.usuario.nombre},
                "creadoEn": iso(f.creado_en),
            }
            for f in filas
        ]
        return Response({"items": items, "siguienteCursor": siguiente})
