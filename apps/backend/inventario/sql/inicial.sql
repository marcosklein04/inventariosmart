-- Esquema completo al pasar a Django: las migraciones de la versión anterior, en orden.

-- ===== 20260909_init =====
-- CreateSchema
CREATE SCHEMA IF NOT EXISTS "public";

-- CreateEnum
CREATE TYPE "plan" AS ENUM ('FREE', 'PRO', 'PREMIUM');

-- CreateEnum
CREATE TYPE "rol" AS ENUM ('DUENIO', 'EMPLEADO', 'CONTADOR');

-- CreateTable
CREATE TABLE "comercio" (
    "id" UUID NOT NULL,
    "nombre" VARCHAR(120) NOT NULL,
    "cuit" VARCHAR(13),
    "plan" "plan" NOT NULL DEFAULT 'FREE',
    "iva_default" DECIMAL(5,2) NOT NULL DEFAULT 21,
    "moneda" CHAR(3) NOT NULL DEFAULT 'ARS',
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "comercio_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "usuario" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "firebase_uid" VARCHAR(128) NOT NULL,
    "email" VARCHAR(254) NOT NULL,
    "nombre" VARCHAR(120),
    "rol" "rol" NOT NULL DEFAULT 'DUENIO',
    "activo" BOOLEAN NOT NULL DEFAULT true,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "usuario_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "usuario_firebase_uid_key" ON "usuario"("firebase_uid");

-- CreateIndex
CREATE INDEX "usuario_comercio_id_idx" ON "usuario"("comercio_id");

-- AddForeignKey
ALTER TABLE "usuario" ADD CONSTRAINT "usuario_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
-- ===== 20260911_auth_tenancy =====
-- AlterTable
ALTER TABLE "comercio" ADD COLUMN     "onboarding_pendiente" BOOLEAN NOT NULL DEFAULT true;

-- AlterTable
ALTER TABLE "usuario" ALTER COLUMN "firebase_uid" DROP NOT NULL;

-- CreateIndex
CREATE UNIQUE INDEX "usuario_email_key" ON "usuario"("email");


-- ---------------------------------------------------------------------------
-- Row Level Security (RNF-10). Ver docs/runbooks/rls.md.
-- La API fija `app.comercio_id` con set_config(..., true) en cada transacción.
-- `app.rol_sistema = 'provisioning'` habilita el alta del comercio y los jobs.
-- FORCE es imprescindible: la app se conecta como propietaria de las tablas.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION app_comercio_actual() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.comercio_id', true), '')::uuid
$$;

CREATE OR REPLACE FUNCTION app_es_sistema() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT current_setting('app.rol_sistema', true) = 'provisioning'
$$;

ALTER TABLE "comercio" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "comercio" FORCE ROW LEVEL SECURITY;
CREATE POLICY comercio_tenant ON "comercio"
  USING (id = app_comercio_actual())
  WITH CHECK (id = app_comercio_actual());
CREATE POLICY comercio_sistema ON "comercio"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

ALTER TABLE "usuario" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "usuario" FORCE ROW LEVEL SECURITY;
CREATE POLICY usuario_tenant ON "usuario"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY usuario_sistema ON "usuario"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
-- ===== 20260911_product_catalog =====
-- CreateTable
CREATE TABLE "producto" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "codigo" VARCHAR(64) NOT NULL,
    "codigo_normalizado" VARCHAR(64) NOT NULL,
    "nombre" VARCHAR(120) NOT NULL,
    "categoria" VARCHAR(60),
    "precio_venta" DECIMAL(14,2) NOT NULL,
    "alicuota_iva" DECIMAL(5,2) NOT NULL,
    "costo_reposicion" DECIMAL(14,2) NOT NULL,
    "stock_actual" INTEGER NOT NULL DEFAULT 0,
    "stock_seguridad" INTEGER NOT NULL DEFAULT 0,
    "activo" BOOLEAN NOT NULL DEFAULT true,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "producto_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "producto_comercio_id_activo_nombre_idx" ON "producto"("comercio_id", "activo", "nombre");

-- CreateIndex
CREATE UNIQUE INDEX "producto_comercio_id_codigo_normalizado_key" ON "producto"("comercio_id", "codigo_normalizado");

-- AddForeignKey
ALTER TABLE "producto" ADD CONSTRAINT "producto_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;


-- ---------------------------------------------------------------------------
-- Búsqueda: índice trigram sobre el nombre (pg_trgm, disponible en Neon) y
-- prefijo sobre el código normalizado.
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX "producto_nombre_trgm_idx" ON "producto" USING gin ("nombre" gin_trgm_ops);
CREATE INDEX "producto_codigo_normalizado_idx" ON "producto" ("comercio_id", "codigo_normalizado" varchar_pattern_ops);

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "producto" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "producto" FORCE ROW LEVEL SECURITY;
CREATE POLICY producto_tenant ON "producto"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY producto_sistema ON "producto"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
GRANT SELECT, INSERT, UPDATE, DELETE ON "producto" TO app_api;
-- ===== 20260922_stock_movements =====
-- CreateEnum
CREATE TYPE "tipo_movimiento" AS ENUM ('VENTA', 'INGRESO', 'AJUSTE');

-- CreateEnum
CREATE TYPE "motivo_movimiento" AS ENUM ('STOCK_INICIAL', 'COMPRA', 'DEVOLUCION', 'INVENTARIO', 'ROTURA', 'VENCIMIENTO', 'ROBO', 'USO_INTERNO', 'ANULACION', 'OTRO');

-- CreateTable
CREATE TABLE "movimiento" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "usuario_id" UUID NOT NULL,
    "tipo" "tipo_movimiento" NOT NULL,
    "cantidad" INTEGER NOT NULL,
    "efecto_stock" INTEGER NOT NULL,
    "stock_resultante" INTEGER NOT NULL,
    "precio_unitario" DECIMAL(14,2),
    "motivo" "motivo_movimiento",
    "observacion" VARCHAR(200),
    "fecha" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "corrige_a_id" UUID,
    "anulado_por_id" UUID,
    "clave_idempotencia" VARCHAR(64),
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "movimiento_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "movimiento_corrige_a_id_key" ON "movimiento"("corrige_a_id");

-- CreateIndex
CREATE UNIQUE INDEX "movimiento_anulado_por_id_key" ON "movimiento"("anulado_por_id");

-- CreateIndex
CREATE INDEX "movimiento_comercio_id_fecha_id_idx" ON "movimiento"("comercio_id", "fecha" DESC, "id" DESC);

-- CreateIndex
CREATE INDEX "movimiento_comercio_id_producto_id_fecha_id_idx" ON "movimiento"("comercio_id", "producto_id", "fecha" DESC, "id" DESC);

-- CreateIndex
CREATE UNIQUE INDEX "movimiento_comercio_id_clave_idempotencia_key" ON "movimiento"("comercio_id", "clave_idempotencia");

-- AddForeignKey
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_corrige_a_id_fkey" FOREIGN KEY ("corrige_a_id") REFERENCES "movimiento"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_anulado_por_id_fkey" FOREIGN KEY ("anulado_por_id") REFERENCES "movimiento"("id") ON DELETE SET NULL ON UPDATE CASCADE;


-- ---------------------------------------------------------------------------
-- Reglas de integridad que Prisma no modela (design D1):
-- un movimiento siempre mueve stock, y el stock nunca queda negativo.
-- ---------------------------------------------------------------------------
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_efecto_stock_check" CHECK ("efecto_stock" <> 0);
ALTER TABLE "movimiento" ADD CONSTRAINT "movimiento_stock_resultante_check" CHECK ("stock_resultante" >= 0);
ALTER TABLE "producto" ADD CONSTRAINT "producto_stock_actual_check" CHECK ("stock_actual" >= 0);

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "movimiento" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "movimiento" FORCE ROW LEVEL SECURITY;
CREATE POLICY movimiento_tenant ON "movimiento"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY movimiento_sistema ON "movimiento"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- ---------------------------------------------------------------------------
-- Inmutabilidad (RN-07) garantizada por la base (design D2): la API sólo inserta
-- y marca el original como anulado. Los privilegios por defecto ya dieron
-- SELECT/INSERT/UPDATE/DELETE; se recorta a lo necesario.
-- ---------------------------------------------------------------------------
GRANT SELECT, INSERT ON "movimiento" TO app_api;
REVOKE UPDATE, DELETE ON "movimiento" FROM app_api;
GRANT UPDATE ("anulado_por_id") ON "movimiento" TO app_api;

-- ---------------------------------------------------------------------------
-- Backfill (design D6): los productos creados antes de HU-10 reciben su
-- INGRESO de stock inicial, con la fecha del alta y el dueño más antiguo.
-- ---------------------------------------------------------------------------
INSERT INTO "movimiento" ("id", "comercio_id", "producto_id", "usuario_id", "tipo", "cantidad", "efecto_stock", "stock_resultante", "motivo", "fecha", "creado_en")
SELECT gen_random_uuid(), p."comercio_id", p."id", u."id", 'INGRESO', p."stock_actual", p."stock_actual", p."stock_actual", 'STOCK_INICIAL', p."creado_en", CURRENT_TIMESTAMP
FROM "producto" p
JOIN LATERAL (
  SELECT "id" FROM "usuario"
  WHERE "comercio_id" = p."comercio_id" AND "rol" = 'DUENIO' AND "activo"
  ORDER BY "creado_en" LIMIT 1
) u ON true
WHERE p."stock_actual" > 0
  AND NOT EXISTS (SELECT 1 FROM "movimiento" m WHERE m."producto_id" = p."id");
-- ===== 20260923_suppliers_price_lists =====
-- CreateEnum
CREATE TYPE "origen_precio" AS ENUM ('MANUAL', 'IMPORT');

-- AlterTable
ALTER TABLE "producto" ADD COLUMN     "proveedor_principal_id" UUID;

-- CreateTable
CREATE TABLE "proveedor" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "nombre" VARCHAR(120) NOT NULL,
    "nombre_normalizado" VARCHAR(120) NOT NULL,
    "contacto" VARCHAR(120),
    "email" VARCHAR(254),
    "telefono" VARCHAR(40),
    "cuit" VARCHAR(13),
    "lead_time_dias" INTEGER NOT NULL DEFAULT 7,
    "confiabilidad" SMALLINT NOT NULL DEFAULT 3,
    "notas" VARCHAR(500),
    "activo" BOOLEAN NOT NULL DEFAULT true,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "proveedor_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "precio_proveedor" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "proveedor_id" UUID NOT NULL,
    "costo_neto" DECIMAL(14,2) NOT NULL,
    "vigente_desde" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "origen" "origen_precio" NOT NULL,
    "lote_id" UUID,
    "usuario_id" UUID NOT NULL,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "precio_proveedor_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "proveedor_comercio_id_activo_nombre_idx" ON "proveedor"("comercio_id", "activo", "nombre");

-- CreateIndex
CREATE UNIQUE INDEX "proveedor_comercio_id_nombre_normalizado_key" ON "proveedor"("comercio_id", "nombre_normalizado");

-- CreateIndex
CREATE INDEX "precio_proveedor_comercio_id_proveedor_id_producto_id_vigen_idx" ON "precio_proveedor"("comercio_id", "proveedor_id", "producto_id", "vigente_desde" DESC, "creado_en" DESC);

-- CreateIndex
CREATE INDEX "precio_proveedor_comercio_id_producto_id_vigente_desde_id_idx" ON "precio_proveedor"("comercio_id", "producto_id", "vigente_desde" DESC, "id" DESC);

-- CreateIndex
CREATE INDEX "producto_proveedor_principal_id_idx" ON "producto"("proveedor_principal_id");

-- AddForeignKey
ALTER TABLE "producto" ADD CONSTRAINT "producto_proveedor_principal_id_fkey" FOREIGN KEY ("proveedor_principal_id") REFERENCES "proveedor"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "proveedor" ADD CONSTRAINT "proveedor_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "precio_proveedor" ADD CONSTRAINT "precio_proveedor_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "precio_proveedor" ADD CONSTRAINT "precio_proveedor_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "precio_proveedor" ADD CONSTRAINT "precio_proveedor_proveedor_id_fkey" FOREIGN KEY ("proveedor_id") REFERENCES "proveedor"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "precio_proveedor" ADD CONSTRAINT "precio_proveedor_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;


-- ---------------------------------------------------------------------------
-- Reglas de integridad que Prisma no modela (design D1, D2).
-- ---------------------------------------------------------------------------
ALTER TABLE "proveedor" ADD CONSTRAINT "proveedor_lead_time_dias_check" CHECK ("lead_time_dias" >= 0);
ALTER TABLE "proveedor" ADD CONSTRAINT "proveedor_confiabilidad_check" CHECK ("confiabilidad" BETWEEN 1 AND 5);
ALTER TABLE "precio_proveedor" ADD CONSTRAINT "precio_proveedor_costo_neto_check" CHECK ("costo_neto" >= 0);

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "proveedor" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "proveedor" FORCE ROW LEVEL SECURITY;
CREATE POLICY proveedor_tenant ON "proveedor"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY proveedor_sistema ON "proveedor"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

ALTER TABLE "precio_proveedor" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "precio_proveedor" FORCE ROW LEVEL SECURITY;
CREATE POLICY precio_proveedor_tenant ON "precio_proveedor"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY precio_proveedor_sistema ON "precio_proveedor"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- ---------------------------------------------------------------------------
-- Historial de costos de sólo inserción (RN-08, ADR 0007): como `movimiento`.
-- ---------------------------------------------------------------------------
GRANT SELECT, INSERT ON "precio_proveedor" TO app_api;
REVOKE UPDATE, DELETE ON "precio_proveedor" FROM app_api;
-- ===== 20260924_operating_expenses =====
-- CreateEnum
CREATE TYPE "tipo_gasto" AS ENUM ('FIJO', 'VARIABLE');

-- CreateEnum
CREATE TYPE "periodicidad_gasto" AS ENUM ('UNICO', 'MENSUAL', 'ANUAL');

-- CreateTable
CREATE TABLE "gasto" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "concepto" VARCHAR(120) NOT NULL,
    "tipo" "tipo_gasto" NOT NULL,
    "importe" DECIMAL(14,2) NOT NULL,
    "periodo" DATE NOT NULL,
    "periodicidad" "periodicidad_gasto" NOT NULL,
    "fin" DATE,
    "notas" VARCHAR(300),
    "usuario_id" UUID NOT NULL,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "gasto_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "gasto_comercio_id_periodo_idx" ON "gasto"("comercio_id", "periodo");

-- AddForeignKey
ALTER TABLE "gasto" ADD CONSTRAINT "gasto_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "gasto" ADD CONSTRAINT "gasto_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;


-- ---------------------------------------------------------------------------
-- Reglas de integridad que Prisma no modela (design D1).
-- ---------------------------------------------------------------------------
ALTER TABLE "gasto" ADD CONSTRAINT "gasto_importe_check" CHECK ("importe" > 0);
ALTER TABLE "gasto" ADD CONSTRAINT "gasto_fin_check" CHECK ("fin" IS NULL OR "fin" >= "periodo");

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "gasto" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "gasto" FORCE ROW LEVEL SECURITY;
CREATE POLICY gasto_tenant ON "gasto"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY gasto_sistema ON "gasto"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
-- ===== 20260925_restock_alerts =====
-- CreateEnum
CREATE TYPE "estado_alerta" AS ENUM ('ACTIVA', 'POSPUESTA', 'ATENDIDA', 'RESUELTA');

-- CreateEnum
CREATE TYPE "severidad_alerta" AS ENUM ('PROXIMA', 'CRITICA');

-- AlterTable: umbral de alerta por producto (HU-06 criterio 4) y marca del último cálculo.
ALTER TABLE "producto" ADD COLUMN "dias_anticipacion_alerta" SMALLINT NOT NULL DEFAULT 3;
ALTER TABLE "comercio" ADD COLUMN "alertas_calculadas_en" TIMESTAMPTZ(3);

-- CreateTable
CREATE TABLE "alerta" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "estado" "estado_alerta" NOT NULL DEFAULT 'ACTIVA',
    "severidad" "severidad_alerta" NOT NULL,
    "stock" INTEGER NOT NULL,
    "velocidad_diaria" DECIMAL(10,3) NOT NULL,
    "dias_cobertura" INTEGER,
    "punto_reposicion" INTEGER NOT NULL,
    "umbral" INTEGER NOT NULL,
    "lead_time_dias" INTEGER NOT NULL,
    "dias_anticipacion" INTEGER NOT NULL,
    "cantidad_sugerida" INTEGER NOT NULL,
    "generada_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizada_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "pospuesta_hasta" TIMESTAMPTZ(3),
    "atendida_en" TIMESTAMPTZ(3),
    "resuelta_en" TIMESTAMPTZ(3),
    "notificada_en" TIMESTAMPTZ(3),

    CONSTRAINT "alerta_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "alerta_comercio_id_estado_dias_cobertura_idx" ON "alerta"("comercio_id", "estado", "dias_cobertura");

-- CreateIndex
CREATE INDEX "alerta_producto_id_idx" ON "alerta"("producto_id");

-- AddForeignKey
ALTER TABLE "alerta" ADD CONSTRAINT "alerta_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "alerta" ADD CONSTRAINT "alerta_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE CASCADE ON UPDATE CASCADE;


-- ---------------------------------------------------------------------------
-- Reglas de integridad que Prisma no modela (design D2).
-- ---------------------------------------------------------------------------
ALTER TABLE "producto" ADD CONSTRAINT "producto_dias_anticipacion_alerta_check"
  CHECK ("dias_anticipacion_alerta" BETWEEN 0 AND 90);
ALTER TABLE "alerta" ADD CONSTRAINT "alerta_cifras_check"
  CHECK ("stock" >= 0 AND "velocidad_diaria" >= 0 AND "punto_reposicion" >= 0 AND "umbral" >= 0
         AND "lead_time_dias" >= 0 AND "dias_anticipacion" BETWEEN 0 AND 90 AND "cantidad_sugerida" >= 0);
-- A lo sumo una alerta abierta por producto.
CREATE UNIQUE INDEX "alerta_producto_abierta_uidx" ON "alerta"("producto_id")
  WHERE "estado" IN ('ACTIVA', 'POSPUESTA');

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "alerta" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "alerta" FORCE ROW LEVEL SECURITY;
CREATE POLICY alerta_tenant ON "alerta"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY alerta_sistema ON "alerta"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- El historial de alertas no se borra: se cierra con estado RESUELTA o ATENDIDA.
GRANT SELECT, INSERT, UPDATE ON "alerta" TO app_api;
REVOKE DELETE ON "alerta" FROM app_api;
-- ===== 20260926_purchase_orders =====
-- CreateEnum
CREATE TYPE "estado_orden_compra" AS ENUM ('BORRADOR', 'CONFIRMADA', 'ENVIADA', 'CANCELADA');

-- CreateEnum
CREATE TYPE "motivo_no_envio" AS ENUM ('SIN_EMAIL', 'ENVIO_FALLIDO');

-- CreateTable: orden de compra en modo copiloto (HU-07, RN-06). Se cancela, no se borra.
CREATE TABLE "orden_compra" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "numero" INTEGER NOT NULL,
    "proveedor_id" UUID NOT NULL,
    "estado" "estado_orden_compra" NOT NULL DEFAULT 'BORRADOR',
    "asunto" VARCHAR(200) NOT NULL,
    "texto" TEXT NOT NULL,
    "texto_editado" BOOLEAN NOT NULL DEFAULT false,
    "notas" VARCHAR(500),
    "total_neto" DECIMAL(14,2) NOT NULL DEFAULT 0,
    "motivo_no_envio" "motivo_no_envio",
    "creada_por_id" UUID NOT NULL,
    "confirmada_por_id" UUID,
    "confirmada_en" TIMESTAMPTZ(3),
    "enviada_en" TIMESTAMPTZ(3),
    "enviada_a" VARCHAR(254),
    "cancelada_en" TIMESTAMPTZ(3),
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "orden_compra_pkey" PRIMARY KEY ("id")
);

