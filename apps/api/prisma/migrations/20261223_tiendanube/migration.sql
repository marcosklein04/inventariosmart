-- Integración con Tienda Nube (HU-20, ADR 0028).

-- Canal de cada venta (CP-10.11). Lo anterior a esta migración es del local.
CREATE TYPE "canal_venta" AS ENUM ('LOCAL', 'TIENDANUBE');
ALTER TABLE "movimiento" ADD COLUMN "canal" "canal_venta" NOT NULL DEFAULT 'LOCAL';

CREATE TYPE "estado_pedido_tienda" AS ENUM ('PENDIENTE', 'REGISTRADO', 'REVISAR', 'ANULADO');

CREATE TABLE "tienda_nube" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "usuario_id" UUID NOT NULL,
    "store_id" VARCHAR(32) NOT NULL,
    "nombre" VARCHAR(200) NOT NULL,
    "token_cifrado" TEXT NOT NULL,
    "envia_stock" BOOLEAN NOT NULL DEFAULT false,
    "varios_depositos" BOOLEAN NOT NULL DEFAULT false,
    "sin_acceso" BOOLEAN NOT NULL DEFAULT false,
    "solo_en_tienda" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    "repetidos" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    "conectada_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "sincronizada_hasta" TIMESTAMPTZ(3),

    CONSTRAINT "tienda_nube_pkey" PRIMARY KEY ("id")
);
CREATE UNIQUE INDEX "tienda_nube_comercio_id_key" ON "tienda_nube"("comercio_id");
-- Una tienda pertenece a un solo comercio: es lo que decide a quién se le aplica un aviso.
CREATE UNIQUE INDEX "tienda_nube_store_id_key" ON "tienda_nube"("store_id");
ALTER TABLE "tienda_nube" ADD CONSTRAINT "tienda_nube_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "tienda_nube" ADD CONSTRAINT "tienda_nube_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

CREATE TABLE "tienda_nube_variante" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "tienda_producto_id" VARCHAR(32) NOT NULL,
    "variante_id" VARCHAR(32) NOT NULL,
    "stock_en_tienda" INTEGER,

    CONSTRAINT "tienda_nube_variante_pkey" PRIMARY KEY ("id")
);
CREATE UNIQUE INDEX "tienda_nube_variante_producto_id_key" ON "tienda_nube_variante"("producto_id");
CREATE UNIQUE INDEX "tienda_nube_variante_comercio_id_variante_id_key" ON "tienda_nube_variante"("comercio_id", "variante_id");
ALTER TABLE "tienda_nube_variante" ADD CONSTRAINT "tienda_nube_variante_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "tienda_nube_variante" ADD CONSTRAINT "tienda_nube_variante_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- Sin datos del comprador: sólo número y líneas (CP-20.6).
CREATE TABLE "tienda_nube_pedido" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "order_id" VARCHAR(32) NOT NULL,
    "numero" VARCHAR(32) NOT NULL,
    "estado" "estado_pedido_tienda" NOT NULL DEFAULT 'PENDIENTE',
    "motivo" VARCHAR(300),
    "lineas" JSONB NOT NULL,
    "movimiento_ids" UUID[] NOT NULL DEFAULT ARRAY[]::UUID[],
    "registros" INTEGER NOT NULL DEFAULT 0,
    "actualizado_en_tienda" TIMESTAMPTZ(3) NOT NULL,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "tienda_nube_pedido_pkey" PRIMARY KEY ("id")
);
CREATE UNIQUE INDEX "tienda_nube_pedido_comercio_id_order_id_key" ON "tienda_nube_pedido"("comercio_id", "order_id");
CREATE INDEX "tienda_nube_pedido_comercio_id_estado_idx" ON "tienda_nube_pedido"("comercio_id", "estado");
ALTER TABLE "tienda_nube_pedido" ADD CONSTRAINT "tienda_nube_pedido_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- Row Level Security (checklist de docs/runbooks/rls.md).
ALTER TABLE "tienda_nube" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "tienda_nube" FORCE ROW LEVEL SECURITY;
CREATE POLICY tienda_nube_tenant ON "tienda_nube"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY tienda_nube_sistema ON "tienda_nube"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
GRANT SELECT, INSERT, UPDATE, DELETE ON "tienda_nube" TO app_api;
ALTER TABLE "tienda_nube_variante" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "tienda_nube_variante" FORCE ROW LEVEL SECURITY;
CREATE POLICY tienda_nube_variante_tenant ON "tienda_nube_variante"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY tienda_nube_variante_sistema ON "tienda_nube_variante"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
GRANT SELECT, INSERT, UPDATE, DELETE ON "tienda_nube_variante" TO app_api;
ALTER TABLE "tienda_nube_pedido" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "tienda_nube_pedido" FORCE ROW LEVEL SECURITY;
CREATE POLICY tienda_nube_pedido_tenant ON "tienda_nube_pedido"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY tienda_nube_pedido_sistema ON "tienda_nube_pedido"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
GRANT SELECT, INSERT, UPDATE, DELETE ON "tienda_nube_pedido" TO app_api;
