"""Modelos de InventarioSmart. Los nombres de tabla y columna son los de siempre, así que sirven
los datos de la versión anterior.

La base se crea con `sql/inicial.sql` (migración 0001): ahí están los índices, los CHECK, los
permisos y la seguridad por fila (RLS). Lo que cambie desde ahora va con `makemigrations`.
"""

import uuid
from decimal import Decimal

from django.contrib.postgres.fields import ArrayField
from django.db import models

from .campos import EnumPg, FechaEdicion, ahora
from .managers import DelComercioManager


# Plan contratado por el comercio (Propuesta v2.0 §4, RF-15).
class Plan(models.TextChoices):
    FREE = "FREE"
    PRO = "PRO"
    PREMIUM = "PREMIUM"


# Rol del usuario dentro de su comercio (Propuesta v2.0 §2.4).
class Rol(models.TextChoices):
    DUENIO = "DUENIO"
    EMPLEADO = "EMPLEADO"
    CONTADOR = "CONTADOR"


# Tipo de gasto operativo (HU-13).
class TipoGasto(models.TextChoices):
    FIJO = "FIJO"
    VARIABLE = "VARIABLE"


# Periodicidad de un gasto: único en su mes, mensual desde su mes, anual prorrateado en doceavos.
class PeriodicidadGasto(models.TextChoices):
    UNICO = "UNICO"
    MENSUAL = "MENSUAL"
    ANUAL = "ANUAL"


# Origen de una fila de costo (HU-02).
class OrigenPrecio(models.TextChoices):
    MANUAL = "MANUAL"
    IMPORT = "IMPORT"


# Tipo de movimiento de stock (HU-10, RF-13).
class TipoMovimiento(models.TextChoices):
    VENTA = "VENTA"
    INGRESO = "INGRESO"
    AJUSTE = "AJUSTE"


# Motivo del movimiento. STOCK_INICIAL y ANULACION los asigna el sistema.
class MotivoMovimiento(models.TextChoices):
    STOCK_INICIAL = "STOCK_INICIAL"
    COMPRA = "COMPRA"
    DEVOLUCION = "DEVOLUCION"
    INVENTARIO = "INVENTARIO"
    ROTURA = "ROTURA"
    VENCIMIENTO = "VENCIMIENTO"
    ROBO = "ROBO"
    USO_INTERNO = "USO_INTERNO"
    ANULACION = "ANULACION"
    OTRO = "OTRO"


class EstadoAlerta(models.TextChoices):
    ACTIVA = "ACTIVA"
    POSPUESTA = "POSPUESTA"
    ATENDIDA = "ATENDIDA"
    RESUELTA = "RESUELTA"


class SeveridadAlerta(models.TextChoices):
    PROXIMA = "PROXIMA"
    CRITICA = "CRITICA"


class EstadoOrdenCompra(models.TextChoices):
    BORRADOR = "BORRADOR"
    CONFIRMADA = "CONFIRMADA"
    ENVIADA = "ENVIADA"
    RECIBIDA = "RECIBIDA"
    CANCELADA = "CANCELADA"


# Canal por el que sale una orden (HU-16). OTRO: el dueño la envió por su cuenta.
class CanalEnvio(models.TextChoices):
    EMAIL = "EMAIL"
    WHATSAPP = "WHATSAPP"
    OTRO = "OTRO"


class MotivoNoEnvio(models.TextChoices):
    SIN_EMAIL = "SIN_EMAIL"
    ENVIO_FALLIDO = "ENVIO_FALLIDO"


class MotivoNoEnvioReporte(models.TextChoices):
    SIN_PROVEEDOR = "SIN_PROVEEDOR"
    ENVIO_FALLIDO = "ENVIO_FALLIDO"
    SIN_DESTINATARIOS = "SIN_DESTINATARIOS"


# Serie de un indicador económico oficial (HU-15).
class SerieIndicador(models.TextChoices):
    IPC_GENERAL = "IPC_GENERAL"
    IPC_BIENES = "IPC_BIENES"
    INFLACION_MENSUAL = "INFLACION_MENSUAL"
    INFLACION_INTERANUAL = "INFLACION_INTERANUAL"
    USD_MINORISTA = "USD_MINORISTA"


# Origen de una fila del historial de precios de venta (HU-15).
class OrigenPrecioVenta(models.TextChoices):
    ALTA = "ALTA"
    EDICION = "EDICION"
    IMPORT = "IMPORT"
    INICIAL = "INICIAL"
    REMARCACION = "REMARCACION"