-- CreateTable: ítems con cantidad y costo neto al momento (snapshot).
CREATE TABLE "orden_compra_item" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "orden_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "alerta_id" UUID,
    "cantidad" INTEGER NOT NULL,
    "costo_unitario_neto" DECIMAL(14,2),

    CONSTRAINT "orden_compra_item_pkey" PRIMARY KEY ("id")
);

-- AlterTable: la alerta recuerda qué orden la atendió.
ALTER TABLE "alerta" ADD COLUMN "orden_compra_id" UUID;

-- CreateIndex
CREATE UNIQUE INDEX "orden_compra_comercio_id_numero_key" ON "orden_compra"("comercio_id", "numero");
CREATE INDEX "orden_compra_comercio_id_creado_en_id_idx" ON "orden_compra"("comercio_id", "creado_en" DESC, "id" DESC);
CREATE INDEX "orden_compra_comercio_id_estado_idx" ON "orden_compra"("comercio_id", "estado");
CREATE INDEX "orden_compra_proveedor_id_idx" ON "orden_compra"("proveedor_id");
CREATE UNIQUE INDEX "orden_compra_item_orden_id_producto_id_key" ON "orden_compra_item"("orden_id", "producto_id");
CREATE INDEX "orden_compra_item_comercio_id_producto_id_idx" ON "orden_compra_item"("comercio_id", "producto_id");
CREATE INDEX "alerta_orden_compra_id_idx" ON "alerta"("orden_compra_id");

