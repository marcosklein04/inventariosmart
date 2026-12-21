"""Consultas que el asistente puede pedir (HU-08). Cada una usa los mismos servicios que las pantallas
y corre dentro del comercio del pedido: el modelo nunca indica el comercio (RNF-10)."""

import calendar
import logging
from datetime import datetime, time

from django.db import transaction
from rest_framework import serializers

from .. import errores, tiempo
from ..alertas import services as alertas
from ..analisis import comparador, inflacion, quiebres, rentabilidad, stock_parado
from ..api import iso
from ..calculo import alfabetico, redondear
from ..cursor import por_nombre
from ..formato import Json
from ..gastos import services as gastos
from ..indicadores import services as indicadores
from ..models import Producto, Proveedor
from ..movimientos.services import estado_stock
from ..ordenes import services as ordenes
from ..productos import services as productos
from ..proveedores import whatsapp
from ..validadores import Mes, Uuid, sin_repetidos

log = logging.getLogger(__name__)
MAX_FILAS = 10

# { nombre: (nombre para el usuario, serializer de la entrada, función) }
HERRAMIENTAS = {}
# Lo que recibe el modelo; siempre en el mismo orden, para que se pueda cachear.
DEFINICIONES = []


class SinDatos(serializers.Serializer):
    pass


def herramienta(nombre, visible, descripcion, entrada=SinDatos):
    def registrar(funcion):
        HERRAMIENTAS[nombre] = (visible, entrada, funcion)
        DEFINICIONES.append(
            {"name": nombre, "description": descripcion, "input_schema": _esquema(entrada())}
        )
        return funcion

    return registrar


def _esquema(serializer):
    campos = serializer.fields
    return {
        "type": "object",
        "properties": {nombre: _esquema_campo(campo) for nombre, campo in campos.items()},
        "required": [nombre for nombre, campo in campos.items() if campo.required],
        "additionalProperties": False,
    }


def _esquema_campo(campo):
    if isinstance(campo, serializers.ListSerializer):
        esquema = {"type": "array", "minItems": 1, "maxItems": campo.max_length}
        esquema["items"] = _esquema(campo.child)
    elif isinstance(campo, serializers.ChoiceField):
        esquema = {"enum": list(campo.choices)}
    elif isinstance(campo, serializers.IntegerField):
        esquema = {"type": "integer", "minimum": campo.min_value, "maximum": campo.max_value}
    else:
        esquema = {"type": "string"}
    if campo.help_text:
        esquema["description"] = campo.help_text
    return esquema


def ejecutar(nombre, entrada, usuario):
    """(contenido para el modelo, hubo error, acción). Nunca lanza: un error vuelve al modelo como
    resultado, para que lo explique."""
    if nombre not in HERRAMIENTAS:
        return _fallo(f'No existe la consulta "{nombre}".')
    _, serializer, funcion = HERRAMIENTAS[nombre]
    s = serializer(data=entrada)
    if not s.is_valid():
        detalle = "; ".join(f"{c}: {m}" for c, m in errores.por_campo(s.errors).items())
        return _fallo(f"Los datos de la consulta no son válidos. {detalle}")
    try:
        with transaction.atomic():
            resultado = funcion(s.validated_data, usuario)
    except errores.ErrorApi as exc:
        return _fallo(exc.message)
    except Exception:
        log.exception("Falló una consulta del asistente: %s", nombre)
        return _fallo("No se pudo completar la consulta por un error del sistema.")
    accion = resultado.pop("accion", None)
    return _json(resultado), False, accion


def _json(datos):
    return Json().render(datos).decode()


def _fallo(mensaje):
    return _json({"error": mensaje}), True, None


# --- Entradas -------------------------------------------------------------------------------------


def _dia(ayuda):
    return serializers.DateField(
        input_formats=["%Y-%m-%d"],
        help_text=f"{ayuda} día del período, inclusive (AAAA-MM-DD, día de Buenos Aires).",
    )


def _texto(ayuda):
    return serializers.CharField(
        max_length=120, required=False, allow_blank=True, help_text=ayuda
    )


