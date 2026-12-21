"""Alertas predictivas de reposición (HU-06, RN-04). Se recalculan todos los días, al consultarlas si
el cálculo tiene más de una hora, y a pedido."""

from datetime import timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from django.db import connection, transaction
from django.db.models import Count, F, Q, Value
from django.db.models.functions import Coalesce

from .. import correo, errores, tenant
from ..api import iso
from ..campos import ahora
from ..models import Alerta, Comercio, Usuario
from ..movimientos.services import estado_stock

# Sin proveedor principal, el mismo plazo por defecto de un proveedor nuevo.
PLAZO_DEFAULT = 7
DIAS_POSPOSICION = 7
# Días de venta que cubre la cantidad sugerida, además del plazo de entrega.
DIAS_SUGERIDOS = 30
EDAD_MAXIMA = timedelta(hours=1)
SIN_COBERTURA = 999_999
ABIERTAS = ("ACTIVA", "POSPUESTA")
SEVERIDAD = {"PROXIMA": "Próxima al quiebre", "CRITICA": "Crítica"}


def evaluar(stock, unidades, plazo, seguridad, anticipacion):
    """RN-04 para un producto, con sus ventas de los últimos 30 días. `alerta` dice si hay que
    reponer: vende y su stock no pasa el umbral."""
    plazo = PLAZO_DEFAULT if plazo is None else plazo
    velocidad = (Decimal(max(unidades, 0)) / 30).quantize(Decimal("0.001"), ROUND_HALF_UP)

    def para(dias):
        return int((velocidad * dias).to_integral_value(ROUND_CEILING)) + seguridad

    punto, umbral = para(plazo), para(plazo + anticipacion)
    return {
        "alerta": velocidad > 0 and stock <= umbral,
        "severidad": "CRITICA" if stock <= punto else "PROXIMA",
        "stock": stock,
        "velocidad_diaria": velocidad,
        "dias_cobertura": max(0, int(stock / velocidad)) if velocidad else None,
        "punto_reposicion": punto,
        "umbral": umbral,
        "lead_time_dias": plazo,
        "dias_anticipacion": anticipacion,
        "cantidad_sugerida": max(0, para(plazo + DIAS_SUGERIDOS) - stock) if velocidad else 0,
    }


def recalcular(solo_si_vencido=False):
    """Pone al día las alertas del comercio. None si el cálculo todavía sirve (CP-06.2e)."""
    comercio_id = tenant.requerido().comercio_id
    # De a uno por comercio: el segundo espera y encuentra el cálculo recién hecho.
    with connection.cursor() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [str(comercio_id)])
    comercio = Comercio.objects.get(id=comercio_id)
    momento = ahora()
    ultimo = comercio.alertas_calculadas_en
    if solo_si_vencido and ultimo and momento - ultimo <= EDAD_MAXIMA:
        return None

    nuevas, siguen, cierran = [], [], []
    for f in _productos(comercio_id, momento):
        e = evaluar(f["stock"], f["unidades"], f["plazo"], f["seguridad"], f["anticipacion"])
        hay = e.pop("alerta")
        if f["alerta_id"]:
            vencida = f["pospuesta_hasta"] is not None and f["pospuesta_hasta"] <= momento
            estado = f["estado"] if hay and not vencida else "ACTIVA" if hay else "RESUELTA"
            abierta = Alerta(
                id=f["alerta_id"],
                **e,
                estado=estado,
                pospuesta_hasta=f["pospuesta_hasta"] if estado == "POSPUESTA" else None,
                resuelta_en=None if hay else momento,
                actualizada_en=momento,
            )
            (siguen if hay else cierran).append(abierta)
        elif hay and not _ya_pedida(f, momento):
            nuevas.append(
                Alerta(
                    comercio_id=comercio_id,
                    producto_id=f["id"],
                    **e,
                    generada_en=momento,
                    actualizada_en=momento,
                )
            )
    Alerta.objects.bulk_create(nuevas, batch_size=2000)
    _actualizar(siguen + cierran)
    # Un producto dado de baja cierra su alerta abierta.
    de_baja = Alerta.objects.filter(producto__activo=False, estado__in=ABIERTAS).update(
        estado="RESUELTA", resuelta_en=momento, actualizada_en=momento
    )
    comercio.alertas_calculadas_en = momento
    comercio.save(update_fields=["alertas_calculadas_en"])
    _notificar(comercio, [a.id for a in nuevas])
    return {
        "creadas": len(nuevas),
        "actualizadas": len(siguen),
        "resueltas": len(cierran) + de_baja,
        "calculadasEn": iso(momento),
    }