-- AddForeignKey
ALTER TABLE "orden_compra" ADD CONSTRAINT "orden_compra_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "orden_compra" ADD CONSTRAINT "orden_compra_proveedor_id_fkey" FOREIGN KEY ("proveedor_id") REFERENCES "proveedor"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "orden_compra" ADD CONSTRAINT "orden_compra_creada_por_id_fkey" FOREIGN KEY ("creada_por_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "orden_compra" ADD CONSTRAINT "orden_compra_confirmada_por_id_fkey" FOREIGN KEY ("confirmada_por_id") REFERENCES "usuario"("id") ON DELETE SET NULL ON UPDATE CASCADE;
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_orden_id_fkey" FOREIGN KEY ("orden_id") REFERENCES "orden_compra"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_alerta_id_fkey" FOREIGN KEY ("alerta_id") REFERENCES "alerta"("id") ON DELETE SET NULL ON UPDATE CASCADE;
ALTER TABLE "alerta" ADD CONSTRAINT "alerta_orden_compra_id_fkey" FOREIGN KEY ("orden_compra_id") REFERENCES "orden_compra"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- ---------------------------------------------------------------------------
-- Reglas de integridad que Prisma no modela (design D2).
-- ---------------------------------------------------------------------------
ALTER TABLE "orden_compra" ADD CONSTRAINT "orden_compra_numero_check" CHECK ("numero" > 0);
ALTER TABLE "orden_compra" ADD CONSTRAINT "orden_compra_total_check" CHECK ("total_neto" >= 0);
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_cantidad_check" CHECK ("cantidad" > 0);
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_costo_check"
  CHECK ("costo_unitario_neto" IS NULL OR "costo_unitario_neto" >= 0);

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "orden_compra" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "orden_compra" FORCE ROW LEVEL SECURITY;
CREATE POLICY orden_compra_tenant ON "orden_compra"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY orden_compra_sistema ON "orden_compra"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