class Rango(serializers.Serializer):
    desde = _dia("Primer")
    hasta = _dia("Último")

    def validate(self, datos):
        if datos["desde"] > datos["hasta"]:
            raise serializers.ValidationError(
                {"desde": "El primer día no puede ser posterior al último."}
            )
        if (datos["hasta"] - datos["desde"]).days >= 366:
            raise serializers.ValidationError({"hasta": "El período no puede superar un año."})
        return datos


class Ranking(Rango):
    cantidad = serializers.IntegerField(
        min_value=1,
        max_value=MAX_FILAS,
        default=5,
        help_text="Cuántos productos traer, de 1 a 10. Sin indicarlo, 5.",
    )


class RankingVentas(Ranking):
    criterio = serializers.ChoiceField(
        ["UNIDADES", "FACTURACION"],
        default="UNIDADES",
        help_text="UNIDADES (lo que más se vendió, por cantidad) o FACTURACION (lo que más pesos "
        "facturó, sin IVA). Si no está claro, UNIDADES.",
    )


class BuscarProductos(serializers.Serializer):
    q = _texto("Parte del código o del nombre.")
    estado = serializers.ChoiceField(
        ["OK", "BAJO", "SIN_STOCK"],
        required=False,
        help_text="Filtra por estado de stock: OK, BAJO (en o bajo el stock de seguridad) o "
        "SIN_STOCK.",
    )


class Quiebres(serializers.Serializer):
    dias = serializers.ChoiceField(
        quiebres.PERIODOS, default=30, help_text="Período en días. Sin indicarlo, los últimos 30."
    )


class StockParado(serializers.Serializer):
    dias = serializers.ChoiceField(
        stock_parado.PERIODOS, default=90, help_text="Días sin ventas. Sin indicarlo, 90."
    )


class Gastos(serializers.Serializer):
    mes = Mes(help_text="Mes en formato AAAA-MM.")


class Meses(serializers.Serializer):
    desde = Mes(
        required=False, help_text="Primer mes (AAAA-MM). Sin indicarlo, los últimos 6 meses."
    )
    hasta = Mes(required=False, help_text="Último mes (AAAA-MM).")


class BuscarProveedores(serializers.Serializer):
    q = _texto("Parte del nombre del proveedor.")


class CompararProveedores(serializers.Serializer):
    productoId = Uuid(help_text="Identificador del producto, obtenido con buscar_productos.")


class ItemOrden(serializers.Serializer):
    productoId = Uuid(help_text="Identificador del producto.")
    cantidad = serializers.IntegerField(
        min_value=1, max_value=100_000, help_text="Unidades a pedir."
    )


class Orden(serializers.Serializer):
    proveedorId = Uuid(help_text="Identificador del proveedor, obtenido con buscar_proveedores.")
    items = ItemOrden(many=True, allow_empty=False, max_length=50)
    notas = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        help_text="Aclaraciones para el proveedor.",
    )

    def validate_items(self, items):
        return sin_repetidos(items, "Hay productos repetidos.")


def _instantes(datos):
    desde, hasta = (
        datetime.combine(datos[c], time.min, tiempo.BUENOS_AIRES) for c in ("desde", "hasta")
    )
    return desde, hasta + tiempo.DIA


def _es_mes_completo(desde, hasta):
    ultimo = calendar.monthrange(desde.year, desde.month)[1]
    return desde.day == 1 and hasta == desde.replace(day=ultimo)


def _producto(p):
    return {"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"]}


# --- Consultas ------------------------------------------------------------------------------------


@herramienta(
    "resumen_rentabilidad",
    "Rentabilidad del período",
    "Resumen de rentabilidad del comercio entre dos fechas: unidades vendidas, ventas "
    "netas, costo de lo vendido, margen bruto, gastos y margen neto. Todos los montos son "
    "netos de IVA.",
    Rango,
)
def _resumen(datos, _):
    desde, hasta = datos["desde"], datos["hasta"]
    completo = _es_mes_completo(desde, hasta)
    resumen = rentabilidad.resumen_entre(
        *_instantes(datos), tiempo.a_mes(hasta), por_unidad=not completo
    )
    return {
        "desde": desde,
        "hasta": hasta,
        **resumen,
        "aclaracion": "Los gastos son el total del mes."
        if completo
        else "Los gastos se prorratean por unidad vendida en el período (RN-02).",
    }

