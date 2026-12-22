import { z } from 'zod';

// ---------------------------------------------------------------------------
// Tiendas online — HU-20 (RF-21): Tienda Nube, Mercado Libre y WooCommerce
// ---------------------------------------------------------------------------

export const PLATAFORMAS = ['tiendanube', 'mercadolibre', 'woocommerce'] as const;
export const PlataformaSchema = z.enum(PLATAFORMAS);
export type Plataforma = z.infer<typeof PlataformaSchema>;
export const ETIQUETA_PLATAFORMA: Record<Plataforma, string> = {
  tiendanube: 'Tienda Nube',
  mercadolibre: 'Mercado Libre',
  woocommerce: 'WooCommerce',
};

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

export const TiendaEstadoSchema = z.object({
  plataforma: PlataformaSchema,
  /** false: al servidor le faltan las claves de esa plataforma. */
  configurada: z.boolean(),
  tienda: z
    .object({
      nombre: z.string(),
      conectadaEn: z.string(),
      sincronizadaEn: z.string().nullable(),
      enviaStock: z.boolean(),
      /** Con varios depósitos en la tienda no se envía stock. */
      variosDepositos: z.boolean(),
      /** La plataforma rechazó la conexión: hay que conectar de nuevo. */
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
export type TiendaEstado = z.infer<typeof TiendaEstadoSchema>;

/** Vuelta de Tienda Nube o Mercado Libre después de autorizar. */
export const TiendaVueltaSchema = z.object({
  code: z.string().trim().min(1, 'Falta el código de autorización.').max(500),
  state: z.string().trim().min(1, 'Falta el estado de la autorización.').max(500),
});
export type TiendaVuelta = z.infer<typeof TiendaVueltaSchema>;