ALTER TABLE "orden_compra_item" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "orden_compra_item" FORCE ROW LEVEL SECURITY;
CREATE POLICY orden_compra_item_tenant ON "orden_compra_item"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY orden_compra_item_sistema ON "orden_compra_item"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- Las órdenes no se borran (se cancelan); los ítems de un borrador sí se reemplazan.
GRANT SELECT, INSERT, UPDATE ON "orden_compra" TO app_api;
REVOKE DELETE ON "orden_compra" FROM app_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON "orden_compra_item" TO app_api;
-- ===== 20260927_weekly_reports =====
-- CreateEnum
CREATE TYPE "motivo_no_envio_reporte" AS ENUM ('SIN_PROVEEDOR', 'ENVIO_FALLIDO', 'SIN_DESTINATARIOS');

-- AlterTable: ajustes del reporte semanal por comercio (HU-09).
ALTER TABLE "comercio" ADD COLUMN "reportes_activos" BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE "comercio" ADD COLUMN "reportes_destinatarios" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[];

-- CreateTable: un reporte por comercio y semana ISO, con el contenido tal como se envió (design D2).
CREATE TABLE "reporte_semanal" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "semana" VARCHAR(8) NOT NULL,
    "desde" TIMESTAMPTZ(3) NOT NULL,
    "hasta" TIMESTAMPTZ(3) NOT NULL,
    "contenido" JSONB NOT NULL,
    "destinatarios" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    "enviado_en" TIMESTAMPTZ(3),
    "motivo_no_envio" "motivo_no_envio_reporte",
    "generado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "reporte_semanal_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "reporte_semanal_comercio_id_semana_key" ON "reporte_semanal"("comercio_id", "semana");