@herramienta(
    "productos_mas_rentables",
    "Productos más rentables",
    "Productos con ventas entre dos fechas, ordenados por la ganancia (margen bruto "
    "total) que dejaron, no por unidades. Sirve para saber cuál fue el producto más "
    "rentable de un período.",
    Ranking,
)
def _mas_rentables(datos, _):
    return {
        "desde": datos["desde"],
        "hasta": datos["hasta"],
        "productos": [
            {
                **_producto(t["producto"]),
                "unidadesVendidas": t["unidadesVendidas"],
                "margenBrutoPorUnidad": t["margenBruto"],
                "margenBrutoPct": t["margenBrutoPct"],
                "margenBrutoTotal": t["margenBrutoMes"],
            }
            for t in rentabilidad.top(*_instantes(datos), datos["cantidad"])
        ],
    }

@herramienta(
    "productos_mas_vendidos",
    "Productos más vendidos",
    "Productos más vendidos entre dos fechas, ordenados por unidades vendidas o por "
    "facturación neta de IVA (con la alícuota actual de cada producto), no por ganancia. "
    "Trae unidades, facturación, participación en el total de unidades y participación en "
    "el total de facturación de cada producto, y los totales del período. Incluye "
    "productos dados de baja que se vendieron en el período.",
    RankingVentas,
)
def _mas_vendidos(datos, _):
    vendido = rentabilidad.ventas_por_producto(*_instantes(datos))
    filas = [
        (p, vendido[p.id][0], redondear(vendido[p.id][1] / (1 + p.alicuota_iva / 100)))
        for p in Producto.objects.filter(id__in=vendido)
    ]
    # Los totales y las participaciones son sobre todo lo vendido, antes de recortar.
    unidades, neto = sum(f[1] for f in filas), sum(f[2] for f in filas)
    primero, segundo = (1, 2) if datos["criterio"] == "UNIDADES" else (2, 1)
    filas.sort(key=lambda f: (-f[primero], -f[segundo], alfabetico(f[0].nombre)))

    def parte(n, total):
        return float(redondear(n * 100 / total, 1)) if total > 0 else 0

    return {
        "desde": datos["desde"],
        "hasta": datos["hasta"],
        "criterio": datos["criterio"],
        "totalUnidades": unidades,
        "totalFacturacionNeta": redondear(neto),
        "productos": [
            {
                "id": p.id,
                "codigo": p.codigo,
                "nombre": p.nombre,
                "dadoDeBaja": not p.activo,
                "unidadesVendidas": n,
                "facturacionNeta": importe,
                "participacionUnidadesPct": parte(n, unidades),
                "participacionFacturacionPct": parte(importe, neto),
            }
            for p, n, importe in filas[: datos["cantidad"]]
        ],
    }

@herramienta(
    "buscar_productos",
    "Productos",
    "Busca productos activos por código o nombre, o por estado de stock. Devuelve precio "
    "de venta (con IVA), costo de reposición (sin IVA), stock y proveedor principal. Trae "
    "como máximo 10.",
    BuscarProductos,
)
def _buscar_productos(datos, _):
    filas, siguiente = por_nombre(
        productos.filtrar({"activo": "true", **datos}), None, MAX_FILAS
    )
    return {
        "productos": [
            {
                "id": p.id,
                "codigo": p.codigo,
                "nombre": p.nombre,
                "categoria": p.categoria,
                "precioVentaConIva": redondear(p.precio_venta),
                "costoReposicionSinIva": redondear(p.costo_reposicion),
                "stockActual": p.stock_actual,
                "stockSeguridad": p.stock_seguridad,
                "estadoStock": estado_stock(p.stock_actual, p.stock_seguridad),
                "proveedorPrincipal": p.proveedor_principal and p.proveedor_principal.nombre,
            }
            for p in filas
        ],
        "hayMas": siguiente is not None,
    }

