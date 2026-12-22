"""Planes de suscripción (HU-14): límites, funcionalidades y regla de cambio.
La web tiene la misma lista en `packages/shared/src/planes.ts`."""

ORDEN = {"FREE": 0, "PRO": 1, "PREMIUM": 2}

# Pesos por mes, IVA incluido. La web tiene los mismos en `packages/shared/src/planes.ts`.
PRECIOS = {"PRO": 25000, "PREMIUM": 49000}
# Días gratis antes del primer cobro; sólo la primera vez que el comercio paga un plan.
PRUEBA_DIAS = 14
NOMBRE = {"FREE": "Free", "PRO": "Pro", "PREMIUM": "Premium"}

# None es sin tope.
LIMITES = {
    "FREE": {"productos": 50, "usuarios": 1},
    "PRO": {"productos": None, "usuarios": None},
    "PREMIUM": {"productos": None, "usuarios": None},
}

# (clave, nombre, descripción, plan mínimo). El plan mínimo coincide con el `@permite` de sus rutas.
FUNCIONALIDADES = [
    (
        "inventario",
        "Inventario y movimientos",
        "Productos, stock, ventas, ingresos y ajustes.",
        "FREE",
    ),
    (
        "panel",
        "Panel y rentabilidad",
        "Margen bruto y neto por producto, con tus gastos prorrateados.",
        "FREE",
    ),
    (
        "gastos",
        "Gastos operativos",
        "Gastos fijos y variables del mes.",
        "FREE",
    ),
    (
        "proveedores",
        "Proveedores y listas de precios",
        "Costos por proveedor, cargados a mano o importados.",
        "FREE",
    ),
    (
        "importacion",
        "Importación desde Excel",
        "Cargá tus productos desde la planilla que ya usás.",
        "FREE",
    ),
    (
        "alertas",
        "Alertas de reposición",
        "Aviso antes de que un producto se agote, según tu velocidad de venta.",
        "PRO",
    ),
    (
        "quiebres",
        "Pérdidas por falta de stock",
        "Cuánto dejaste de vender y de ganar por quedarte sin stock.",
        "PRO",
    ),
    (
        "stockParado",
        "Stock parado",
        "Cuánta plata tenés en productos que no se venden hace meses.",
        "PRO",
    ),
    (
        "ordenes",
        "Órdenes de compra",
        "Pedidos redactados para enviar por correo o WhatsApp.",
        "PRO",
    ),
    (
        "reportes",
        "Reportes semanales",
        "Resumen de rentabilidad de la semana, por correo.",
        "PRO",
    ),
    (
        "inflacion",
        "Precios frente a la inflación",
        "Tus precios y costos comparados con el índice del INDEC.",
        "PRO",
    ),
    (
        "remarcacion",
        "Remarcación asistida",
        "Actualizá muchos precios en un paso, con vista previa y deshacer.",
        "PRO",
    ),
    (
        "tiendaNube",
        "Tiendas online",
        "Tienda Nube, Mercado Libre y WooCommerce: lo que vendés online descuenta tu stock.",
        "PRO",
    ),
    (
        "comparador",
        "Comparador de proveedores",
        "A quién conviene comprarle cada insumo, por precio, plazo y confiabilidad.",
        "PREMIUM",
    ),
    (
        "asistente",
        "Asistente con IA",
        "Preguntale por tu negocio en lenguaje natural.",
        "PREMIUM",
    ),
]

RECURSOS = {
    "productos": ("producto activo", "productos activos"),
    "usuarios": ("usuario activo", "usuarios activos"),
}


def plan_cumple(actual, minimo):
    return ORDEN[actual] >= ORDEN[minimo]


def funcionalidades_de(plan):
    return [
        {
            "clave": clave,
            "nombre": nombre,
            "descripcion": descripcion,
            "planMinimo": minimo,
            "incluida": plan_cumple(plan, minimo),
        }
        for clave, nombre, descripcion, minimo in FUNCIONALIDADES
    ]


def excesos_de(plan, uso):
    """Cuánto supera el uso a los límites de un plan; vacío si entra."""
    return [
        {"recurso": recurso, "cantidad": uso[recurso], "limite": limite}
        for recurso, limite in LIMITES[plan].items()
        if limite is not None and uso[recurso] > limite
    ]


def describir_exceso(e):
    uno, varios = RECURSOS[e["recurso"]]
    nombre = uno if e["cantidad"] == 1 else varios
    return f"tenés {e['cantidad']} {nombre} y el plan admite {e['limite']}"


def rechazo_de_cambio(actual, nuevo, uso):
    """Por qué no se puede cambiar: (mensaje, motivo, excesos). None si se puede."""
    if actual == nuevo:
        return f"Tu comercio ya está en el plan {NOMBRE[nuevo]}.", "MISMO_PLAN", []
    excesos = excesos_de(nuevo, uso)
    if not excesos:
        return None
    detalle = "; ".join(describir_exceso(e) for e in excesos)
    return (
        f"No se puede pasar al plan {NOMBRE[nuevo]}: {detalle}. "
        "Dá de baja lo que sobra y volvé a intentar.",
        "SUPERA_LIMITES",
        excesos,
    )