CREATE INDEX "reporte_semanal_comercio_id_semana_idx" ON "reporte_semanal"("comercio_id", "semana" DESC);

-- AddForeignKey
ALTER TABLE "reporte_semanal" ADD CONSTRAINT "reporte_semanal_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- Integridad que Prisma no modela.
ALTER TABLE "reporte_semanal" ADD CONSTRAINT "reporte_semanal_semana_check"
  CHECK ("semana" ~ '^[0-9]{4}-W[0-9]{2}$');
ALTER TABLE "reporte_semanal" ADD CONSTRAINT "reporte_semanal_rango_check" CHECK ("hasta" > "desde");

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "reporte_semanal" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "reporte_semanal" FORCE ROW LEVEL SECURITY;
CREATE POLICY reporte_semanal_tenant ON "reporte_semanal"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY reporte_semanal_sistema ON "reporte_semanal"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- El historial de reportes no se borra.
GRANT SELECT, INSERT, UPDATE ON "reporte_semanal" TO app_api;
REVOKE DELETE ON "reporte_semanal" FROM app_api;
-- ===== 20260929_inflation_insights =====
-- CreateEnum
CREATE TYPE "serie_indicador" AS ENUM ('IPC_GENERAL', 'IPC_BIENES', 'INFLACION_MENSUAL', 'INFLACION_INTERANUAL', 'USD_MINORISTA');
CREATE TYPE "origen_precio_venta" AS ENUM ('ALTA', 'EDICION', 'IMPORT', 'INICIAL');

-- CreateTable: indicadores económicos oficiales (HU-15). Dato público de referencia, igual para
-- todos los comercios: es la única tabla sin `comercio_id` (design D2, ADR 0014).
CREATE TABLE "indicador_economico" (
    "id" UUID NOT NULL,
    "serie" "serie_indicador" NOT NULL,
    "fecha" DATE NOT NULL,
    "valor" DECIMAL(18,4) NOT NULL,
    "fuente" VARCHAR(40) NOT NULL,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "indicador_economico_pkey" PRIMARY KEY ("id")
);

-- CreateTable: última consulta a cada fuente, para no llamarlas en cada pedido (design D4).
CREATE TABLE "indicador_actualizacion" (
    "fuente" VARCHAR(40) NOT NULL,
    "actualizado_en" TIMESTAMPTZ(3),
    "intentado_en" TIMESTAMPTZ(3),
    "ultimo_error" VARCHAR(300),

    CONSTRAINT "indicador_actualizacion_pkey" PRIMARY KEY ("fuente")
);

-- CreateTable: historial de precios de venta, sólo inserción (design D2, D5).
CREATE TABLE "precio_venta_historial" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "precio_venta" DECIMAL(14,2) NOT NULL,
    "alicuota_iva" DECIMAL(5,2) NOT NULL,
    "vigente_desde" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "origen" "origen_precio_venta" NOT NULL,
    "usuario_id" UUID,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "precio_venta_historial_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "indicador_economico_serie_fecha_key" ON "indicador_economico"("serie", "fecha");