def _ya_pedida(f, momento):
    """Una alerta atendida ya se pidió: no se repite hasta que entre mercadería o venza el plazo de
    entrega (CP-06.5, CP-06.5c, CP-06.5f)."""
    atendida, ingreso = f["atendida_en"], f["ultimo_ingreso"]
    if atendida is None or (ingreso is not None and ingreso > atendida):
        return False
    plazo = PLAZO_DEFAULT if f["plazo"] is None else f["plazo"]
    return momento - atendida < timedelta(days=plazo)


def _productos(comercio_id, momento):
    """Cada producto activo con lo que RN-04 necesita, en una pasada (CP-06.7). MATERIALIZED evita
    que, con estadísticas viejas, el planificador repita la suma por producto."""
    with connection.cursor() as c:
        c.execute(
            """
            WITH mov AS MATERIALIZED (
              SELECT producto_id,
                     sum(cantidad) FILTER (WHERE tipo = 'VENTA' AND anulado_por_id IS NULL
                       AND fecha >= %(momento)s - interval '30 days') AS unidades,
                     max(creado_en) FILTER (WHERE tipo = 'INGRESO' AND anulado_por_id IS NULL)
                       AS ultimo_ingreso
              FROM movimiento WHERE comercio_id = %(comercio)s GROUP BY producto_id
            ), abiertas AS MATERIALIZED (
              SELECT producto_id, id, estado, pospuesta_hasta FROM alerta
              WHERE comercio_id = %(comercio)s AND estado IN ('ACTIVA', 'POSPUESTA')
            ), atendidas AS MATERIALIZED (
              SELECT producto_id, max(atendida_en) AS atendida_en FROM alerta
              WHERE comercio_id = %(comercio)s AND estado = 'ATENDIDA' GROUP BY producto_id
            )
            SELECT p.id, p.stock_actual AS stock, p.stock_seguridad AS seguridad,
                   p.dias_anticipacion_alerta AS anticipacion, pr.lead_time_dias AS plazo,
                   coalesce(mov.unidades, 0)::int AS unidades, mov.ultimo_ingreso,
                   abiertas.id AS alerta_id, abiertas.estado::text AS estado,
                   abiertas.pospuesta_hasta, atendidas.atendida_en
            FROM producto p
            LEFT JOIN proveedor pr ON pr.id = p.proveedor_principal_id
            LEFT JOIN mov ON mov.producto_id = p.id
            LEFT JOIN abiertas ON abiertas.producto_id = p.id
            LEFT JOIN atendidas ON atendidas.producto_id = p.id
            WHERE p.comercio_id = %(comercio)s AND p.activo
            """,
            {"comercio": comercio_id, "momento": momento},
        )
        campos = [d.name for d in c.description]
        return [dict(zip(campos, fila, strict=True)) for fila in c.fetchall()]


def _actualizar(alertas):
    """Una sola sentencia para todas: `bulk_update` es mucho más lento con miles de productos."""
    if not alertas:
        return
    columnas = {
        "severidad": "severidad_alerta",
        "stock": "int",
        "velocidad_diaria": "numeric",
        "dias_cobertura": "int",
        "punto_reposicion": "int",
        "umbral": "int",
        "lead_time_dias": "int",
        "dias_anticipacion": "int",
        "cantidad_sugerida": "int",
        "estado": "estado_alerta",
        "pospuesta_hasta": "timestamptz",
        "resuelta_en": "timestamptz",
        "actualizada_en": "timestamptz",
    }
    with connection.cursor() as c:
        c.execute(
            f"""
            UPDATE alerta a SET {", ".join(f"{col} = v.{col}" for col in columnas)}
            FROM unnest(%s::uuid[], {", ".join(f"%s::{tipo}[]" for tipo in columnas.values())})
              AS v(id, {", ".join(columnas)})
            WHERE a.id = v.id AND a.comercio_id = %s
            """,
            [
                [a.id for a in alertas],
                *([getattr(a, col) for a in alertas] for col in columnas),
                tenant.requerido().comercio_id,
            ],
        )


def _notificar(comercio, ids):
    """Un correo a los dueños con las alertas nuevas (CP-06.3b). Sale al confirmarse la
    transacción; si el proveedor falla, la alerta igual se ve en la app (CP-06.3c)."""
    duenios = list(
        Usuario.objects.filter(rol="DUENIO", activo=True).values_list("email", flat=True)
    )
    if not ids or not duenios:
        return
    Alerta.objects.filter(id__in=ids).update(notificada_en=ahora())
    alertas = [
        {
            "codigo": a.producto.codigo,
            "nombre": a.producto.nombre,
            "stock": a.stock,
            "cobertura": _cobertura(a.dias_cobertura),
            "sugerido": a.cantidad_sugerida,
            "severidad": SEVERIDAD[a.severidad],
        }
        for a in _por_urgencia(Alerta.objects.filter(id__in=ids), "producto__nombre")
    ]
    cuantos = "1 producto" if len(ids) == 1 else f"{len(ids)} productos"
    armado = correo.armar(
        "alertas",
        f"InventarioSmart · {cuantos} para reponer en {comercio.nombre}",
        comercio=comercio.nombre,
        alertas=alertas,
    )
    transaction.on_commit(lambda: correo.enviar(duenios, **armado))


