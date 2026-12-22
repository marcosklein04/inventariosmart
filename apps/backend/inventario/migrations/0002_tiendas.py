"""Tienda Nube, Mercado Libre y WooCommerce comparten las tablas: cada tienda dice su plataforma.
Lo que ya estaba conectado queda como Tienda Nube."""

import django.contrib.postgres.fields
import django.db.models.deletion
import inventario.campos
import uuid
from django.db import migrations, models


SQL = """
ALTER TYPE "canal_venta" ADD VALUE IF NOT EXISTS 'MERCADOLIBRE';
ALTER TYPE "canal_venta" ADD VALUE IF NOT EXISTS 'WOOCOMMERCE';

ALTER TABLE "tienda_nube" RENAME TO "tienda";
ALTER TABLE "tienda" ADD COLUMN "plataforma" "canal_venta" NOT NULL DEFAULT 'TIENDANUBE';
ALTER TABLE "tienda" ALTER COLUMN "plataforma" DROP DEFAULT;
-- En WooCommerce el id de la tienda es su dirección.
ALTER TABLE "tienda" ALTER COLUMN "store_id" TYPE VARCHAR(300);
DROP INDEX "tienda_nube_comercio_id_key";
DROP INDEX "tienda_nube_store_id_key";
ALTER TABLE "tienda" ADD CONSTRAINT "tienda_comercio_plataforma_key" UNIQUE ("comercio_id", "plataforma");
-- Una tienda pertenece a un solo comercio: es lo que decide a quién se le aplica un aviso.
ALTER TABLE "tienda" ADD CONSTRAINT "tienda_plataforma_store_id_key" UNIQUE ("plataforma", "store_id");
ALTER POLICY tienda_nube_tenant ON "tienda" RENAME TO tienda_tenant;
ALTER POLICY tienda_nube_sistema ON "tienda" RENAME TO tienda_sistema;

ALTER TABLE "tienda_nube_variante" RENAME TO "tienda_variante";
ALTER TABLE "tienda_variante" ADD COLUMN "tienda_id" UUID;
UPDATE "tienda_variante" v SET "tienda_id" = t."id" FROM "tienda" t WHERE t."comercio_id" = v."comercio_id";
ALTER TABLE "tienda_variante" ALTER COLUMN "tienda_id" SET NOT NULL;
ALTER TABLE "tienda_variante" ADD CONSTRAINT "tienda_variante_tienda_id_fkey" FOREIGN KEY ("tienda_id") REFERENCES "tienda"("id") ON DELETE CASCADE;
DROP INDEX "tienda_nube_variante_producto_id_key";
DROP INDEX "tienda_nube_variante_comercio_id_variante_id_key";
ALTER TABLE "tienda_variante" ADD CONSTRAINT "tienda_variante_tienda_producto_key" UNIQUE ("tienda_id", "producto_id");
ALTER TABLE "tienda_variante" ADD CONSTRAINT "tienda_variante_tienda_variante_key" UNIQUE ("tienda_id", "variante_id");
CREATE INDEX "tienda_variante_producto_id_idx" ON "tienda_variante"("producto_id");
ALTER POLICY tienda_nube_variante_tenant ON "tienda_variante" RENAME TO tienda_variante_tenant;
ALTER POLICY tienda_nube_variante_sistema ON "tienda_variante" RENAME TO tienda_variante_sistema;

ALTER TABLE "tienda_nube_pedido" RENAME TO "tienda_pedido";
ALTER TABLE "tienda_pedido" ADD COLUMN "plataforma" "canal_venta" NOT NULL DEFAULT 'TIENDANUBE';
ALTER TABLE "tienda_pedido" ALTER COLUMN "plataforma" DROP DEFAULT;
DROP INDEX "tienda_nube_pedido_comercio_id_order_id_key";
ALTER TABLE "tienda_pedido" ADD CONSTRAINT "tienda_pedido_order_key" UNIQUE ("comercio_id", "plataforma", "order_id");
ALTER POLICY tienda_nube_pedido_tenant ON "tienda_pedido" RENAME TO tienda_pedido_tenant;
ALTER POLICY tienda_nube_pedido_sistema ON "tienda_pedido" RENAME TO tienda_pedido_sistema;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0001_inicial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(SQL, migrations.RunSQL.noop)],
            state_operations=[
                migrations.RemoveField(
                    model_name='tiendanubepedido',
                    name='comercio',
                ),
                migrations.RemoveField(
                    model_name='tiendanubevariante',
                    name='comercio',
                ),
                migrations.RemoveField(
                    model_name='tiendanubevariante',
                    name='producto',
                ),
                migrations.AlterField(
                    model_name='movimiento',
                    name='canal',
                    field=inventario.campos.EnumPg('canal_venta', choices=[('LOCAL', 'Local'), ('TIENDANUBE', 'Tiendanube'), ('MERCADOLIBRE', 'Mercadolibre'), ('WOOCOMMERCE', 'Woocommerce')], default='LOCAL', max_length=40),
                ),
                migrations.CreateModel(
                    name='Tienda',
                    fields=[
                        ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                        ('plataforma', inventario.campos.EnumPg('canal_venta', choices=[('LOCAL', 'Local'), ('TIENDANUBE', 'Tiendanube'), ('MERCADOLIBRE', 'Mercadolibre'), ('WOOCOMMERCE', 'Woocommerce')], max_length=40)),
                        ('store_id', models.CharField(max_length=300)),
                        ('nombre', models.CharField(max_length=200)),
                        ('token_cifrado', models.TextField()),
                        ('envia_stock', models.BooleanField(default=False)),
                        ('varios_depositos', models.BooleanField(default=False)),
                        ('sin_acceso', models.BooleanField(default=False)),
                        ('solo_en_tienda', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                        ('repetidos', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), blank=True, default=list, size=None)),
                        ('conectada_en', models.DateTimeField(default=inventario.campos.ahora)),
                        ('sincronizada_hasta', models.DateTimeField(blank=True, null=True)),
                        ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                        ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='tiendas', to='inventario.usuario')),
                    ],
                    options={
                        'db_table': 'tienda',
                    },
                ),
                migrations.CreateModel(
                    name='TiendaPedido',
                    fields=[
                        ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                        ('plataforma', inventario.campos.EnumPg('canal_venta', choices=[('LOCAL', 'Local'), ('TIENDANUBE', 'Tiendanube'), ('MERCADOLIBRE', 'Mercadolibre'), ('WOOCOMMERCE', 'Woocommerce')], max_length=40)),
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
                        'db_table': 'tienda_pedido',
                    },
                ),
                migrations.CreateModel(
                    name='TiendaVariante',
                    fields=[
                        ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                        ('tienda_producto_id', models.CharField(max_length=32)),
                        ('variante_id', models.CharField(max_length=32)),
                        ('stock_en_tienda', models.IntegerField(blank=True, null=True)),
                        ('comercio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='inventario.comercio')),
                        ('producto', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='variantes_tienda', to='inventario.producto')),
                        ('tienda', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='variantes', to='inventario.tienda')),
                    ],
                    options={
                        'db_table': 'tienda_variante',
                    },
                ),
                migrations.DeleteModel(
                    name='TiendaNube',
                ),
                migrations.DeleteModel(
                    name='TiendaNubePedido',
                ),
                migrations.DeleteModel(
                    name='TiendaNubeVariante',
                ),
                migrations.AddConstraint(
                    model_name='tienda',
                    constraint=models.UniqueConstraint(fields=('comercio', 'plataforma'), name='tienda_comercio_plataforma_key'),
                ),
                migrations.AddConstraint(
                    model_name='tienda',
                    constraint=models.UniqueConstraint(fields=('plataforma', 'store_id'), name='tienda_plataforma_store_id_key'),
                ),
                migrations.AddConstraint(
                    model_name='tiendapedido',
                    constraint=models.UniqueConstraint(fields=('comercio', 'plataforma', 'order_id'), name='tienda_pedido_order_key'),
                ),
                migrations.AddConstraint(
                    model_name='tiendavariante',
                    constraint=models.UniqueConstraint(fields=('tienda', 'producto'), name='tienda_variante_tienda_producto_key'),
                ),
                migrations.AddConstraint(
                    model_name='tiendavariante',
                    constraint=models.UniqueConstraint(fields=('tienda', 'variante_id'), name='tienda_variante_tienda_variante_key'),
                ),
            ],
        )
    ]