CREATE INDEX "indicador_economico_serie_fecha_idx" ON "indicador_economico"("serie", "fecha" DESC);
CREATE INDEX "precio_venta_historial_comercio_id_producto_id_vigente_desd_idx" ON "precio_venta_historial"("comercio_id", "producto_id", "vigente_desde" DESC, "id" DESC);

-- AddForeignKey
ALTER TABLE "precio_venta_historial" ADD CONSTRAINT "precio_venta_historial_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "precio_venta_historial" ADD CONSTRAINT "precio_venta_historial_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "precio_venta_historial" ADD CONSTRAINT "precio_venta_historial_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- Integridad que Prisma no modela.
ALTER TABLE "precio_venta_historial" ADD CONSTRAINT "precio_venta_historial_precio_venta_check" CHECK ("precio_venta" >= 0);

-- ---------------------------------------------------------------------------
-- Relleno inicial del historial (design D2): cada cambio de precio observado en las ventas ya
-- registradas y, si difiere del último observado, el precio actual del producto.
-- ---------------------------------------------------------------------------
INSERT INTO "precio_venta_historial" ("id", "comercio_id", "producto_id", "precio_venta", "alicuota_iva", "vigente_desde", "origen")
SELECT gen_random_uuid(), p."comercio_id", p."id", v."precio", p."alicuota_iva", v."fecha", 'INICIAL'
FROM (
  SELECT m."producto_id", m."precio_unitario" AS "precio", m."fecha",
         lag(m."precio_unitario") OVER (PARTITION BY m."producto_id" ORDER BY m."fecha", m."creado_en") AS "anterior"
  FROM "movimiento" m
  WHERE m."tipo" = 'VENTA' AND m."precio_unitario" IS NOT NULL
) v
JOIN "producto" p ON p."id" = v."producto_id"
WHERE v."anterior" IS NULL OR v."anterior" <> v."precio";

INSERT INTO "precio_venta_historial" ("id", "comercio_id", "producto_id", "precio_venta", "alicuota_iva", "vigente_desde", "origen")
SELECT gen_random_uuid(), p."comercio_id", p."id", p."precio_venta", p."alicuota_iva",
       CASE WHEN u."vigente_desde" IS NULL THEN p."creado_en"
            ELSE GREATEST(p."actualizado_en", u."vigente_desde" + interval '1 second') END,
       'INICIAL'
FROM "producto" p
LEFT JOIN LATERAL (
  SELECT h."precio_venta", h."vigente_desde" FROM "precio_venta_historial" h
  WHERE h."producto_id" = p."id"
  ORDER BY h."vigente_desde" DESC LIMIT 1
) u ON true
WHERE u."precio_venta" IS NULL OR u."precio_venta" <> p."precio_venta";

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "precio_venta_historial" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "precio_venta_historial" FORCE ROW LEVEL SECURITY;
CREATE POLICY precio_venta_historial_tenant ON "precio_venta_historial"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY precio_venta_historial_sistema ON "precio_venta_historial"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- Historial de sólo inserción, como `precio_proveedor`.
GRANT SELECT, INSERT ON "precio_venta_historial" TO app_api;
REVOKE UPDATE, DELETE ON "precio_venta_historial" FROM app_api;

-- Tablas de referencia: cualquiera las lee, sólo el contexto de sistema las escribe.
ALTER TABLE "indicador_economico" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "indicador_economico" FORCE ROW LEVEL SECURITY;
CREATE POLICY indicador_economico_lectura ON "indicador_economico"
  FOR SELECT USING (true);
CREATE POLICY indicador_economico_sistema ON "indicador_economico"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

ALTER TABLE "indicador_actualizacion" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "indicador_actualizacion" FORCE ROW LEVEL SECURITY;
CREATE POLICY indicador_actualizacion_lectura ON "indicador_actualizacion"
  FOR SELECT USING (true);
CREATE POLICY indicador_actualizacion_sistema ON "indicador_actualizacion"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

GRANT SELECT, INSERT, UPDATE ON "indicador_economico" TO app_api;
REVOKE DELETE ON "indicador_economico" FROM app_api;
GRANT SELECT, INSERT, UPDATE ON "indicador_actualizacion" TO app_api;
REVOKE DELETE ON "indicador_actualizacion" FROM app_api;
-- ===== 20260930_purchase_orders_whatsapp =====
-- CreateEnum: canal por el que sale una orden (HU-16). OTRO es "la envié por mi cuenta".
CREATE TYPE "canal_envio" AS ENUM ('EMAIL', 'WHATSAPP', 'OTRO');

-- AlterTable: canal preferido del proveedor; NULL es automático.
ALTER TABLE "proveedor" ADD COLUMN "canal_preferido" "canal_envio";
ALTER TABLE "proveedor" ADD CONSTRAINT "proveedor_canal_preferido_check"
  CHECK ("canal_preferido" IS NULL OR "canal_preferido" <> 'OTRO');

-- AlterTable: canal con el que se confirmó o envió la orden.
ALTER TABLE "orden_compra" ADD COLUMN "canal" "canal_envio";

-- Las órdenes ya enviadas salieron por correo: era el único canal.
UPDATE "orden_compra" SET "canal" = 'EMAIL' WHERE "estado" = 'ENVIADA';
-- ===== 20261001_bulk_repricing =====
-- AlterEnum: origen de las filas del historial que deja una remarcación en lote (HU-17).
-- Sólo se agrega el valor: PostgreSQL no deja usarlo en la misma transacción que lo crea.
ALTER TYPE "origen_precio_venta" ADD VALUE 'REMARCACION';