@herramienta(
    "alertas_de_reposicion",
    "Alertas de reposición",
    "Alertas de reposición activas: productos que hay que reponer, con su stock, días de "
    "cobertura, cantidad sugerida y proveedor.",
)
def _alertas(datos, _):
    resumen = alertas.resumen()
    return {
        **resumen,
        "alertas": [
            {
                "productoId": a.producto_id,
                "codigo": a.producto.codigo,
                "nombre": a.producto.nombre,
                "severidad": a.severidad,
                "stock": a.stock,
                "diasCobertura": a.dias_cobertura,
                "puntoReposicion": a.punto_reposicion,
                "cantidadSugerida": a.cantidad_sugerida,
                "proveedorId": a.producto.proveedor_principal_id,
                "proveedor": a.producto.proveedor_principal
                and a.producto.proveedor_principal.nombre,
            }
            for a in alertas.listar()[:MAX_FILAS]
        ],
        "hayMas": resumen["activas"] > MAX_FILAS,
    }

@herramienta(
    "perdidas_por_falta_de_stock",
    "Pérdidas por falta de stock",
    "Lo que el comercio dejó de vender y de ganar por quedarse sin stock en el período "
    "(estimación con la demanda de los días con stock). Trae los totales y hasta 10 "
    "productos por ganancia perdida, con días sin stock y si siguen sin stock. No es para "
    "productos que no se venden.",
    Quiebres,
)
def _perdidas(datos, _):
    return _de_periodo(
        quiebres.calcular(datos["dias"]),
        datos["dias"],
        aclaracion="La ganancia y la venta perdidas son estimaciones con lo que vendía cada "
        "producto en los días con stock de los últimos 90 días. Los productos con motivo "
        "SIN_HISTORIAL no tienen cifra.",
    )

@herramienta(
    "stock_parado",
    "Stock parado",
    "Productos con stock que no se vendieron en el período y la plata inmovilizada en "
    "ellos (stock × costo vigente, sin IVA). Trae los totales y hasta 10 productos por "
    "capital parado, con la última venta. Sirve para \"qué no se vende\" o \"plata parada\". "
    "No es para faltantes.",
    StockParado,
)
def _parado(datos, _):
    return _de_periodo(stock_parado.calcular(datos["dias"]), datos["dias"])


RENOMBRADOS = {"enCurso": "sigueSinStock"}


def _de_periodo(calculo, dias, **extra):
    """Los mismos números que la pantalla, con las primeras filas."""
    items = calculo["items"]
    return {
        "dias": dias,
        "desde": iso(calculo["desde"]),
        "hasta": iso(calculo["hasta"]),
        **extra,
        "totales": calculo["totales"],
        "productos": [
            {
                **_producto(i["producto"]),
                # Para el modelo, un nombre que se entienda sin contexto.
                **{RENOMBRADOS.get(c, c): v for c, v in i.items() if c != "producto"},
            }
            for i in items[:MAX_FILAS]
        ],
        "hayMas": len(items) > MAX_FILAS,
    }

@herramienta(
    "gastos_del_periodo",
    "Gastos",
    "Gastos operativos de un mes: fijos, variables, total y gasto por unidad vendida.",
    Gastos,
)
def _gastos(datos, _):
    return gastos.resumen(datos["mes"])

