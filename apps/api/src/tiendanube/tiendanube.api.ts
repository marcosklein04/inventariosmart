import { Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { z } from 'zod';
import type { Env } from '../config/env';

const TIEMPO_MAXIMO_MS = 10_000;
const REINTENTOS_429 = 4;
const POR_PAGINA = 200;
/** Tope de `PATCH /products/stock-price`. */
export const VARIANTES_POR_ENVIO = 50;

/** Tienda Nube rechazó el token (401): la desinstalaron o se conectó de nuevo en otro lado. */
export class SinAccesoError extends Error {}
/** No responde, o respondió algo que no se entiende. */
export class TiendaNubeError extends Error {
  constructor(
    mensaje: string,
    readonly status?: number,
  ) {
    super(mensaje);
  }
}

const Id = z.union([z.string(), z.number()]).transform(String);
const Fecha = z.string().transform((s, ctx) => {
  // Llegan como "+0000", sin los dos puntos.
  const d = new Date(s.replace(/([+-]\d{2})(\d{2})$/, '$1:$2'));
  if (!Number.isNaN(d.getTime())) return d;
  ctx.addIssue({ code: 'custom', message: 'fecha inválida' });
  return z.NEVER;
});

const TokenSchema = z
  .object({ access_token: z.string().min(1), user_id: Id.optional(), store_id: Id.optional() })
  .transform((t, ctx) => {
    const storeId = t.user_id ?? t.store_id;
    if (storeId) return { token: t.access_token, storeId };
    ctx.addIssue({ code: 'custom', message: 'sin tienda' });
    return z.NEVER;
  });

const TiendaSchema = z.object({
  name: z.union([z.string(), z.record(z.string(), z.string().nullable())]).nullish(),
  original_domain: z.string().nullish(),
});

const ProductoTiendaSchema = z.object({
  id: Id,
  variants: z.array(
    z.object({
      id: Id,
      sku: z.string().nullish(),
      stock: z.number().nullish(),
      inventory_levels: z.array(z.unknown()).nullish(),
    }),
  ),
});
export type ProductoTienda = z.infer<typeof ProductoTiendaSchema>;

const PedidoSchema = z.object({
  id: Id,
  number: Id,
  status: z.string(),
  payment_status: z.string(),
  paid_at: Fecha.nullish(),
  created_at: Fecha,
  updated_at: Fecha,
  discount: z.union([z.string(), z.number()]).nullish(),
  products: z.array(
    z.object({
      id: Id,
      variant_id: Id.nullish(),
      name: z.string(),
      sku: z.string().nullish(),
      price: z.union([z.string(), z.number()]),
      quantity: z.union([z.string(), z.number()]),
    }),
  ),
});
export type PedidoTN = z.infer<typeof PedidoSchema>;
/** Sólo lo que se usa: así los datos del comprador ni siquiera llegan. */
const CAMPOS_PEDIDO =
  'id,number,status,payment_status,paid_at,created_at,updated_at,discount,products';

const EnvioSchema = z.array(
  z.object({ variants: z.array(z.object({ id: Id, success: z.boolean() })) }),
);
const AvisosSchema = z.array(z.object({ event: z.string(), url: z.string() }));

export interface Acceso {
  storeId: string;
  token: string;
}

export interface EnvioStock {
  tiendaProductoId: string;
  varianteId: string;
  stock: number;
}

/** Cliente HTTP de Tienda Nube (API 2026-11). No conoce nada del inventario. */
@Injectable()
export class TiendaNubeApi {
  constructor(private readonly config: ConfigService<Env, true>) {}

  urlDeAutorizacion(estado: string): string {
    const app = encodeURIComponent(this.config.get('TIENDANUBE_APP_ID', { infer: true }) ?? '');
    return `${this.apps()}/${app}/authorize?state=${encodeURIComponent(estado)}`;
  }

  async canjearCodigo(code: string): Promise<Acceso> {
    const { datos } = await this.llamar(
      `${this.apps()}/authorize/token`,
      {
        method: 'POST',
        body: JSON.stringify({
          client_id: this.config.get('TIENDANUBE_APP_ID', { infer: true }),
          client_secret: this.config.get('TIENDANUBE_CLIENT_SECRET', { infer: true }),
          grant_type: 'authorization_code',
          code,
        }),
      },
      TokenSchema,
    );
    return datos;
  }

  async nombre(a: Acceso): Promise<string> {
    const { datos } = await this.pedir(a, 'store?fields=name,original_domain', TiendaSchema);
    const nombre =
      typeof datos.name === 'string' ? datos.name : Object.values(datos.name ?? {}).find(Boolean);
    return (nombre || datos.original_domain || `Tienda ${a.storeId}`).slice(0, 200);
  }

  /** Avisa a `url` los eventos que todavía no lo hacen: reconectar no los duplica. */
  async suscribir(a: Acceso, url: string, eventos: string[]): Promise<void> {
    const { datos } = await this.pedir(a, 'webhooks?per_page=200', AvisosSchema);
    for (const event of eventos) {
      if (datos.some((w) => w.event === event && w.url === url)) continue;
      await this.pedir(a, 'webhooks', z.unknown(), 'POST', { event, url });
    }
  }

  productos(a: Acceso): AsyncGenerator<ProductoTienda> {
    return this.paginar(a, 'products', { fields: 'id,variants' }, ProductoTiendaSchema);
  }

  pedidos(a: Acceso, filtros: Record<string, string>): AsyncGenerator<PedidoTN> {
    return this.paginar(a, 'orders', { ...filtros, fields: CAMPOS_PEDIDO }, PedidoSchema);
  }

  /** null si el pedido ya no existe. */
  async pedido(a: Acceso, orderId: string): Promise<PedidoTN | null> {
    try {
      const ruta = `orders/${encodeURIComponent(orderId)}?fields=${CAMPOS_PEDIDO}`;
      return (await this.pedir(a, ruta, PedidoSchema)).datos;
    } catch (err) {
      if (err instanceof TiendaNubeError && err.status === 404) return null;
      throw err;
    }
  }

  /** Fija el stock de hasta 50 variantes y devuelve las que se actualizaron. */
  async fijarStock(a: Acceso, envios: EnvioStock[]): Promise<string[]> {
    const porProducto = new Map<string, EnvioStock[]>();
    for (const e of envios) {
      porProducto.set(e.tiendaProductoId, [...(porProducto.get(e.tiendaProductoId) ?? []), e]);
    }
    const cuerpo = [...porProducto].map(([id, variantes]) => ({
      id: Number(id),
      variants: variantes.map((v) => ({
        id: Number(v.varianteId),
        inventory_levels: [{ stock: v.stock }],
      })),
    }));
    const { datos } = await this.pedir(a, 'products/stock-price', EnvioSchema, 'PATCH', cuerpo);
    return datos.flatMap((p) => p.variants.filter((v) => v.success).map((v) => v.id));
  }

  private async *paginar<T>(
    a: Acceso,
    recurso: string,
    filtros: Record<string, string>,
    esquema: z.ZodType<T>,
  ): AsyncGenerator<T> {
    for (let page = 1, sigue = true; sigue; page++) {
      const q = new URLSearchParams({
        ...filtros,
        page: String(page),
        per_page: String(POR_PAGINA),
      });
      try {
        const r = await this.pedir(a, `${recurso}?${q}`, z.array(esquema));
        yield* r.datos;
        sigue = r.haySiguiente;
      } catch (err) {
        // Una página que no existe (la lista vacía incluida) responde 404.
        if (err instanceof TiendaNubeError && err.status === 404) return;
        throw err;
      }
    }
  }

  private pedir<T>(
    a: Acceso,
    ruta: string,
    esquema: z.ZodType<T>,
    method = 'GET',
    cuerpo?: unknown,
  ): Promise<{ datos: T; haySiguiente: boolean }> {
    const base = this.config.get('TIENDANUBE_API_URL', { infer: true });
    return this.llamar(
      `${base}/${encodeURIComponent(a.storeId)}/${ruta}`,
      {
        method,
        body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
        headers: { Authorization: `Bearer ${a.token}` },
      },
      esquema,
    );
  }

  /** Las llamadas van de a una: con ráfagas de 40 y 2 por segundo alcanza con esperar ante un 429. */
  private async llamar<T>(
    url: string,
    init: { method: string; body?: string; headers?: Record<string, string> },
    esquema: z.ZodType<T>,
  ): Promise<{ datos: T; haySiguiente: boolean }> {
    for (let intento = 0; ; intento++) {
      let r: Response;
      let cuerpo: unknown;
      try {
        r = await fetch(url, {
          ...init,
          headers: {
            'Content-Type': 'application/json; charset=utf-8',
            'User-Agent': `InventarioSmart (${this.config.get('WEB_URL', { infer: true })})`,
            ...init.headers,
          },
          signal: AbortSignal.timeout(TIEMPO_MAXIMO_MS),
        });
        cuerpo = r.ok ? await r.json() : null;
      } catch (err) {
        throw new TiendaNubeError(`sin respuesta: ${(err as Error).message}`);
      }
      if (r.status === 429 && intento < REINTENTOS_429) {
        const espera = Number(r.headers.get('x-rate-limit-reset')) || 1_000;
        await new Promise((ok) => setTimeout(ok, Math.min(espera, TIEMPO_MAXIMO_MS)));
        continue;
      }
      if (r.status === 401) throw new SinAccesoError('token rechazado');
      if (!r.ok) throw new TiendaNubeError(`respondió ${r.status}`, r.status);
      const datos = esquema.safeParse(cuerpo);
      if (!datos.success) {
        // Sólo los nombres de los campos: el contenido no va al log.
        const campos = datos.error.issues.map((i) => i.path.join('.')).join(', ');
        throw new TiendaNubeError(`respuesta inesperada en: ${campos || 'el cuerpo'}`, 422);
      }
      return {
        datos: datos.data,
        haySiguiente: /rel="?next"?/.test(r.headers.get('link') ?? ''),
      };
    }
  }

  private apps(): string {
    return this.config.get('TIENDANUBE_APPS_URL', { infer: true });
  }
}