def _cobertura(dias):
    if dias is None:
        return "sin ventas recientes"
    if dias == 0:
        return "se agota hoy"
    return "1 día" if dias == 1 else f"{dias} días"


def _por_urgencia(consulta, desempate="id"):
    return (
        consulta.select_related("producto__proveedor_principal")
        .annotate(cobertura=Coalesce(F("dias_cobertura"), Value(SIN_COBERTURA)))
        .order_by("cobertura", desempate)
    )


def a_alerta(a):
    p, proveedor = a.producto, a.producto.proveedor_principal
    return {
        "id": a.id,
        "producto": {
            "id": p.id,
            "codigo": p.codigo,
            "nombre": p.nombre,
            "stockActual": p.stock_actual,
            "stockSeguridad": p.stock_seguridad,
            "estadoStock": estado_stock(p.stock_actual, p.stock_seguridad),
        },
        "proveedor": proveedor
        and {
            "id": proveedor.id,
            "nombre": proveedor.nombre,
            "leadTimeDias": proveedor.lead_time_dias,
        },
        "estado": a.estado,
        "severidad": a.severidad,
        "stock": a.stock,
        "velocidadDiaria": a.velocidad_diaria,
        "diasCobertura": a.dias_cobertura,
        "puntoReposicion": a.punto_reposicion,
        "umbral": a.umbral,
        "leadTimeDias": a.lead_time_dias,
        "diasAnticipacion": a.dias_anticipacion,
        "cantidadSugerida": a.cantidad_sugerida,
        "generadaEn": iso(a.generada_en),
        "actualizadaEn": iso(a.actualizada_en),
        "pospuestaHasta": iso(a.pospuesta_hasta),
        "atendidaEn": iso(a.atendida_en),
        "resueltaEn": iso(a.resuelta_en),
        "notificadaEn": iso(a.notificada_en),
        "ordenCompraId": a.orden_compra_id,
    }


def listar(estado="ACTIVA"):
    """Las más urgentes primero (CP-06.3)."""
    recalcular(solo_si_vencido=True)
    consulta = Alerta.objects.all()
    return _por_urgencia(consulta if estado == "TODAS" else consulta.filter(estado=estado))


def obtener(id):
    alerta = _por_urgencia(Alerta.objects.filter(id=id)).first()
    if alerta is None:
        raise errores.no_encontrado("No encontramos esa alerta en tu comercio.")
    return alerta


def contar():
    activa = Q(estado="ACTIVA")
    return Alerta.objects.aggregate(
        activas=Count("id", filter=activa),
        criticas=Count("id", filter=activa & Q(severidad="CRITICA")),
        pospuestas=Count("id", filter=Q(estado="POSPUESTA")),
    )


def resumen():
    """Los contadores del menú (CP-06.3)."""
    recalcular(solo_si_vencido=True)
    comercio = Comercio.objects.get(id=tenant.requerido().comercio_id)
    return {**contar(), "calculadasEn": iso(comercio.alertas_calculadas_en)}


def para_panel(cantidad):
    """El bloque del panel (CP-04.1e)."""
    items = listar()[:cantidad]
    conteo = contar()
    return {
        "total": conteo["activas"],
        "criticas": conteo["criticas"],
        "items": [
            {
                "id": a.id,
                "producto": {
                    "id": a.producto_id,
                    "codigo": a.producto.codigo,
                    "nombre": a.producto.nombre,
                },
                "severidad": a.severidad,
                "stock": a.stock,
                "diasCobertura": a.dias_cobertura,
                "cantidadSugerida": a.cantidad_sugerida,
            }
            for a in items
        ],
    }


def accionar(id, accion):
    """Atender o posponer una alerta abierta (CP-06.5, CP-06.5b, CP-06.5d)."""
    alerta = obtener(id)
    if alerta.estado not in ABIERTAS:
        raise errores.conflicto(
            "La alerta ya está cerrada: sólo se atienden o posponen alertas abiertas.",
            {"estado": alerta.estado},
        )
    momento = ahora()
    alerta.actualizada_en = momento
    if accion == "ATENDER":
        alerta.estado, alerta.atendida_en, alerta.pospuesta_hasta = "ATENDIDA", momento, None
    else:
        alerta.estado = "POSPUESTA"
        alerta.pospuesta_hasta = momento + timedelta(days=DIAS_POSPOSICION)
    alerta.save(update_fields=["estado", "atendida_en", "pospuesta_hasta", "actualizada_en"])
    return alerta