@herramienta(
    "precios_frente_a_inflacion",
    "Precios e inflación",
    "Compara la variación de los precios y costos del comercio con el índice de precios "
    "del INDEC, e indica qué productos quedaron atrasados.",
    Meses,
)
def _inflacion(datos, _):
    c = inflacion.comparar(**datos)
    campos = (
        "precioInicial",
        "precioFinal",
        "variacionPrecio",
        "variacionCosto",
        "variacionReal",
        "estado",
        "precioSugeridoInflacion",
    )
    return {
        "desde": c["desde"],
        "hasta": c["hasta"],
        "recortadoAlUltimoMesConIpc": c["recortado"],
        "variaciones": c["variaciones"],
        "brechas": c["brechas"],
        "motivo": c["motivo"],
        "productosAtrasados": sum(p["estado"] == "ATRASADO" for p in c["productos"]),
        "productos": [
            {**_producto(p["producto"]), **{campo: p[campo] for campo in campos}}
            for p in c["productos"][:MAX_FILAS]
        ],
    }

@herramienta(
    "indicadores_economicos",
    "Indicadores oficiales",
    "Últimos indicadores oficiales: inflación mensual e interanual y dólar minorista.",
)
def _indicadores(datos, _):
    return indicadores.obtener()

@herramienta(
    "buscar_proveedores",
    "Proveedores",
    "Busca proveedores activos por nombre. Devuelve plazo de entrega, confiabilidad y si "
    "pueden recibir órdenes.",
    BuscarProveedores,
)
def _buscar_proveedores(datos, _):
    consulta = Proveedor.objects.filter(activo=True, nombre__icontains=datos.get("q", ""))
    filas, siguiente = por_nombre(consulta, None, MAX_FILAS)
    return {
        # Sin correo, teléfono ni CUIT: el asistente no los necesita para responder.
        "proveedores": [
            {
                "id": p.id,
                "nombre": p.nombre,
                "plazoEntregaDias": p.lead_time_dias,
                "confiabilidad": p.confiabilidad,
                "puedeRecibirOrdenes": whatsapp.canal_de(p) is not None,
            }
            for p in filas
        ],
        "hayMas": siguiente is not None,
    }

@herramienta(
    "comparar_proveedores",
    "Comparador de proveedores",
    "Compara a los proveedores que venden un producto: costo, plazo, confiabilidad, "
    "puntaje y cuál se recomienda.",
    CompararProveedores,
)
def _comparar(datos, _):
    c = comparador.de_producto(productos.obtener(datos["productoId"]))

    def nombre(p):
        return p and p["nombre"]

    return {
        "producto": c["producto"],
        "proveedores": [
            {
                **p["proveedor"],
                "costoNeto": p["costoNeto"],
                "plazoEntregaDias": p["leadTimeDias"],
                "confiabilidad": p["confiabilidad"],
                "diferenciaPctContraElMasBarato": p["diferenciaPct"],
                "puntaje": p["puntaje"],
                "esPrincipal": p["esPrincipal"],
            }
            for p in c["proveedores"][:MAX_FILAS]
        ],
        "recomendado": nombre(c["recomendado"]),
        "masBarato": nombre(c["masBarato"]),
        "principal": nombre(c["principal"]),
        "convieneCambiar": c["cambiaProveedor"],
        "ahorroMensualEstimado": c["ahorroEstimado"],
    }

@herramienta(
    "preparar_orden",
    "Orden en borrador",
    "Crea una orden de compra EN BORRADOR para un proveedor. No la envía: el dueño la "
    "revisa y la confirma desde la pantalla de órdenes. Usala sólo cuando el dueño pida "
    "armar un pedido.",
    Orden,
)
def _preparar_orden(datos, usuario):
    orden = ordenes.crear(datos, usuario)
    numero, proveedor = ordenes.numero_oc(orden.numero), orden.proveedor.nombre
    return {
        "ordenId": orden.id,
        "numero": numero,
        "estado": orden.estado,
        "proveedor": proveedor,
        "items": len(datos["items"]),
        "totalNeto": redondear(orden.total_neto),
        "aviso": "La orden quedó en borrador y no se envió. El dueño la revisa y la confirma desde "
        "Órdenes.",
        # Lo que el dueño tiene que revisar (RN-06). No viaja al modelo.
        "accion": {
            "tipo": "ORDEN_BORRADOR",
            "ordenId": str(orden.id),
            "numero": numero,
            "proveedor": proveedor,
        },
    }
