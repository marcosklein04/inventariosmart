"""Reporte semanal de rentabilidad (HU-09): se arma una vez por semana y se guarda tal como se envió."""

import json
import logging
from datetime import date, datetime
from decimal import Decimal

from django.db import connection, transaction

from .. import correo, errores, tenant, tiempo
from ..alertas import services as alertas
from ..analisis import rentabilidad
from ..api import iso
from ..calculo import con_coma, porcentaje, redondear, variacion
from ..campos import ahora
from ..formato import Json
from ..models import Comercio, Producto, ReporteSemanal, Usuario
from ..proveedores import costos
from ..tareas import por_comercio

log = logging.getLogger(__name__)
MAX_ITEMS = 5
# Margen bruto (% del precio neto) por debajo del cual un producto vendido es "margen bajo".
MARGEN_BAJO = 15
DIAS_ROTACION = 30
MESES = "ene feb mar abr may jun jul ago sept oct nov dic".split()


# --- Semanas ISO ("2026-W38"), de lunes a domingo en Buenos Aires ---------------------------------


def lunes_de(semana):
    """ValueError si la semana no existe."""
    return date.fromisocalendar(int(semana[:4]), int(semana[6:]), 1)


def semana_de(fecha):
    anio, numero, _ = fecha.isocalendar()
    return f"{anio}-W{numero:02d}"


def semana_actual():
    return semana_de(ahora().astimezone(tiempo.BUENOS_AIRES))


def semana_anterior(semana):
    return semana_de(lunes_de(semana) - tiempo.DIA)


def rango(semana):
    desde = datetime.combine(lunes_de(semana), datetime.min.time(), tiempo.BUENOS_AIRES)
    return desde, desde + 7 * tiempo.DIA


def etiqueta(semana):
    """ "14 sept al 20 sept"."""
    lunes = lunes_de(semana)
    return " al ".join(f"{d.day} {MESES[d.month - 1]}" for d in (lunes, lunes + 6 * tiempo.DIA))


# --- Contenido ------------------------------------------------------------------------------------


def _primeras(items, campo):
    """Las más importantes; el total suma todo lo detectado."""
    items = sorted(items, key=lambda i: -i[campo])
    return {"items": items[:MAX_ITEMS], "total": redondear(sum(i[campo] for i in items))}


def _oportunidades(desde, hasta):
    """Las tres reglas de ahorro sobre los productos activos (RN-01, RN-08)."""
    productos = list(
        Producto.objects.select_related("proveedor_principal").filter(activo=True)
    )
    precios = costos.vigentes()
    del_mes = rentabilidad.ventas_por_producto(hasta - DIAS_ROTACION * tiempo.DIA, hasta)
    de_la_semana = rentabilidad.ventas_por_producto(desde, hasta)
    comprar, parado, bajo = [], [], []
    for p in productos:
        base = {
            "producto": {"id": p.id, "codigo": p.codigo, "nombre": p.nombre},
            "costoActual": redondear(p.costo_reposicion),
        }
        principal = p.proveedor_principal
        vendidas = del_mes.get(p.id, (0, 0))[0]
        otros = [x for x in precios.get(p.id, []) if x.proveedor_id != p.proveedor_principal_id]
        mejor = min(otros, key=lambda x: x.costo_neto, default=None)
        if mejor and vendidas > 0 and mejor.costo_neto < p.costo_reposicion:
            comprar.append(
                {
                    **base,
                    "proveedorActual": principal and principal.nombre,
                    "proveedorSugerido": mejor.proveedor.nombre,
                    "proveedorSugeridoId": mejor.proveedor_id,
                    "costoSugerido": redondear(mejor.costo_neto),
                    "unidades30d": vendidas,
                    "ahorroEstimado": redondear((p.costo_reposicion - mejor.costo_neto) * vendidas),
                }
            )
        if p.stock_actual > 0 and vendidas == 0:
            parado.append(
                {
                    **base,
                    "stock": p.stock_actual,
                    "monto": redondear(p.stock_actual * p.costo_reposicion),
                }
            )
        unidades, importe = de_la_semana.get(p.id, (0, 0))
        sin_iva = 1 + p.alicuota_iva / 100
        neto = p.precio_venta / sin_iva
        margen = porcentaje(redondear(neto - p.costo_reposicion), neto)
        if unidades > 0 and margen is not None and margen < MARGEN_BAJO:
            bajo.append(
                {
                    **base,
                    "precioNeto": redondear(neto),
                    "margenBrutoPct": margen,
                    "unidadesSemana": unidades,
                    "monto": redondear(importe / sin_iva),
                }
            )
    return {
        "comprarMasBarato": _primeras(comprar, "ahorroEstimado"),
        "capitalInmovilizado": _primeras(parado, "monto"),
        "margenBajo": _primeras(bajo, "monto"),
    }