-- CreateEnum
CREATE TYPE "criterio_remarcacion" AS ENUM ('INFLACION', 'MARGEN', 'PORCENTAJE', 'MARGEN_OBJETIVO');

-- CreateTable: una remarcación aplicada, con su criterio y quién la hizo (design D2).
CREATE TABLE "remarcacion" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "usuario_id" UUID NOT NULL,
    "criterio" "criterio_remarcacion" NOT NULL,
    "parametros" JSONB NOT NULL DEFAULT '{}',
    "cantidad" INTEGER NOT NULL,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "revertido_en" TIMESTAMPTZ(3),
    "revertido_por_id" UUID,
    "revertidos" INTEGER,
    "omitidos" INTEGER,

    CONSTRAINT "remarcacion_pkey" PRIMARY KEY ("id")
);

-- CreateTable: precio anterior y nuevo de cada producto del lote.
CREATE TABLE "remarcacion_item" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "remarcacion_id" UUID NOT NULL,
    "producto_id" UUID NOT NULL,
    "precio_anterior" DECIMAL(14,2) NOT NULL,
    "precio_nuevo" DECIMAL(14,2) NOT NULL,
    "revertido" BOOLEAN NOT NULL DEFAULT false,

    CONSTRAINT "remarcacion_item_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "remarcacion_comercio_id_creado_en_id_idx" ON "remarcacion"("comercio_id", "creado_en" DESC, "id" DESC);
CREATE UNIQUE INDEX "remarcacion_item_remarcacion_id_producto_id_key" ON "remarcacion_item"("remarcacion_id", "producto_id");
CREATE INDEX "remarcacion_item_comercio_id_producto_id_idx" ON "remarcacion_item"("comercio_id", "producto_id");

-- AddForeignKey
ALTER TABLE "remarcacion" ADD CONSTRAINT "remarcacion_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "remarcacion" ADD CONSTRAINT "remarcacion_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "remarcacion" ADD CONSTRAINT "remarcacion_revertido_por_id_fkey" FOREIGN KEY ("revertido_por_id") REFERENCES "usuario"("id") ON DELETE SET NULL ON UPDATE CASCADE;
ALTER TABLE "remarcacion_item" ADD CONSTRAINT "remarcacion_item_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "remarcacion_item" ADD CONSTRAINT "remarcacion_item_remarcacion_id_fkey" FOREIGN KEY ("remarcacion_id") REFERENCES "remarcacion"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "remarcacion_item" ADD CONSTRAINT "remarcacion_item_producto_id_fkey" FOREIGN KEY ("producto_id") REFERENCES "producto"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- Integridad que Prisma no modela.
ALTER TABLE "remarcacion" ADD CONSTRAINT "remarcacion_cantidad_check" CHECK ("cantidad" > 0);
ALTER TABLE "remarcacion_item" ADD CONSTRAINT "remarcacion_item_precios_check"
  CHECK ("precio_anterior" >= 0 AND "precio_nuevo" > 0 AND "precio_nuevo" <> "precio_anterior");

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "remarcacion" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "remarcacion" FORCE ROW LEVEL SECURITY;
CREATE POLICY remarcacion_tenant ON "remarcacion"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY remarcacion_sistema ON "remarcacion"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

ALTER TABLE "remarcacion_item" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "remarcacion_item" FORCE ROW LEVEL SECURITY;
CREATE POLICY remarcacion_item_tenant ON "remarcacion_item"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY remarcacion_item_sistema ON "remarcacion_item"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- Los lotes se actualizan al deshacer y no se borran.
GRANT SELECT, INSERT, UPDATE ON "remarcacion" TO app_api;
REVOKE DELETE ON "remarcacion" FROM app_api;
GRANT SELECT, INSERT, UPDATE ON "remarcacion_item" TO app_api;
REVOKE DELETE ON "remarcacion_item" FROM app_api;
-- ===== 20261002_ai_assistant =====
-- CreateEnum: quién escribió cada mensaje de una conversación con el asistente (HU-08).
CREATE TYPE "rol_mensaje" AS ENUM ('USUARIO', 'ASISTENTE');

-- CreateTable: una conversación de un usuario con el asistente (design D5).
CREATE TABLE "conversacion" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "usuario_id" UUID NOT NULL,
    "titulo" VARCHAR(80) NOT NULL,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "actualizado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "conversacion_pkey" PRIMARY KEY ("id")
);

-- CreateTable: mensajes del usuario y del asistente, con las consultas que hizo y lo que dejó preparado.
CREATE TABLE "mensaje_asistente" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "conversacion_id" UUID NOT NULL,
    "rol" "rol_mensaje" NOT NULL,
    "contenido" TEXT NOT NULL,
    "fuentes" JSONB NOT NULL DEFAULT '[]',
    "acciones" JSONB NOT NULL DEFAULT '[]',
    "modelo" VARCHAR(80),
    "tokens_entrada" INTEGER,
    "tokens_salida" INTEGER,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "mensaje_asistente_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "conversacion_comercio_id_usuario_id_actualizado_en_id_idx" ON "conversacion"("comercio_id", "usuario_id", "actualizado_en" DESC, "id" DESC);
CREATE INDEX "mensaje_asistente_comercio_id_conversacion_id_creado_en_id_idx" ON "mensaje_asistente"("comercio_id", "conversacion_id", "creado_en", "id");
-- Para contar los mensajes del día de un comercio (límite diario, design D6).
CREATE INDEX "mensaje_asistente_comercio_id_rol_creado_en_idx" ON "mensaje_asistente"("comercio_id", "rol", "creado_en");