# Criterio con el que se calculó una remarcación (HU-17).
class CriterioRemarcacion(models.TextChoices):
    INFLACION = "INFLACION"
    MARGEN = "MARGEN"
    PORCENTAJE = "PORCENTAJE"
    MARGEN_OBJETIVO = "MARGEN_OBJETIVO"


class RolMensaje(models.TextChoices):
    USUARIO = "USUARIO"
    ASISTENTE = "ASISTENTE"


# Canal por el que entró un movimiento (CP-10.11).
class CanalVenta(models.TextChoices):
    LOCAL = "LOCAL"
    TIENDANUBE = "TIENDANUBE"
    MERCADOLIBRE = "MERCADOLIBRE"
    WOOCOMMERCE = "WOOCOMMERCE"


# Situación de un pedido de la tienda online. PENDIENTE: sin pagar, sólo reserva stock.
class EstadoPedidoTienda(models.TextChoices):
    PENDIENTE = "PENDIENTE"
    REGISTRADO = "REGISTRADO"
    REVISAR = "REVISAR"
    ANULADO = "ANULADO"


class Comercio(models.Model):
    """Comercio: unidad de aislamiento multi-tenant (RNF-10)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nombre = models.CharField(max_length=120)
    cuit = models.CharField(max_length=13, null=True, blank=True)
    plan = EnumPg("plan", Plan, default=Plan.FREE)
    # Alícuota de IVA por defecto para productos nuevos (RN-03), en porcentaje.
    iva_default = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal(21))
    moneda = models.CharField(max_length=3, default="ARS")
    # true hasta que el dueño confirma el nombre del comercio (POST /me/onboarding).
    onboarding_pendiente = models.BooleanField(default=True)
    # Último recálculo de alertas de reposición (HU-06); null si nunca corrió.
    alertas_calculadas_en = models.DateTimeField(null=True, blank=True)
    # Reporte semanal (HU-09): activo y correos extra además de los dueños.
    reportes_activos = models.BooleanField(default=True)
    reportes_destinatarios = ArrayField(models.TextField(), default=list, blank=True)
    # Suscripción de Mercado Pago que paga el plan (pagos.py). Al cancelarla, el plan sigue hasta
    # `plan_vence` y después pasa a FREE.
    suscripcion_id = models.CharField(max_length=64, null=True, blank=True)
    plan_vence = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(default=ahora)

    class Meta:
        db_table = "comercio"


class Producto(models.Model):
    """Producto del catálogo (HU-01). El stock sólo cambia por movimientos (RN-07).
    costoReposicion es el costo vigente sin IVA; HU-02 lo actualiza desde listas de proveedores (RN-08)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    codigo = models.CharField(max_length=64)
    # upper(trim(codigo)): unicidad por comercio sin distinguir mayúsculas (RN-05).
    codigo_normalizado = models.CharField(max_length=64)
    nombre = models.CharField(max_length=120)
    categoria = models.CharField(max_length=60, null=True, blank=True)
    # Precio de venta al público, con IVA incluido.
    precio_venta = models.DecimalField(max_digits=14, decimal_places=2)
    # Alícuota de IVA en porcentaje (RN-03).
    alicuota_iva = models.DecimalField(max_digits=5, decimal_places=2)
    # Costo de reposición vigente, sin IVA.
    costo_reposicion = models.DecimalField(max_digits=14, decimal_places=2)
    stock_actual = models.IntegerField(default=0)
    stock_seguridad = models.IntegerField(default=0)
    # Días de anticipación de la alerta de reposición, 0 a 90 (HU-06 criterio 4; CHECK en la migración).
    dias_anticipacion_alerta = models.SmallIntegerField(default=3)
    # Proveedor cuya última lista fija costoReposicion (RN-08, HU-02).
    proveedor_principal = models.ForeignKey("Proveedor", models.SET_NULL, related_name="productos_principales", null=True, blank=True)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(default=ahora)
    actualizado_en = FechaEdicion(auto_now=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "producto"


class Usuario(models.Model):
    """Usuario autenticado por Firebase; pertenece a un único comercio (RN-10).
    firebaseUid nulo = invitación pendiente: se vincula cuando la persona inicia sesión con ese email."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    firebase_uid = models.CharField(max_length=128, null=True, blank=True, unique=True)
    email = models.CharField(max_length=254, unique=True)
    nombre = models.CharField(max_length=120, null=True, blank=True)
    rol = EnumPg("rol", Rol, default=Rol.DUENIO)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "usuario"


class Gasto(models.Model):
    """Gasto operativo del comercio (HU-13, RF-14). Importe neto sin IVA (RN-03).
    periodo y fin son el primer día del mes (la API los expone como YYYY-MM)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    concepto = models.CharField(max_length=120)
    tipo = EnumPg("tipo_gasto", TipoGasto)
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    periodo = models.DateField()
    periodicidad = EnumPg("periodicidad_gasto", PeriodicidadGasto)
    fin = models.DateField(null=True, blank=True)
    notas = models.CharField(max_length=300, null=True, blank=True)
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="gastos")
    creado_en = models.DateTimeField(default=ahora)
    actualizado_en = FechaEdicion(auto_now=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "gasto"


class Proveedor(models.Model):
    """Proveedor del comercio (HU-02, RF-03). lead_time_dias alimenta RN-04; confiabilidad, HU-12."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    nombre = models.CharField(max_length=120)
    # upper(trim(nombre)): único por comercio sin distinguir mayúsculas.
    nombre_normalizado = models.CharField(max_length=120)
    contacto = models.CharField(max_length=120, null=True, blank=True)
    email = models.CharField(max_length=254, null=True, blank=True)
    telefono = models.CharField(max_length=40, null=True, blank=True)
    # Canal elegido por el dueño para enviarle órdenes (HU-16); null es automático. Nunca OTRO (CHECK).
    canal_preferido = EnumPg("canal_envio", CanalEnvio, null=True, blank=True)
    cuit = models.CharField(max_length=13, null=True, blank=True)
    lead_time_dias = models.IntegerField(default=7)
    # 1 a 5 (CHECK en la migración).
    confiabilidad = models.SmallIntegerField(default=3)
    notas = models.CharField(max_length=500, null=True, blank=True)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(default=ahora)
    actualizado_en = FechaEdicion(auto_now=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "proveedor"


class PrecioProveedor(models.Model):
    """Historial de costos por producto y proveedor: sólo inserción (RN-08).
    El rol de la API no puede modificar ni borrar filas."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    producto = models.ForeignKey("Producto", models.PROTECT, related_name="precios")
    proveedor = models.ForeignKey("Proveedor", models.PROTECT, related_name="precios")
    # Costo neto sin IVA.
    costo_neto = models.DecimalField(max_digits=14, decimal_places=2)
    vigente_desde = models.DateTimeField(default=ahora)
    origen = EnumPg("origen_precio", OrigenPrecio)
    # Agrupa las filas de una misma importación.
    lote_id = models.UUIDField(null=True, blank=True)
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="precios")
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "precio_proveedor"


