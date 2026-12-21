"""Esquema completo. En una base que ya tiene las tablas, no toca nada."""

from pathlib import Path

import django.contrib.postgres.fields
import django.db.models.deletion
import inventario.campos
import uuid
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Comercio',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('nombre', models.CharField(max_length=120)),
                ('cuit', models.CharField(blank=True, max_length=13, null=True)),
                ('plan', inventario.campos.EnumPg('plan', choices=[('FREE', 'Free'), ('PRO', 'Pro'), ('PREMIUM', 'Premium')], default='FREE', max_length=40)),
                ('iva_default', models.DecimalField(decimal_places=2, default=Decimal('21'), max_digits=5)),
                ('moneda', models.CharField(default='ARS', max_length=3)),
                ('onboarding_pendiente', models.BooleanField(default=True)),
                ('alertas_calculadas_en', models.DateTimeField(blank=True, null=True)),
                ('reportes_activos', models.BooleanField(default=True)),
                ('reportes_destinatarios', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
            ],
            options={
                'db_table': 'comercio',
            },
        ),
        migrations.CreateModel(
            name='IndicadorActualizacion',
            fields=[
                ('fuente', models.CharField(max_length=40, primary_key=True, serialize=False)),
                ('actualizado_en', models.DateTimeField(blank=True, null=True)),
                ('intentado_en', models.DateTimeField(blank=True, null=True)),
                ('ultimo_error', models.CharField(blank=True, max_length=300, null=True)),
            ],
            options={
                'db_table': 'indicador_actualizacion',
            },
        ),
        migrations.CreateModel(
            name='IndicadorEconomico',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('serie', inventario.campos.EnumPg('serie_indicador', choices=[('IPC_GENERAL', 'Ipc General'), ('IPC_BIENES', 'Ipc Bienes'), ('INFLACION_MENSUAL', 'Inflacion Mensual'), ('INFLACION_INTERANUAL', 'Inflacion Interanual'), ('USD_MINORISTA', 'Usd Minorista')], max_length=40)),
                ('fecha', models.DateField()),
                ('valor', models.DecimalField(decimal_places=4, max_digits=18)),
                ('fuente', models.CharField(max_length=40)),
                ('actualizado_en', models.DateTimeField(default=inventario.campos.ahora)),
            ],
            options={
                'db_table': 'indicador_economico',
            },
        ),
        migrations.CreateModel(
            name='Conversacion',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('titulo', models.CharField(max_length=80)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'conversacion',
            },
        ),
        migrations.CreateModel(
            name='MensajeAsistente',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('rol', inventario.campos.EnumPg('rol_mensaje', choices=[('USUARIO', 'Usuario'), ('ASISTENTE', 'Asistente')], max_length=40)),
                ('contenido', models.TextField()),
                ('fuentes', models.JSONField(default=list)),
                ('acciones', models.JSONField(default=list)),
                ('modelo', models.CharField(blank=True, max_length=80, null=True)),
                ('tokens_entrada', models.IntegerField(blank=True, null=True)),
                ('tokens_salida', models.IntegerField(blank=True, null=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('conversacion', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mensajes', to='inventario.conversacion')),
            ],
            options={
                'db_table': 'mensaje_asistente',
            },
        ),
        migrations.CreateModel(
            name='OrdenCompra',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('numero', models.IntegerField()),
                ('estado', inventario.campos.EnumPg('estado_orden_compra', choices=[('BORRADOR', 'Borrador'), ('CONFIRMADA', 'Confirmada'), ('ENVIADA', 'Enviada'), ('RECIBIDA', 'Recibida'), ('CANCELADA', 'Cancelada')], default='BORRADOR', max_length=40)),
                ('asunto', models.CharField(max_length=200)),
                ('texto', models.TextField()),
                ('texto_editado', models.BooleanField(default=False)),
                ('notas', models.CharField(blank=True, max_length=500, null=True)),
                ('total_neto', models.DecimalField(decimal_places=2, default=Decimal('0'), max_digits=14)),
                ('motivo_no_envio', inventario.campos.EnumPg('motivo_no_envio', blank=True, choices=[('SIN_EMAIL', 'Sin Email'), ('ENVIO_FALLIDO', 'Envio Fallido')], max_length=40, null=True)),
                ('canal', inventario.campos.EnumPg('canal_envio', blank=True, choices=[('EMAIL', 'Email'), ('WHATSAPP', 'Whatsapp'), ('OTRO', 'Otro')], max_length=40, null=True)),
                ('confirmada_en', models.DateTimeField(blank=True, null=True)),
                ('enviada_en', models.DateTimeField(blank=True, null=True)),
                ('enviada_a', models.CharField(blank=True, max_length=254, null=True)),
                ('recibida_en', models.DateTimeField(blank=True, null=True)),
                ('cancelada_en', models.DateTimeField(blank=True, null=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizado_en', inventario.campos.FechaEdicion(auto_now=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'orden_compra',
            },
        ),
        migrations.CreateModel(
            name='Alerta',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('estado', inventario.campos.EnumPg('estado_alerta', choices=[('ACTIVA', 'Activa'), ('POSPUESTA', 'Pospuesta'), ('ATENDIDA', 'Atendida'), ('RESUELTA', 'Resuelta')], default='ACTIVA', max_length=40)),
                ('severidad', inventario.campos.EnumPg('severidad_alerta', choices=[('PROXIMA', 'Proxima'), ('CRITICA', 'Critica')], max_length=40)),
                ('stock', models.IntegerField()),
                ('velocidad_diaria', models.DecimalField(decimal_places=3, max_digits=10)),
                ('dias_cobertura', models.IntegerField(blank=True, null=True)),
                ('punto_reposicion', models.IntegerField()),
                ('umbral', models.IntegerField()),
                ('lead_time_dias', models.IntegerField()),
                ('dias_anticipacion', models.IntegerField()),
                ('cantidad_sugerida', models.IntegerField()),
                ('generada_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizada_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('pospuesta_hasta', models.DateTimeField(blank=True, null=True)),
                ('atendida_en', models.DateTimeField(blank=True, null=True)),
                ('resuelta_en', models.DateTimeField(blank=True, null=True)),
                ('notificada_en', models.DateTimeField(blank=True, null=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('orden_compra', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='alertas', to='inventario.ordencompra')),
            ],
            options={
                'db_table': 'alerta',
            },
        ),
        migrations.CreateModel(
            name='Producto',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('codigo', models.CharField(max_length=64)),
                ('codigo_normalizado', models.CharField(max_length=64)),
                ('nombre', models.CharField(max_length=120)),
                ('categoria', models.CharField(blank=True, max_length=60, null=True)),
                ('precio_venta', models.DecimalField(decimal_places=2, max_digits=14)),
                ('alicuota_iva', models.DecimalField(decimal_places=2, max_digits=5)),
                ('costo_reposicion', models.DecimalField(decimal_places=2, max_digits=14)),
                ('stock_actual', models.IntegerField(default=0)),
                ('stock_seguridad', models.IntegerField(default=0)),
                ('dias_anticipacion_alerta', models.SmallIntegerField(default=3)),
                ('activo', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizado_en', inventario.campos.FechaEdicion(auto_now=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'producto',
            },
        ),
        migrations.CreateModel(
            name='OrdenCompraItem',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('cantidad', models.IntegerField()),
                ('cantidad_recibida', models.IntegerField(default=0)),
                ('costo_unitario_neto', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ('alerta', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='items_orden', to='inventario.alerta')),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('orden', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='inventario.ordencompra')),
                ('producto', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='items_orden_compra', to='inventario.producto')),
            ],
            options={
                'db_table': 'orden_compra_item',
            },
        ),
        migrations.AddField(
            model_name='alerta',
            name='producto',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='alertas', to='inventario.producto'),
        ),
        migrations.CreateModel(
            name='Proveedor',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('nombre', models.CharField(max_length=120)),
                ('nombre_normalizado', models.CharField(max_length=120)),
                ('contacto', models.CharField(blank=True, max_length=120, null=True)),
                ('email', models.CharField(blank=True, max_length=254, null=True)),
                ('telefono', models.CharField(blank=True, max_length=40, null=True)),
                ('canal_preferido', inventario.campos.EnumPg('canal_envio', blank=True, choices=[('EMAIL', 'Email'), ('WHATSAPP', 'Whatsapp'), ('OTRO', 'Otro')], max_length=40, null=True)),
                ('cuit', models.CharField(blank=True, max_length=13, null=True)),
                ('lead_time_dias', models.IntegerField(default=7)),
                ('confiabilidad', models.SmallIntegerField(default=3)),
                ('notas', models.CharField(blank=True, max_length=500, null=True)),
                ('activo', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizado_en', inventario.campos.FechaEdicion(auto_now=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'proveedor',
            },
        ),
        migrations.AddField(
            model_name='producto',
            name='proveedor_principal',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='productos_principales', to='inventario.proveedor'),
        ),
        migrations.AddField(
            model_name='ordencompra',
            name='proveedor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ordenes_compra', to='inventario.proveedor'),
        ),
        migrations.CreateModel(
            name='Remarcacion',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('criterio', inventario.campos.EnumPg('criterio_remarcacion', choices=[('INFLACION', 'Inflacion'), ('MARGEN', 'Margen'), ('PORCENTAJE', 'Porcentaje'), ('MARGEN_OBJETIVO', 'Margen Objetivo')], max_length=40)),
                ('parametros', models.JSONField(default=dict)),
                ('cantidad', models.IntegerField()),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('revertido_en', models.DateTimeField(blank=True, null=True)),
                ('revertidos', models.IntegerField(blank=True, null=True)),
                ('omitidos', models.IntegerField(blank=True, null=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'remarcacion',
            },
        ),
        migrations.CreateModel(
            name='RemarcacionItem',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('precio_anterior', models.DecimalField(decimal_places=2, max_digits=14)),
                ('precio_nuevo', models.DecimalField(decimal_places=2, max_digits=14)),
                ('revertido', models.BooleanField(default=False)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('producto', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='remarcacion_items', to='inventario.producto')),
                ('remarcacion', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='inventario.remarcacion')),
            ],
            options={
                'db_table': 'remarcacion_item',
            },
        ),
        migrations.CreateModel(
            name='ReporteSemanal',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('semana', models.CharField(max_length=8)),
                ('desde', models.DateTimeField()),
                ('hasta', models.DateTimeField()),
                ('contenido', models.JSONField()),
                ('destinatarios', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                ('enviado_en', models.DateTimeField(blank=True, null=True)),
                ('motivo_no_envio', inventario.campos.EnumPg('motivo_no_envio_reporte', blank=True, choices=[('SIN_PROVEEDOR', 'Sin Proveedor'), ('ENVIO_FALLIDO', 'Envio Fallido'), ('SIN_DESTINATARIOS', 'Sin Destinatarios')], max_length=40, null=True)),
                ('generado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizado_en', inventario.campos.FechaEdicion(auto_now=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'reporte_semanal',
            },
        ),
        migrations.CreateModel(
            name='TiendaNubePedido',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('order_id', models.CharField(max_length=32)),
                ('numero', models.CharField(max_length=32)),
                ('estado', inventario.campos.EnumPg('estado_pedido_tienda', choices=[('PENDIENTE', 'Pendiente'), ('REGISTRADO', 'Registrado'), ('REVISAR', 'Revisar'), ('ANULADO', 'Anulado')], default='PENDIENTE', max_length=40)),
                ('motivo', models.CharField(blank=True, max_length=300, null=True)),
                ('lineas', models.JSONField()),
                ('movimiento_ids', django.contrib.postgres.fields.ArrayField(base_field=models.UUIDField(), blank=True, default=list, size=None)),
                ('registros', models.IntegerField(default=0)),
                ('actualizado_en_tienda', models.DateTimeField()),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'tienda_nube_pedido',
            },
        ),
        migrations.CreateModel(
            name='TiendaNubeVariante',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tienda_producto_id', models.CharField(max_length=32)),
                ('variante_id', models.CharField(max_length=32)),
                ('stock_en_tienda', models.IntegerField(blank=True, null=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('producto', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='variante_tienda', to='inventario.producto')),
            ],
            options={
                'db_table': 'tienda_nube_variante',
            },
        ),
        migrations.CreateModel(
            name='Usuario',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('firebase_uid', models.CharField(blank=True, max_length=128, null=True, unique=True)),
                ('email', models.CharField(max_length=254, unique=True)),
                ('nombre', models.CharField(blank=True, max_length=120, null=True)),
                ('rol', inventario.campos.EnumPg('rol', choices=[('DUENIO', 'Duenio'), ('EMPLEADO', 'Empleado'), ('CONTADOR', 'Contador')], default='DUENIO', max_length=40)),
                ('activo', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
            ],
            options={
                'db_table': 'usuario',
            },
        ),
        migrations.CreateModel(
            name='TiendaNube',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('store_id', models.CharField(max_length=32, unique=True)),
                ('nombre', models.CharField(max_length=200)),
                ('token_cifrado', models.TextField()),
                ('envia_stock', models.BooleanField(default=False)),
                ('varios_depositos', models.BooleanField(default=False)),
                ('sin_acceso', models.BooleanField(default=False)),
                ('solo_en_tienda', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                ('repetidos', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                ('conectada_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('sincronizada_hasta', models.DateTimeField(blank=True, null=True)),
                ('comercio', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='tiendas_nube', to='inventario.usuario')),
            ],
            options={
                'db_table': 'tienda_nube',
            },
        ),
        migrations.AddField(
            model_name='remarcacion',
            name='revertido_por',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='remarcaciones_revertidas', to='inventario.usuario'),
        ),
        migrations.AddField(
            model_name='remarcacion',
            name='usuario',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='remarcaciones', to='inventario.usuario'),
        ),
        migrations.CreateModel(
            name='PrecioVentaHistorial',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('precio_venta', models.DecimalField(decimal_places=2, max_digits=14)),
                ('alicuota_iva', models.DecimalField(decimal_places=2, max_digits=5)),
                ('vigente_desde', models.DateTimeField(default=inventario.campos.ahora)),
                ('origen', inventario.campos.EnumPg('origen_precio_venta', choices=[('ALTA', 'Alta'), ('EDICION', 'Edicion'), ('IMPORT', 'Import'), ('INICIAL', 'Inicial'), ('REMARCACION', 'Remarcacion')], max_length=40)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('producto', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='precios_venta', to='inventario.producto')),
                ('usuario', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='precios_venta', to='inventario.usuario')),
            ],
            options={
                'db_table': 'precio_venta_historial',
            },
        ),
        migrations.CreateModel(
            name='PrecioProveedor',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('costo_neto', models.DecimalField(decimal_places=2, max_digits=14)),
                ('vigente_desde', models.DateTimeField(default=inventario.campos.ahora)),
                ('origen', inventario.campos.EnumPg('origen_precio', choices=[('MANUAL', 'Manual'), ('IMPORT', 'Import')], max_length=40)),
                ('lote_id', models.UUIDField(blank=True, null=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('producto', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='precios', to='inventario.producto')),
                ('proveedor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='precios', to='inventario.proveedor')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='precios', to='inventario.usuario')),
            ],
            options={
                'db_table': 'precio_proveedor',
            },
        ),
        migrations.AddField(
            model_name='ordencompra',
            name='confirmada_por',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='ordenes_confirmadas', to='inventario.usuario'),
        ),
        migrations.AddField(
            model_name='ordencompra',
            name='creada_por',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ordenes_creadas', to='inventario.usuario'),
        ),
        migrations.CreateModel(
            name='Movimiento',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tipo', inventario.campos.EnumPg('tipo_movimiento', choices=[('VENTA', 'Venta'), ('INGRESO', 'Ingreso'), ('AJUSTE', 'Ajuste')], max_length=40)),
                ('cantidad', models.IntegerField()),
                ('efecto_stock', models.IntegerField()),
                ('stock_resultante', models.IntegerField()),
                ('precio_unitario', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ('costo_unitario', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ('alicuota_iva', models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                ('canal', inventario.campos.EnumPg('canal_venta', choices=[('LOCAL', 'Local'), ('TIENDANUBE', 'Tiendanube')], default='LOCAL', max_length=40)),
                ('motivo', inventario.campos.EnumPg('motivo_movimiento', blank=True, choices=[('STOCK_INICIAL', 'Stock Inicial'), ('COMPRA', 'Compra'), ('DEVOLUCION', 'Devolucion'), ('INVENTARIO', 'Inventario'), ('ROTURA', 'Rotura'), ('VENCIMIENTO', 'Vencimiento'), ('ROBO', 'Robo'), ('USO_INTERNO', 'Uso Interno'), ('ANULACION', 'Anulacion'), ('OTRO', 'Otro')], max_length=40, null=True)),
                ('observacion', models.CharField(blank=True, max_length=200, null=True)),
                ('fecha', models.DateTimeField(default=inventario.campos.ahora)),
                ('clave_idempotencia', models.CharField(blank=True, max_length=64, null=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('anulado_por', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='anula', to='inventario.movimiento')),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('corrige_a', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='corregido_por', to='inventario.movimiento')),
                ('producto', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='movimientos', to='inventario.producto')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='movimientos', to='inventario.usuario')),
            ],
            options={
                'db_table': 'movimiento',
            },
        ),
        migrations.CreateModel(
            name='Gasto',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('concepto', models.CharField(max_length=120)),
                ('tipo', inventario.campos.EnumPg('tipo_gasto', choices=[('FIJO', 'Fijo'), ('VARIABLE', 'Variable')], max_length=40)),
                ('importe', models.DecimalField(decimal_places=2, max_digits=14)),
                ('periodo', models.DateField()),
                ('periodicidad', inventario.campos.EnumPg('periodicidad_gasto', choices=[('UNICO', 'Unico'), ('MENSUAL', 'Mensual'), ('ANUAL', 'Anual')], max_length=40)),
                ('fin', models.DateField(blank=True, null=True)),
                ('notas', models.CharField(blank=True, max_length=300, null=True)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('actualizado_en', inventario.campos.FechaEdicion(auto_now=True)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='gastos', to='inventario.usuario')),
            ],
            options={
                'db_table': 'gasto',
            },
        ),
        migrations.AddField(
            model_name='conversacion',
            name='usuario',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='conversaciones', to='inventario.usuario'),
        ),
        migrations.CreateModel(
            name='CambioPlan',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('plan_anterior', inventario.campos.EnumPg('plan', choices=[('FREE', 'Free'), ('PRO', 'Pro'), ('PREMIUM', 'Premium')], max_length=40)),
                ('plan_nuevo', inventario.campos.EnumPg('plan', choices=[('FREE', 'Free'), ('PRO', 'Pro'), ('PREMIUM', 'Premium')], max_length=40)),
                ('creado_en', models.DateTimeField(default=inventario.campos.ahora)),
                ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='cambios_plan', to='inventario.usuario')),
            ],
            options={
                'db_table': 'cambio_plan',
            },
        ),
    ]