def armar(semana):
    desde, hasta = rango(semana)
    anterior = semana_anterior(semana)
    # El gasto por unidad es el del mes en que termina la semana (RN-02).
    mes = tiempo.a_mes(hasta - tiempo.DIA)
    resumen = rentabilidad.resumen_entre(desde, hasta, mes, por_unidad=True)
    desde_previo, hasta_previo = rango(anterior)
    previo = rentabilidad.resumen_entre(
        desde_previo, hasta_previo, tiempo.a_mes(hasta_previo - tiempo.DIA), por_unidad=True
    )
    unidades = resumen["unidadesVendidas"]
    por_unidad = None if resumen["motivo"] else redondear(resumen["gastos"] / unidades)
    criticas = alertas.por_urgencia(
        alertas.Alerta.objects.filter(estado="ACTIVA", severidad="CRITICA"), "producto__nombre"
    )
    return {
        "semana": semana,
        "desde": iso(desde),
        "hasta": iso(hasta),
        "mesGastos": mes,
        "resumen": {**resumen, "gastoPorUnidad": por_unidad},
        "semanaAnterior": {
            "semana": anterior,
            "ventasNetas": previo["ventasNetas"],
            "unidadesVendidas": previo["unidadesVendidas"],
            "variacionVentasPct": variacion(resumen["ventasNetas"], previo["ventasNetas"]),
        },
        "estrellas": [
            {"margenBrutoSemana" if c == "margenBrutoMes" else c: v for c, v in e.items()}
            for e in rentabilidad.top(desde, hasta, MAX_ITEMS)
        ],
        "oportunidades": _oportunidades(desde, hasta),
        "alertasCriticas": [
            {
                "producto": {
                    "id": a.producto_id,
                    "codigo": a.producto.codigo,
                    "nombre": a.producto.nombre,
                },
                "stock": a.stock,
                "diasCobertura": a.dias_cobertura,
                "cantidadSugerida": a.cantidad_sugerida,
            }
            for a in criticas[:10]
        ],
        "generadoEn": iso(ahora()),
    }


# --- Generación y envío ---------------------------------------------------------------------------


def generar(semana, enviar="una_vez"):
    """Crea o rehace el reporte de una semana. `enviar`: "siempre", "una_vez" (si todavía no se
    envió) o "nunca"."""
    comercio_id = tenant.requerido().comercio_id
    # Uno por comercio y semana, aunque la tarea programada y una consulta coincidan.
    with connection.cursor() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"rep:{comercio_id}"])
    desde, hasta = rango(semana)
    reporte, _ = ReporteSemanal.objects.update_or_create(
        comercio_id=comercio_id,
        semana=semana,
        defaults={
            "desde": desde,
            "hasta": hasta,
            # Se guarda como se ve en la API: montos e identificadores como texto.
            "contenido": json.loads(Json().render(armar(semana))),
            "generado_en": ahora(),
        },
    )
    if enviar == "siempre" or (enviar == "una_vez" and reporte.enviado_en is None):
        enviar_reporte(reporte)
    return reporte


def generar_si_falta(semana):
    if ReporteSemanal.objects.filter(semana=semana).exists():
        return None
    return generar(semana)


