-- Recepción de órdenes de compra (HU-07): cada entrega registra el INGRESO y suma lo recibido.
-- Permisos y RLS: los de las tablas, sin cambios.
ALTER TYPE "estado_orden_compra" ADD VALUE 'RECIBIDA' BEFORE 'CANCELADA';

ALTER TABLE "orden_compra" ADD COLUMN "recibida_en" TIMESTAMPTZ(3);
ALTER TABLE "orden_compra_item" ADD COLUMN "cantidad_recibida" INTEGER NOT NULL DEFAULT 0;
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_cantidad_recibida_check"
  CHECK ("cantidad_recibida" >= 0);