def crear_base(apps, schema_editor):
    conexion = schema_editor.connection
    with conexion.cursor() as c:
        tablas = conexion.introspection.table_names(c)
        sql = (Path(__file__).parent.parent / "sql" / "inicial.sql").read_text("utf-8")
        # app_api escribe en todas; inicial.sql le saca lo que no corresponde en cada una.
        c.execute(
            "GRANT USAGE ON SCHEMA public TO app_api;"
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public"
            " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_api"
        )
        if "comercio" not in tablas:
            c.execute(sql)
        elif "tienda_nube" not in tablas:
            raise RuntimeError(
                "La base es de una versión anterior y está incompleta: aplicá primero las "
                "migraciones que faltan de la API anterior."
            )
        else:
            # Base traída de la versión anterior: los permisos no viajan en el volcado.
            c.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_api")
            c.execute(
                "".join(x for x in sql.splitlines(True) if x.startswith(("GRANT ", "REVOKE ")))
            )
            if "_prisma_migrations" in tablas:
                c.execute("REVOKE ALL ON TABLE _prisma_migrations FROM app_api")
        # La API sólo la lee: `runserver` avisa si falta aplicar una migración.
        c.execute("REVOKE ALL ON TABLE django_migrations FROM app_api")
        c.execute("GRANT SELECT ON TABLE django_migrations TO app_api")


# La base la crea el SQL; las operaciones generadas sólo le cuentan a Django cómo quedó.
Migration.operations = [
    migrations.SeparateDatabaseAndState(
        database_operations=[migrations.RunPython(crear_base, migrations.RunPython.noop)],
        state_operations=Migration.operations,
    )
]