class Movimiento(models.Model):
    """Movimiento de stock: inmutable (RN-07). El rol de la API sólo puede insertar y
    completar `anulado_por_id`; una corrección es un AJUSTE que referencia al original."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    producto = models.ForeignKey("Producto", models.PROTECT, related_name="movimientos")
    # Quién lo registró (auditoría mínima).
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="movimientos")
    tipo = EnumPg("tipo_movimiento", TipoMovimiento)
    # Como se registró: > 0 en VENTA e INGRESO; con signo en AJUSTE.
    cantidad = models.IntegerField()
    # Delta aplicado a producto.stock_actual (nunca 0).
    efecto_stock = models.IntegerField()
    # Stock del producto después de aplicar el movimiento (>= 0).
    stock_resultante = models.IntegerField()
    # Sólo VENTA: precio de venta vigente (con IVA) al momento de vender.
    precio_unitario = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # Sólo VENTA: costo de reposición sin IVA al vender. Null en ventas anteriores al 21/12/2026.
    # La rentabilidad sigue usando el costo vigente (RN-08, ADR 0008).
    costo_unitario = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # Sólo VENTA: alícuota de IVA del producto al vender. Null en ventas anteriores al 21/12/2026.
    alicuota_iva = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    # Por dónde entró: el local o la tienda online (CP-10.11).
    canal = EnumPg("canal_venta", CanalVenta, default=CanalVenta.LOCAL)
    motivo = EnumPg("motivo_movimiento", MotivoMovimiento, null=True, blank=True)
    observacion = models.CharField(max_length=200, null=True, blank=True)
    # Fecha del hecho; puede ser anterior a creado_en, nunca futura.
    fecha = models.DateTimeField(default=ahora)
    # AJUSTE de anulación: id del movimiento que corrige.
    corrige_a = models.OneToOneField("Movimiento", models.PROTECT, related_name="corregido_por", null=True, blank=True)
    # Movimiento original: id del AJUSTE que lo anuló.
    anulado_por = models.OneToOneField("Movimiento", models.PROTECT, related_name="anula", null=True, blank=True)
    # Idempotency-Key del cliente, única por comercio.
    clave_idempotencia = models.CharField(max_length=64, null=True, blank=True)
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "movimiento"


class Alerta(models.Model):
    """Alerta predictiva de reposición (HU-06, RN-04). A lo sumo una abierta por producto
    (índice único parcial en la migración). No se borra: se cierra con RESUELTA o ATENDIDA."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    producto = models.ForeignKey("Producto", models.CASCADE, related_name="alertas")
    estado = EnumPg("estado_alerta", EstadoAlerta, default=EstadoAlerta.ACTIVA)
    severidad = EnumPg("severidad_alerta", SeveridadAlerta)
    # Stock al momento del último cálculo.
    stock = models.IntegerField()
    velocidad_diaria = models.DecimalField(max_digits=10, decimal_places=3)
    dias_cobertura = models.IntegerField(null=True, blank=True)
    punto_reposicion = models.IntegerField()
    umbral = models.IntegerField()
    lead_time_dias = models.IntegerField()
    dias_anticipacion = models.IntegerField()
    cantidad_sugerida = models.IntegerField()
    generada_en = models.DateTimeField(default=ahora)
    actualizada_en = models.DateTimeField(default=ahora)
    pospuesta_hasta = models.DateTimeField(null=True, blank=True)
    atendida_en = models.DateTimeField(null=True, blank=True)
    resuelta_en = models.DateTimeField(null=True, blank=True)
    notificada_en = models.DateTimeField(null=True, blank=True)
    # Orden de compra que la atendió (HU-07); null si se atendió a mano o sigue abierta.
    orden_compra = models.ForeignKey("OrdenCompra", models.SET_NULL, related_name="alertas", null=True, blank=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "alerta"


class OrdenCompra(models.Model):
    """Orden de compra en modo copiloto (HU-07, RF-07). Nada se envía sin confirmación del DUENIO (RN-06).
    numero es correlativo por comercio (OC-0001). Las órdenes no se borran: se cancelan."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    numero = models.IntegerField()
    proveedor = models.ForeignKey("Proveedor", models.PROTECT, related_name="ordenes_compra")
    estado = EnumPg("estado_orden_compra", EstadoOrdenCompra, default=EstadoOrdenCompra.BORRADOR)
    asunto = models.CharField(max_length=200)
    texto = models.TextField()
    # true cuando el dueño reemplazó el texto generado: no se regenera al editar ítems.
    texto_editado = models.BooleanField(default=False)
    notas = models.CharField(max_length=500, null=True, blank=True)
    total_neto = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal(0))
    motivo_no_envio = EnumPg("motivo_no_envio", MotivoNoEnvio, null=True, blank=True)
    # Canal con el que se confirmó o envió (HU-16); null en borrador o sin canal.
    canal = EnumPg("canal_envio", CanalEnvio, null=True, blank=True)
    creada_por = models.ForeignKey("Usuario", models.PROTECT, related_name="ordenes_creadas")
    confirmada_por = models.ForeignKey("Usuario", models.PROTECT, related_name="ordenes_confirmadas", null=True, blank=True)
    confirmada_en = models.DateTimeField(null=True, blank=True)
    enviada_en = models.DateTimeField(null=True, blank=True)
    enviada_a = models.CharField(max_length=254, null=True, blank=True)
    # Cuándo se completó o se dio por cerrada la entrega.
    recibida_en = models.DateTimeField(null=True, blank=True)
    cancelada_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(default=ahora)
    actualizado_en = FechaEdicion(auto_now=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "orden_compra"


class OrdenCompraItem(models.Model):
    """Ítem de una orden: cantidad y costo neto al momento de armarla (snapshot)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    orden = models.ForeignKey("OrdenCompra", models.CASCADE, related_name="items")
    producto = models.ForeignKey("Producto", models.PROTECT, related_name="items_orden_compra")
    alerta = models.ForeignKey("Alerta", models.SET_NULL, related_name="items_orden", null=True, blank=True)
    cantidad = models.IntegerField()
    # Suma de las entregas registradas; puede superar lo pedido.
    cantidad_recibida = models.IntegerField(default=0)
    costo_unitario_neto = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "orden_compra_item"


class ReporteSemanal(models.Model):
    """Reporte semanal de rentabilidad (HU-09): un snapshot por comercio y semana ISO, tal como se envió."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    # `AAAA-Www` (lunes a domingo, Buenos Aires).
    semana = models.CharField(max_length=8)
    desde = models.DateTimeField()
    hasta = models.DateTimeField()
    contenido = models.JSONField()
    destinatarios = ArrayField(models.TextField(), default=list, blank=True)
    enviado_en = models.DateTimeField(null=True, blank=True)
    motivo_no_envio = EnumPg("motivo_no_envio_reporte", MotivoNoEnvioReporte, null=True, blank=True)
    generado_en = models.DateTimeField(default=ahora)
    actualizado_en = FechaEdicion(auto_now=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "reporte_semanal"


class IndicadorEconomico(models.Model):
    """Indicador económico oficial (INDEC, BCRA). Dato público de referencia: es la única tabla sin
    comercio_id; cualquiera la lee y sólo el contexto de sistema la escribe (ADR 0014)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    serie = EnumPg("serie_indicador", SerieIndicador)
    # Día del dato; en las series mensuales, el primer día del mes.
    fecha = models.DateField()
    valor = models.DecimalField(max_digits=18, decimal_places=4)
    fuente = models.CharField(max_length=40)
    actualizado_en = models.DateTimeField(default=ahora)

    class Meta:
        db_table = "indicador_economico"


class IndicadorActualizacion(models.Model):
    """Última consulta a cada fuente de indicadores (HU-15): evita llamarlas en cada pedido."""

    fuente = models.CharField(primary_key=True, max_length=40)
    # Última consulta que respondió bien.
    actualizado_en = models.DateTimeField(null=True, blank=True)
    # Último intento, haya respondido o no.
    intentado_en = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.CharField(max_length=300, null=True, blank=True)

    class Meta:
        db_table = "indicador_actualizacion"


class PrecioVentaHistorial(models.Model):
    """Historial de precios de venta por producto: sólo inserción (HU-15).
    El rol de la API no puede modificar ni borrar filas."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    producto = models.ForeignKey("Producto", models.CASCADE, related_name="precios_venta")
    # Precio de venta con IVA incluido, como se carga.
    precio_venta = models.DecimalField(max_digits=14, decimal_places=2)
    alicuota_iva = models.DecimalField(max_digits=5, decimal_places=2)
    vigente_desde = models.DateTimeField(default=ahora)
    origen = EnumPg("origen_precio_venta", OrigenPrecioVenta)
    usuario = models.ForeignKey("Usuario", models.SET_NULL, related_name="precios_venta", null=True, blank=True)
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "precio_venta_historial"


class Remarcacion(models.Model):
    """Remarcación en lote (HU-17, RN-12): se aplica completa y puede deshacerse una vez.
    No se borra: deshacerla la marca con revertidoEn."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="remarcaciones")
    criterio = EnumPg("criterio_remarcacion", CriterioRemarcacion)
    # Porcentaje, margen, redondeo y período con los que se calculó.
    parametros = models.JSONField(default=dict)
    cantidad = models.IntegerField()
    creado_en = models.DateTimeField(default=ahora)
    revertido_en = models.DateTimeField(null=True, blank=True)
    revertido_por = models.ForeignKey("Usuario", models.SET_NULL, related_name="remarcaciones_revertidas", null=True, blank=True)
    # Productos que volvieron al precio anterior y productos que no se tocaron, tras deshacer.
    revertidos = models.IntegerField(null=True, blank=True)
    omitidos = models.IntegerField(null=True, blank=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "remarcacion"


class RemarcacionItem(models.Model):
    """Precio anterior y nuevo de un producto dentro de una remarcación."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    remarcacion = models.ForeignKey("Remarcacion", models.CASCADE, related_name="items")
    producto = models.ForeignKey("Producto", models.CASCADE, related_name="remarcacion_items")
    precio_anterior = models.DecimalField(max_digits=14, decimal_places=2)
    precio_nuevo = models.DecimalField(max_digits=14, decimal_places=2)
    # true si al deshacer el lote este producto volvió al precio anterior.
    revertido = models.BooleanField(default=False)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "remarcacion_item"


class Conversacion(models.Model):
    """Conversación de un usuario con el asistente de IA (HU-08). RLS aísla comercios;
    el servicio filtra además por usuario."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="conversaciones")
    # Comienzo del primer mensaje.
    titulo = models.CharField(max_length=80)
    creado_en = models.DateTimeField(default=ahora)
    actualizado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "conversacion"


class MensajeAsistente(models.Model):
    """Mensaje de una conversación: sólo inserción. Los del asistente guardan las consultas
    que hizo (fuentes), lo que dejó preparado (acciones) y el uso del modelo."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    conversacion = models.ForeignKey("Conversacion", models.CASCADE, related_name="mensajes")
    rol = EnumPg("rol_mensaje", RolMensaje)
    contenido = models.TextField()
    fuentes = models.JSONField(default=list)
    acciones = models.JSONField(default=list)
    modelo = models.CharField(max_length=80, null=True, blank=True)
    tokens_entrada = models.IntegerField(null=True, blank=True)
    tokens_salida = models.IntegerField(null=True, blank=True)
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "mensaje_asistente"


class CambioPlan(models.Model):
    """Cambio de plan del comercio (HU-14): quién lo hizo, cuándo y de cuál a cuál. Sólo inserción."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="cambios_plan")
    plan_anterior = EnumPg("plan", Plan)
    plan_nuevo = EnumPg("plan", Plan)
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "cambio_plan"


class Tienda(models.Model):
    """Tienda online conectada al comercio (HU-20): una por plataforma. Las credenciales van
    cifradas (AES-256-GCM)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    plataforma = EnumPg("canal_venta", CanalVenta)
    # Quién la conectó: figura como autor de las ventas online.
    usuario = models.ForeignKey("Usuario", models.PROTECT, related_name="tiendas")
    # El id de la tienda en la plataforma (en WooCommerce, su dirección).
    store_id = models.CharField(max_length=300)
    nombre = models.CharField(max_length=200)
    token_cifrado = models.TextField()
    # El dueño lo activa después de ver las diferencias: hasta ahí no se pisa el stock de la tienda.
    envia_stock = models.BooleanField(default=False)
    varios_depositos = models.BooleanField(default=False)
    # La plataforma rechazó las credenciales: hay que volver a conectar.
    sin_acceso = models.BooleanField(default=False)
    solo_en_tienda = ArrayField(models.TextField(), default=list, blank=True)
    repetidos = ArrayField(models.TextField(), default=list, blank=True)
    conectada_en = models.DateTimeField(default=ahora)
    sincronizada_hasta = models.DateTimeField(null=True, blank=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "tienda"
        constraints = [
            models.UniqueConstraint(fields=["comercio", "plataforma"], name="tienda_comercio_plataforma_key"),
            models.UniqueConstraint(fields=["plataforma", "store_id"], name="tienda_plataforma_store_id_key"),
        ]


class TiendaVariante(models.Model):
    """Vínculo entre un producto y su variante en una tienda, por SKU (RN-05)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    tienda = models.ForeignKey("Tienda", models.CASCADE, related_name="variantes")
    producto = models.ForeignKey("Producto", models.PROTECT, related_name="variantes_tienda")
    tienda_producto_id = models.CharField(max_length=32)
    variante_id = models.CharField(max_length=32)
    # Último stock leído o enviado; null es stock sin límite.
    stock_en_tienda = models.IntegerField(null=True, blank=True)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "tienda_variante"
        constraints = [
            models.UniqueConstraint(fields=["tienda", "producto"], name="tienda_variante_tienda_producto_key"),
            models.UniqueConstraint(fields=["tienda", "variante_id"], name="tienda_variante_tienda_variante_key"),
        ]


class TiendaPedido(models.Model):
    """Pedido de una tienda online, sin datos del comprador. Queda aunque se desconecte la tienda."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comercio = models.ForeignKey("Comercio", models.PROTECT, related_name="+")
    plataforma = EnumPg("canal_venta", CanalVenta)
    order_id = models.CharField(max_length=32)
    numero = models.CharField(max_length=32)
    estado = EnumPg("estado_pedido_tienda", EstadoPedidoTienda, default=EstadoPedidoTienda.PENDIENTE)
    motivo = models.CharField(max_length=300, null=True, blank=True)
    lineas = models.JSONField()
    # Ventas vigentes de este pedido.
    movimiento_ids = ArrayField(models.UUIDField(), default=list, blank=True)
    # Cuántas veces se registró: distingue las claves si el pedido se edita.
    registros = models.IntegerField(default=0)
    actualizado_en_tienda = models.DateTimeField()
    creado_en = models.DateTimeField(default=ahora)

    objects = DelComercioManager()
    todos = models.Manager()

    class Meta:
        db_table = "tienda_pedido"
        constraints = [
            models.UniqueConstraint(
                fields=["comercio", "plataforma", "order_id"], name="tienda_pedido_order_key"
            ),
        ]
