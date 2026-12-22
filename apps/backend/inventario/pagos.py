"""Cobro de los planes con Mercado Pago: una suscripción mensual con débito automático.

El dueño paga en Mercado Pago; el plan cambia cuando llega el aviso (webhook) y se confirma
consultando la suscripción a Mercado Pago, que es la fuente de verdad: el aviso sólo dice cuál mirar.
"""

import hashlib
import hmac
import logging

import requests
from django.conf import settings
from django.utils.dateparse import parse_datetime

from . import errores, planes, tenant
from .campos import ahora
from .models import CambioPlan, Comercio

log = logging.getLogger("inventario.pagos")


def disponible():
    return bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def _pedir(metodo, ruta, **opciones):
    try:
        r = requests.request(
            metodo,
            f"{settings.MERCADOPAGO_API_URL}{ruta}",
            headers={"Authorization": f"Bearer {settings.MERCADOPAGO_ACCESS_TOKEN}"},
            timeout=15,
            **opciones,
        )
    except requests.RequestException as exc:
        log.warning("Mercado Pago no responde: %s", exc)
        r = None
    if r is None or r.status_code >= 400:
        if r is not None:
            log.warning("Mercado Pago respondió %s: %s", r.status_code, r.text[:300])
        raise errores.servicio_no_disponible(
            "No pudimos comunicarnos con Mercado Pago. Probá de nuevo en unos minutos."
        )
    return r.json()


def con_prueba(comercio):
    """Los días gratis van una sola vez: si nunca tuvo un plan pago."""
    if comercio.suscripcion_id:
        return False
    return not CambioPlan.todos.filter(
        comercio_id=comercio.id, plan_nuevo__in=["PRO", "PREMIUM"]
    ).exists()


def crear(comercio, plan, usuario):
    """La suscripción pendiente; devuelve la dirección de Mercado Pago donde se paga."""
    recurrencia = {
        "frequency": 1,
        "frequency_type": "months",
        "transaction_amount": planes.PRECIOS[plan],
        "currency_id": "ARS",
    }
    if con_prueba(comercio):
        recurrencia["free_trial"] = {"frequency": planes.PRUEBA_DIAS, "frequency_type": "days"}
    suscripcion = _pedir(
        "POST",
        "/preapproval",
        json={
            "reason": f"InventarioSmart {planes.NOMBRE[plan]}",
            "external_reference": f"{comercio.id}:{plan}:{usuario.id}",
            "payer_email": usuario.email,
            "back_url": f"{settings.WEB_URL}/configuracion/plan?pago=1",
            "status": "pending",
            "auto_recurring": recurrencia,
        },
    )
    return suscripcion["init_point"]


def cancelar(suscripcion_id):
    """Cancela en Mercado Pago y devuelve hasta cuándo quedó pago el plan."""
    suscripcion = _pedir("PUT", f"/preapproval/{suscripcion_id}", json={"status": "cancelled"})
    return fin_del_periodo(suscripcion)


def fin_del_periodo(suscripcion):
    """Hasta cuándo está pago: el próximo cobro si ya se cobró alguno; si no (prueba), ahora."""
    cobros = (suscripcion.get("summarized") or {}).get("charged_quantity") or 0
    proximo = parse_datetime(suscripcion.get("next_payment_date") or "")
    if cobros and proximo and proximo > ahora():
        return proximo
    return ahora()


def firma_valida(cabeceras, dato_id):
    """x-signature de Mercado Pago: HMAC-SHA256 de "id:…;request-id:…;ts:…;" con la clave secreta."""
    secreto = settings.MERCADOPAGO_WEBHOOK_SECRET
    partes = dict(p.strip().split("=", 1) for p in cabeceras.get("x-signature", "").split(",") if "=" in p)
    ts, v1 = partes.get("ts"), partes.get("v1")
    if not (secreto and ts and v1 and dato_id):
        return False
    manifiesto = f"id:{str(dato_id).lower()};"
    if cabeceras.get("x-request-id"):
        manifiesto += f"request-id:{cabeceras['x-request-id']};"
    manifiesto += f"ts:{ts};"
    esperada = hmac.new(secreto.encode(), manifiesto.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, v1)


def recibir_aviso(consulta, cabeceras, cuerpo):
    tipo = consulta.get("type") or consulta.get("topic") or (cuerpo or {}).get("type")
    dato_id = consulta.get("data.id") or ((cuerpo or {}).get("data") or {}).get("id")
    if not firma_valida(cabeceras, dato_id):
        raise errores.no_autenticado("Firma inválida.")
    # Los cobros de cada mes también avisan, pero lo que cambia el plan es el estado de la suscripción.
    if tipo != "subscription_preapproval":
        return
    aplicar(_pedir("GET", f"/preapproval/{dato_id}"))


def aplicar(suscripcion):
    try:
        comercio_id, plan, usuario_id = suscripcion["external_reference"].split(":")
    except (KeyError, AttributeError, ValueError):
        log.warning("Suscripción %s sin referencia nuestra", suscripcion.get("id"))
        return
    if plan not in planes.PRECIOS:
        return
    estado = suscripcion.get("status")
    with tenant.como_sistema():
        comercio = Comercio.objects.select_for_update().filter(id=comercio_id).first()
        if comercio is None:
            return
        if estado == "authorized" and comercio.suscripcion_id != suscripcion["id"]:
            anterior = comercio.suscripcion_id
            if comercio.plan != plan:
                CambioPlan.todos.create(
                    comercio=comercio,
                    usuario_id=usuario_id,
                    plan_anterior=comercio.plan,
                    plan_nuevo=plan,
                )
            comercio.plan, comercio.suscripcion_id, comercio.plan_vence = plan, suscripcion["id"], None
            comercio.save(update_fields=["plan", "suscripcion_id", "plan_vence"])
            if anterior:
                # Cambió de plan: la suscripción vieja no se cobra más.
                try:
                    cancelar(anterior)
                except errores.ErrorApi:
                    log.error("No se pudo cancelar la suscripción %s: cancelala a mano", anterior)
        elif estado in ("cancelled", "paused") and comercio.suscripcion_id == suscripcion["id"]:
            comercio.suscripcion_id = None
            comercio.plan_vence = fin_del_periodo(suscripcion)
            comercio.save(update_fields=["suscripcion_id", "plan_vence"])
            vencer(comercio, usuario_id)


def vencer(comercio, usuario_id):
    """Pasa a FREE si terminó lo pagado. Va dentro de una transacción como sistema."""
    if comercio.plan_vence is None or comercio.plan_vence > ahora():
        return
    if comercio.plan != "FREE":
        CambioPlan.todos.create(
            comercio=comercio, usuario_id=usuario_id, plan_anterior=comercio.plan, plan_nuevo="FREE"
        )
    comercio.plan, comercio.plan_vence = "FREE", None
    comercio.save(update_fields=["plan", "plan_vence"])
