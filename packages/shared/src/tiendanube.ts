import { z } from 'zod';

// ---------------------------------------------------------------------------
// Integración con Tienda Nube — HU-20 (RF-21)
// ---------------------------------------------------------------------------

/** Línea de un pedido de la tienda. `precio` es el unitario ya con su parte del descuento. */
export const LineaPedidoTiendaSchema = z.object({
  id: z.string(),
  varianteId: z.string(),
  nombre: z.string(),
  sku: z.string().nullable(),
  cantidad: z.number().int(),
  precio: z.string(),
});
export type LineaPedidoTienda = z.infer<typeof LineaPedidoTiendaSchema>;

/** Pedido que no se pudo registrar y espera al dueño (CP-20.3c). */
export const PedidoTiendaSchema = z.object({
  id: z.uuid(),
  numero: z.string(),
  motivo: z.string().nullable(),
  lineas: z.array(LineaPedidoTiendaSchema),
  creadoEn: z.string(),
});
export type PedidoTienda = z.infer<typeof PedidoTiendaSchema>;

/** Producto cuyo stock es distinto en la tienda. `stockTienda` null: sin límite. */
export const DiferenciaStockSchema = z.object({
  codigo: z.string(),
  nombre: z.string(),
  stockLocal: z.number().int(),
  stockTienda: z.number().int().nullable(),
});
export type DiferenciaStock = z.infer<typeof DiferenciaStockSchema>;

export const TiendaNubeEstadoSchema = z.object({
  /** false: al servidor le faltan las claves de la app de Tienda Nube. */
  configurada: z.boolean(),
  tienda: z
    .object({
      nombre: z.string(),
      conectadaEn: z.string(),
      sincronizadaEn: z.string().nullable(),
      enviaStock: z.boolean(),
      /** Con varios depósitos en la tienda no se envía stock. */
      variosDepositos: z.boolean(),
      /** Tienda Nube rechazó la conexión: hay que conectar de nuevo. */
      sinAcceso: z.boolean(),
    })
    .nullable(),
  vinculados: z.number().int(),
  /** Productos activos sin variante en la tienda. */
  sinVincular: z.number().int(),
  soloEnTienda: z.array(z.string()),
  repetidos: z.array(z.string()),
  diferencias: z.array(DiferenciaStockSchema),
  porRevisar: z.array(PedidoTiendaSchema),
});
export type TiendaNubeEstado = z.infer<typeof TiendaNubeEstadoSchema>;

/** Vuelta de Tienda Nube después de autorizar la app. */
export const TiendaNubeVueltaSchema = z.object({
  code: z.string().trim().min(1, 'Falta el código de autorización.').max(500),
  state: z.string().trim().min(1, 'Falta el estado de la autorización.').max(500),
});
export type TiendaNubeVuelta = z.infer<typeof TiendaNubeVueltaSchema>;
