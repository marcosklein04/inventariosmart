-- Costo e IVA vigentes al vender (stock-movements, CP-10.10). Sólo en VENTA; las ventas anteriores
-- quedan en NULL: no se inventa un valor. Permisos y RLS: los de la tabla, sin cambios.
ALTER TABLE "movimiento" ADD COLUMN "costo_unitario" DECIMAL(14,2),
                         ADD COLUMN "alicuota_iva" DECIMAL(5,2);