-- AddForeignKey
ALTER TABLE "conversacion" ADD CONSTRAINT "conversacion_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "conversacion" ADD CONSTRAINT "conversacion_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "mensaje_asistente" ADD CONSTRAINT "mensaje_asistente_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "mensaje_asistente" ADD CONSTRAINT "mensaje_asistente_conversacion_id_fkey" FOREIGN KEY ("conversacion_id") REFERENCES "conversacion"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- Integridad que Prisma no modela.
ALTER TABLE "conversacion" ADD CONSTRAINT "conversacion_titulo_check" CHECK (length(btrim("titulo")) > 0);
ALTER TABLE "mensaje_asistente" ADD CONSTRAINT "mensaje_asistente_contenido_check" CHECK (length("contenido") > 0);
ALTER TABLE "mensaje_asistente" ADD CONSTRAINT "mensaje_asistente_tokens_check"
  CHECK (("tokens_entrada" IS NULL OR "tokens_entrada" >= 0) AND ("tokens_salida" IS NULL OR "tokens_salida" >= 0));

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- RLS aísla comercios; que cada usuario vea sólo sus conversaciones lo filtra el servicio.
-- ---------------------------------------------------------------------------
ALTER TABLE "conversacion" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "conversacion" FORCE ROW LEVEL SECURITY;
CREATE POLICY conversacion_tenant ON "conversacion"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY conversacion_sistema ON "conversacion"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

ALTER TABLE "mensaje_asistente" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "mensaje_asistente" FORCE ROW LEVEL SECURITY;
CREATE POLICY mensaje_asistente_tenant ON "mensaje_asistente"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY mensaje_asistente_sistema ON "mensaje_asistente"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- La conversación se actualiza con cada mensaje (actualizado_en) y no se borra.
GRANT SELECT, INSERT, UPDATE ON "conversacion" TO app_api;
REVOKE DELETE ON "conversacion" FROM app_api;
-- Los mensajes son de sólo inserción.
GRANT SELECT, INSERT ON "mensaje_asistente" TO app_api;
REVOKE UPDATE, DELETE ON "mensaje_asistente" FROM app_api;
-- ===== 20261003_subscription_plans =====
-- CreateTable: historial de cambios de plan del comercio (HU-14, design D5). Sólo inserción.
-- Los cambios hechos a mano en la base antes de esta migración no tienen registro.
CREATE TABLE "cambio_plan" (
    "id" UUID NOT NULL,
    "comercio_id" UUID NOT NULL,
    "usuario_id" UUID NOT NULL,
    "plan_anterior" "plan" NOT NULL,
    "plan_nuevo" "plan" NOT NULL,
    "creado_en" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "cambio_plan_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "cambio_plan_comercio_id_creado_en_id_idx" ON "cambio_plan"("comercio_id", "creado_en" DESC, "id" DESC);

-- AddForeignKey
ALTER TABLE "cambio_plan" ADD CONSTRAINT "cambio_plan_comercio_id_fkey" FOREIGN KEY ("comercio_id") REFERENCES "comercio"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "cambio_plan" ADD CONSTRAINT "cambio_plan_usuario_id_fkey" FOREIGN KEY ("usuario_id") REFERENCES "usuario"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- Integridad que Prisma no modela: un cambio siempre pasa de un plan a otro distinto.
ALTER TABLE "cambio_plan" ADD CONSTRAINT "cambio_plan_distintos_check" CHECK ("plan_anterior" <> "plan_nuevo");

-- ---------------------------------------------------------------------------
-- Row Level Security (checklist de docs/runbooks/rls.md).
-- ---------------------------------------------------------------------------
ALTER TABLE "cambio_plan" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "cambio_plan" FORCE ROW LEVEL SECURITY;
CREATE POLICY cambio_plan_tenant ON "cambio_plan"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY cambio_plan_sistema ON "cambio_plan"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());

-- El historial no se modifica ni se borra.
GRANT SELECT, INSERT ON "cambio_plan" TO app_api;
REVOKE UPDATE, DELETE ON "cambio_plan" FROM app_api;
-- ===== 20261004_stockout_losses =====
-- CreateIndex: movimientos por comercio en el orden en que cambió el stock (HU-18, design D2).
-- Permite leer los últimos 90 días ordenados por creado_en sin recorrer el historial.
CREATE INDEX "movimiento_comercio_id_creado_en_id_idx" ON "movimiento"("comercio_id", "creado_en", "id");
-- ===== 20261221_sale_cost_snapshot =====
-- Costo e IVA vigentes al vender (stock-movements, CP-10.10). Sólo en VENTA; las ventas anteriores
-- quedan en NULL: no se inventa un valor. Permisos y RLS: los de la tabla, sin cambios.
ALTER TABLE "movimiento" ADD COLUMN "costo_unitario" DECIMAL(14,2),
                         ADD COLUMN "alicuota_iva" DECIMAL(5,2);
-- ===== 20261222_purchase_order_reception =====
-- Recepción de órdenes de compra (HU-07): cada entrega registra el INGRESO y suma lo recibido.
-- Permisos y RLS: los de las tablas, sin cambios.
ALTER TYPE "estado_orden_compra" ADD VALUE 'RECIBIDA' BEFORE 'CANCELADA';

ALTER TABLE "orden_compra" ADD COLUMN "recibida_en" TIMESTAMPTZ(3);
ALTER TABLE "orden_compra_item" ADD COLUMN "cantidad_recibida" INTEGER NOT NULL DEFAULT 0;
ALTER TABLE "orden_compra_item" ADD CONSTRAINT "orden_compra_item_cantidad_recibida_check"
  CHECK ("cantidad_recibida" >= 0);
-- ===== 20261223_tiendanube =====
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