def generar_ultima_cerrada():
    """Al abrir la lista, por si la tarea programada no corrió."""
    comercio = Comercio.objects.get(id=tenant.requerido().comercio_id)
    if not comercio.reportes_activos:
        return
    try:
        with transaction.atomic():
            generar_si_falta(semana_anterior(semana_actual()))
    except Exception:
        log.warning("No se pudo generar el reporte de la última semana", exc_info=True)


def enviar_reporte(reporte):
    """A los dueños activos y a los correos extra; queda anotado el resultado."""
    comercio = Comercio.objects.get(id=reporte.comercio_id)
    duenios = Usuario.objects.filter(rol="DUENIO", activo=True).values_list("email", flat=True)
    para = list(dict.fromkeys([*duenios, *comercio.reportes_destinatarios]))
    correo.usar_cupo(comercio.id, len(para))
    if not para:
        reporte.motivo_no_envio = "SIN_DESTINATARIOS"
    elif not correo.configurado():
        reporte.motivo_no_envio = "SIN_PROVEEDOR"
    elif not correo.enviar(para, **_correo(reporte, comercio)):
        reporte.motivo_no_envio = "ENVIO_FALLIDO"
    else:
        reporte.enviado_en, reporte.destinatarios = ahora(), para
        reporte.motivo_no_envio = None
    reporte.save()


def _correo(reporte, comercio):
    c = reporte.contenido
    semana = etiqueta(reporte.semana)
    return correo.armar(
        "semanal",
        f"Tu semana en {comercio.nombre} · {semana}",
        id=reporte.id,
        comercio=comercio.nombre,
        rango=semana,
        variacion=_variacion(c["semanaAnterior"]["variacionVentasPct"]),
        hay_oportunidades=any(o["items"] for o in c["oportunidades"].values()),
        c=c,
    )


def _variacion(pct):
    if pct is None:
        return "sin semana anterior para comparar"
    pct = Decimal(pct)
    if pct == 0:
        return "igual que la semana anterior"
    flecha, sentido = ("▲", "más") if pct > 0 else ("▼", "menos")
    return f"{flecha} {con_coma(abs(pct))} % {sentido} que la semana anterior"


def correr(semana=None, **filtros):
    """La tarea de los lunes: el reporte de la semana recién cerrada de cada comercio."""
    semana = semana or semana_anterior(semana_actual())
    hechos, fallidos = por_comercio(
        lambda comercio: generar_si_falta(semana) is not None,
        plan__in=["PRO", "PREMIUM"],
        reportes_activos=True,
        **filtros,
    )
    return {
        "comercios": len(hechos) + fallidos,
        "generados": sum(hechos),
        "fallidos": fallidos,
    }


# --- Lo que devuelve la API -----------------------------------------------------------------------


def _comun(r):
    return {
        "id": r.id,
        "semana": r.semana,
        "desde": iso(r.desde),
        "hasta": iso(r.hasta),
        "enviadoEn": iso(r.enviado_en),
        "motivoNoEnvio": r.motivo_no_envio,
        "generadoEn": iso(r.generado_en),
    }


def a_reporte(r):
    return {**_comun(r), "contenido": r.contenido, "destinatarios": r.destinatarios}


def a_resumen(r):
    c = r.contenido
    campos = ("unidadesVendidas", "ventasNetas", "margenBruto", "margenBrutoPct")
    con_oportunidad = {
        i["producto"]["id"] for o in c["oportunidades"].values() for i in o["items"]
    }
    return {
        **_comun(r),
        **{campo: c["resumen"][campo] for campo in campos},
        "variacionVentasPct": c["semanaAnterior"]["variacionVentasPct"],
        "oportunidades": len(con_oportunidad),
    }


def obtener(id):
    reporte = ReporteSemanal.objects.filter(id=id).first()
    if reporte is None:
        raise errores.no_encontrado("No encontramos ese reporte en tu comercio.")
    return reporte
