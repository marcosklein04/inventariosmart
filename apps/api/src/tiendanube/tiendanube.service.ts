import { Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import {
  type DiferenciaStock,
  type LineaPedidoTienda,
  planCumple,
  type TiendaNubeEstado,
  type TiendaNubeVuelta,
} from '@inventariosmart/shared';
import { z } from 'zod';
import { TenantContext, type TenantInfo } from '../auth/tenant-context';
import {
  ApiHttpException,
  conflicto,
  noAutenticado,
  noEncontrado,
  servicioNoDisponible,
  validacion,
} from '../common/errors';
import type { Env } from '../config/env';
import { Prisma, type TiendaNube, type TiendaNubePedido } from '../generated/prisma/client';
import { MovementsService } from '../movements/movements.service';
import { PrismaService, type TransaccionRaw } from '../prisma/prisma.service';
import { normalizarCodigo } from '../products/products.service';
import { cifrar, descifrar, estadoValido, firmarEstado, firmaValida } from './seguridad';
import {
  type Acceso,
  type PedidoTN,
  SinAccesoError,
  TiendaNubeApi,
  TiendaNubeError,
  VARIANTES_POR_ENVIO,
} from './tiendanube.api';

export const RUTA_AVISO = '/api/v1/integrations/tiendanube/webhook';
/** `order/updated` llega con cada cambio del pedido, también al pagarlo y al cancelarlo. */
const EVENTOS = ['order/created', 'order/updated', 'app/uninstalled'];
/** Lo que se vuelve a pedir en cada sincronización, por si un pedido entró tarde a la lista. */
const MARGEN_MS = 10 * 60_000;
const PAUSA_POR_FALLA_MS = 5 * 60_000;
const TOPE_LISTAS = 200;
const PAGADOS = ['paid', 'partially_refunded'];
const SIN_PAGAR = ['pending', 'authorized', 'partially_paid'];

const AvisoSchema = z.object({
  store_id: z.union([z.string(), z.number()]).transform(String),
  event: z.string().optional(),
  id: z.union([z.string(), z.number()]).transform(String).optional(),
});

interface Desfase extends DiferenciaStock {
  id: string;
  tiendaProductoId: string;
  varianteId: string;
}

/** Líneas con el descuento del pedido repartido en proporción. El envío no es una venta. */
export function lineasDe(p: PedidoTN): LineaPedidoTienda[] {
  const lineas = p.products
    .map((l) => ({ ...l, precio: Number(l.price), cantidad: Number(l.quantity) }))
    .filter((l) => l.cantidad > 0);
  const total = lineas.reduce((s, l) => s + l.precio * l.cantidad, 0);
  const factor = total > 0 ? Math.max(0, 1 - Number(p.discount ?? 0) / total) : 1;
  return lineas.map((l) => ({
    id: l.id,
    varianteId: l.variant_id ?? '',
    nombre: l.name,
    sku: l.sku ?? null,
    cantidad: l.cantidad,
    precio: (l.precio * factor).toFixed(2),
  }));
}

const huella = (lineas: LineaPedidoTienda[]) =>
  lineas
    .map((l) => [l.id, l.varianteId, l.cantidad, l.precio].join(':'))
    .sort()
    .join('|');

/**
 * Integración con Tienda Nube (HU-20, ADR 0028). Los pedidos entran por un solo camino
 * (`procesar`) y el stock sale comparando lo que hay con lo último que se le mandó a la tienda.
 */
@Injectable()
export class TiendaNubeService {
  private readonly logger = new Logger(TiendaNubeService.name);
  private readonly pausadas = new Map<string, number>();

  constructor(
    private readonly prisma: PrismaService,
    private readonly movements: MovementsService,
    private readonly api: TiendaNubeApi,
    private readonly config: ConfigService<Env, true>,
  ) {}

  // --- Conexión ----------------------------------------------------------------------------

  async estado(): Promise<TiendaNubeEstado> {
    const { comercioId } = TenantContext.requerido();
    return this.prisma.transaccionTenant(async (tx) => {
      const t = await tx.tiendaNube.findUnique({ where: { comercioId } });
      const vacio = {
        configurada: this.claves() !== null,
        tienda: null,
        vinculados: 0,
        sinVincular: 0,
        soloEnTienda: [],
        repetidos: [],
        diferencias: [],
        porRevisar: [],
      };
      if (!t) return vacio;
      const vinculados = await tx.tiendaNubeVariante.count({ where: { comercioId } });
      const sinVincular = await tx.producto.count({
        where: { comercioId, activo: true, varianteTienda: null },
      });
      const porRevisar = await tx.tiendaNubePedido.findMany({
        where: { comercioId, estado: 'REVISAR' },
        orderBy: { creadoEn: 'desc' },
        take: TOPE_LISTAS,
      });
      const desfases = t.enviaStock ? [] : await this.desfases(tx, TOPE_LISTAS);
      return {
        ...vacio,
        tienda: {
          nombre: t.nombre,
          conectadaEn: t.conectadaEn.toISOString(),
          sincronizadaEn: t.sincronizadaHasta?.toISOString() ?? null,
          enviaStock: t.enviaStock,
          variosDepositos: t.variosDepositos,
          sinAcceso: t.sinAcceso,
        },
        vinculados,
        sinVincular,
        soloEnTienda: t.soloEnTienda,
        repetidos: t.repetidos,
        diferencias: desfases.map(({ codigo, nombre, stockLocal, stockTienda }) => ({
          codigo,
          nombre,
          stockLocal,
          stockTienda,
        })),
        porRevisar: porRevisar.map((p) => ({
          id: p.id,
          numero: p.numero,
          motivo: p.motivo,
          lineas: p.lineas as LineaPedidoTienda[],
          creadoEn: p.creadoEn.toISOString(),
        })),
      };
    });
  }

  conectar(): { url: string } {
    const { comercioId } = TenantContext.requerido();
    return {
      url: this.api.urlDeAutorizacion(firmarEstado(comercioId, this.clavesRequeridas().token)),
    };
  }

  /** Vuelta de la autorización (CP-20.1). Reconectar la misma tienda sigue donde había quedado. */
  async volver(dto: TiendaNubeVuelta): Promise<TiendaNubeEstado> {
    const { comercioId, usuarioId } = TenantContext.requerido();
    const claves = this.clavesRequeridas();
    if (!estadoValido(dto.state, comercioId, claves.token)) {
      throw validacion('La autorización venció o no corresponde a tu comercio. Volvé a conectar.', {
        state: 'Autorización inválida.',
      });
    }
    let acceso: Acceso;
    let nombre: string;
    try {
      acceso = await this.api.canjearCodigo(dto.code);
      nombre = await this.api.nombre(acceso);
    } catch (err) {
      const rechazo = err instanceof TiendaNubeError && err.status && err.status < 500;
      if (err instanceof SinAccesoError || rechazo) {
        throw validacion('Tienda Nube no aceptó la autorización. Volvé a conectar.', {
          code: 'Autorización rechazada.',
        });
      }
      throw this.aErrorDeApi(err);
    }

    const datos = {
      usuarioId,
      storeId: acceso.storeId,
      nombre,
      tokenCifrado: cifrar(acceso.token, claves.token, comercioId),
      sinAcceso: false,
    };
    try {
      await this.prisma.transaccionTenant(async (tx) => {
        const previa = await tx.tiendaNube.findUnique({ where: { comercioId } });
        if (previa && previa.storeId === acceso.storeId) {
          await tx.tiendaNube.update({ where: { comercioId }, data: datos });
          return;
        }
        if (previa) await this.borrar(tx, comercioId);
        await tx.tiendaNube.create({ data: { ...datos, comercioId } });
      });
    } catch (err) {
      if (err instanceof Prisma.PrismaClientKnownRequestError && err.code === 'P2002') {
        throw conflicto('Esa tienda ya está conectada a otro comercio de InventarioSmart.');
      }
      throw err;
    }

    try {
      const web = this.config.get('WEB_URL', { infer: true });
      const base = this.config.get('API_URL', { infer: true }) || web;
      await this.api.suscribir(acceso, base.replace(/\/+$/, '') + RUTA_AVISO, EVENTOS);
      await this.sincronizar();
    } catch (err) {
      // Ya quedó conectada: la sincronización periódica sigue desde acá.
      this.logger.warn(`Tienda conectada sin terminar de sincronizar: ${(err as Error).message}`);
    }
    return this.estado();
  }

  async desconectar(): Promise<void> {
    const { comercioId } = TenantContext.requerido();
    await this.prisma.transaccionTenant((tx) => this.borrar(tx, comercioId));
  }

  /** Las ventas ya registradas y sus pedidos se conservan (CP-20.6c). */
  private async borrar(tx: TransaccionRaw, comercioId: string): Promise<void> {
    await tx.tiendaNubePedido.deleteMany({
      where: { comercioId, estado: { in: ['PENDIENTE', 'REVISAR'] }, registros: 0 },
    });
    await tx.tiendaNubeVariante.deleteMany({ where: { comercioId } });
    await tx.tiendaNube.deleteMany({ where: { comercioId } });
  }

  // --- Sincronización ------------------------------------------------------------------------

  /** Vínculos, pedidos que no avisaron y stock (CP-20.2, CP-20.3e, CP-20.5b). */
  async sincronizar(): Promise<TiendaNubeEstado> {
    await this.conTienda(async (t, acceso) => {
      await this.vincular(t, acceso);
      const inicio = new Date();
      if (!t.sincronizadaHasta) {
        // Los que ya estaban sin pagar: reservan stock y se registran cuando se paguen.
        for await (const p of this.api.pedidos(acceso, {
          status: 'open',
          payment_status: 'pending',
        })) {
          await this.aplicar(t, p);
        }
      }
      const desde = new Date((t.sincronizadaHasta ?? t.conectadaEn).getTime() - MARGEN_MS);
      for await (const p of this.api.pedidos(acceso, { updated_at_min: desde.toISOString() })) {
        await this.aplicar(t, p);
      }
      await this.prisma.tenant.tiendaNube.updateMany({
        where: { id: t.id },
        data: { sincronizadaHasta: inicio },
      });
    });
    await this.enviarStock();
    return this.estado();
  }

  /** Vincula cada producto activo con la variante de igual SKU (RN-05, CP-20.2). */
  private async vincular(t: TiendaNube, acceso: Acceso): Promise<void> {
    const { comercioId } = TenantContext.requerido();
    const porSku = new Map<
      string,
      { sku: string; tiendaProductoId: string; varianteId: string; stockEnTienda: number | null }
    >();
    const repetidos = new Map<string, string>();
    let variosDepositos = false;
    for await (const p of this.api.productos(acceso)) {
      for (const v of p.variants) {
        if ((v.inventory_levels?.length ?? 0) > 1) variosDepositos = true;
        const sku = v.sku?.trim();
        if (!sku) continue;
        const codigo = normalizarCodigo(sku);
        if (porSku.has(codigo)) repetidos.set(codigo, sku);
        porSku.set(codigo, {
          sku,
          tiendaProductoId: p.id,
          varianteId: v.id,
          stockEnTienda: v.stock ?? null,
        });
      }
    }
    for (const codigo of repetidos.keys()) porSku.delete(codigo);

    await this.prisma.transaccionTenant(async (tx) => {
      // Dos sincronizaciones a la vez se ordenan acá.
      await tx.$queryRaw`SELECT id FROM tienda_nube WHERE id = ${t.id}::uuid FOR UPDATE`;
      const productos = await tx.producto.findMany({
        where: { comercioId, activo: true },
        select: { id: true, codigoNormalizado: true },
      });
      const vinculos = productos.flatMap((p) => {
        const v = porSku.get(p.codigoNormalizado);
        if (!v) return [];
        porSku.delete(p.codigoNormalizado);
        return [
          {
            comercioId,
            productoId: p.id,
            tiendaProductoId: v.tiendaProductoId,
            varianteId: v.varianteId,
            stockEnTienda: v.stockEnTienda,
          },
        ];
      });
      await tx.tiendaNubeVariante.deleteMany({ where: { comercioId } });
      await tx.tiendaNubeVariante.createMany({ data: vinculos });
      await tx.tiendaNube.updateMany({
        where: { id: t.id, comercioId },
        data: {
          variosDepositos,
          soloEnTienda: [...porSku.values()].map((v) => v.sku).slice(0, TOPE_LISTAS),
          repetidos: [...repetidos.values()].slice(0, TOPE_LISTAS),
        },
      });
    });
  }

  // --- Pedidos ---------------------------------------------------------------------------------

  /** "Registrar" de un pedido en revisión (CP-20.3d). */
  async registrar(id: string): Promise<TiendaNubeEstado> {
    const pedido = await this.prisma.tenant.tiendaNubePedido.findFirst({
      where: { id, estado: 'REVISAR' },
    });
    if (!pedido) throw noEncontrado('Ese pedido ya no está para revisar.');
    await this.procesar(pedido.orderId);
    return this.estado();
  }

  /** Lee el pedido en la tienda y lo aplica. Del aviso sólo se usa el número. */
  private async procesar(orderId: string): Promise<void> {
    await this.conTienda(async (t, acceso) => {
      const p = await this.api.pedido(acceso, orderId);
      if (p) return this.aplicar(t, p);
      await this.prisma.tenant.tiendaNubePedido.updateMany({
        where: { orderId, estado: { in: ['PENDIENTE', 'REVISAR'] }, registros: 0 },
        data: { estado: 'ANULADO', motivo: 'El pedido ya no existe en la tienda.' },
      });
    });
  }

  /** Deja las ventas de acuerdo con el pedido: todo o nada, y las veces que haga falta. */
  private async aplicar(t: TiendaNube, p: PedidoTN): Promise<void> {
    const pagado = p.status !== 'cancelled' && PAGADOS.includes(p.payment_status);
    const anterior = pagado && (p.paid_at ?? p.created_at) < t.conectadaEn;
    try {
      await this.conPedido(p, !anterior, async (tx, fila, lineas) => {
        const vigentes = fila.movimientoIds.length
          ? await tx.movimiento.findMany({
              where: { id: { in: fila.movimientoIds }, anuladoPorId: null },
              select: { id: true },
            })
          : [];
        const anular = async (motivo: string) => {
          for (const m of vigentes) await this.movements.anularEnTransaccion(tx, m.id, motivo);
        };

        if (p.status === 'cancelled') {
          await anular(`Tienda Nube · pedido #${p.number} cancelado`);
          return { estado: 'ANULADO', motivo: null, movimientoIds: [] };
        }
        if (!pagado) {
          // Una venta registrada sólo se deshace si el pedido se cancela.
          if (vigentes.length) return { lineas: fila.lineas as Prisma.InputJsonValue };
          return {
            estado: SIN_PAGAR.includes(p.payment_status) ? 'PENDIENTE' : 'ANULADO',
            motivo: null,
          };
        }
        const igual = huella(fila.lineas as LineaPedidoTienda[]) === huella(lineas);
        if (fila.estado === 'REGISTRADO' && igual) return {};

        await anular(`Tienda Nube · pedido #${p.number} editado`);
        const registros = fila.registros + 1;
        return {
          estado: 'REGISTRADO',
          motivo: null,
          registros,
          movimientoIds: await this.vender(tx, p, lineas, registros),
        };
      });
    } catch (err) {
      const conocido = err instanceof ApiHttpException;
      if (!conocido) this.logger.error(err, `No se pudo aplicar un pedido de Tienda Nube`);
      const motivo = conocido ? err.message : 'No se pudo registrar por un error inesperado.';
      // Las líneas nuevas no se guardan si ya había ventas: la próxima vez tienen que diferir.
      await this.conPedido(p, true, async (_tx, fila) => ({
        estado: 'REVISAR',
        motivo: motivo.slice(0, 300),
        ...(fila.registros > 0 && { lineas: fila.lineas as Prisma.InputJsonValue }),
      }));
    }
  }

  /**
   * Bloquea la fila del pedido mientras se decide: los avisos llegan repetidos y desordenados.
   * Uno más viejo que lo ya aplicado se ignora (CP-20.4b).
   */
  private async conPedido(
    p: PedidoTN,
    crear: boolean,
    decidir: (
      tx: TransaccionRaw,
      fila: TiendaNubePedido,
      lineas: LineaPedidoTienda[],
    ) => Promise<Prisma.TiendaNubePedidoUpdateInput>,
  ): Promise<void> {
    const { comercioId } = TenantContext.requerido();
    const lineas = lineasDe(p);
    const json = lineas as unknown as Prisma.InputJsonValue;
    const clave = { comercioId_orderId: { comercioId, orderId: p.id } };
    await this.prisma.transaccionTenant(async (tx) => {
      if (crear) {
        await tx.tiendaNubePedido.createMany({
          data: [
            {
              comercioId,
              orderId: p.id,
              numero: p.number,
              lineas: json,
              actualizadoEnTienda: p.updated_at,
            },
          ],
          skipDuplicates: true,
        });
      }
      await tx.$queryRaw`SELECT id FROM tienda_nube_pedido
        WHERE comercio_id = ${comercioId}::uuid AND order_id = ${p.id} FOR UPDATE`;
      const fila = await tx.tiendaNubePedido.findUnique({ where: clave });
      if (!fila || fila.actualizadoEnTienda > p.updated_at) return;
      const cambios = await decidir(tx, fila, lineas);
      await tx.tiendaNubePedido.update({
        where: clave,
        data: { lineas: json, actualizadoEnTienda: p.updated_at, ...cambios },
      });
    });
  }

  private async vender(
    tx: TransaccionRaw,
    p: PedidoTN,
    lineas: LineaPedidoTienda[],
    registros: number,
  ): Promise<string[]> {
    const { comercioId } = TenantContext.requerido();
    const variantes = await tx.tiendaNubeVariante.findMany({
      where: { comercioId, varianteId: { in: lineas.map((l) => l.varianteId) } },
      select: { varianteId: true, productoId: true },
    });
    const productoDe = new Map(variantes.map((v) => [v.varianteId, v.productoId]));
    const ventas = lineas.map((l) => {
      const productoId = productoDe.get(l.varianteId);
      if (!productoId) {
        throw conflicto(
          `${l.nombre} (${l.sku ? `SKU ${l.sku}` : 'sin SKU'}) no está vinculado con ningún producto.`,
        );
      }
      return { ...l, productoId };
    });
    // Siempre en el mismo orden: dos pedidos con los mismos productos no se bloquean entre sí.
    ventas.sort((a, b) => a.productoId.localeCompare(b.productoId));
    const fecha = new Date(Math.min(Date.now(), (p.paid_at ?? p.updated_at).getTime()));
    const ids: string[] = [];
    for (const v of ventas) {
      const m = await this.movements.registrarEnTransaccion(tx, {
        productoId: v.productoId,
        tipo: 'VENTA',
        cantidad: v.cantidad,
        precioUnitario: v.precio,
        canal: 'TIENDANUBE',
        observacion: `Tienda Nube · pedido #${p.number}`,
        fecha: fecha.toISOString(),
        claveIdempotencia: `tn:${p.id}:${v.id}:${registros}`,
      });
      ids.push(m.id);
    }
    return ids;
  }

  // --- Stock hacia la tienda -------------------------------------------------------------------

  async activarStock(): Promise<TiendaNubeEstado> {
    const { variosDepositos } = await this.tienda();
    if (variosDepositos) {
      throw conflicto('La tienda tiene varios depósitos: el envío de stock no está disponible.');
    }
    await this.prisma.tenant.tiendaNube.updateMany({ data: { enviaStock: true } });
    await this.enviarStock();
    return this.estado();
  }

  /**
   * Manda el valor absoluto de cada variante que no coincide (CP-20.5). Repetirlo no daña, y si
   * la tienda no responde la diferencia sigue ahí para la próxima vez (CP-20.5b).
   */
  async enviarStock(): Promise<number> {
    const { comercioId } = TenantContext.requerido();
    return this.conTienda(async (t, acceso) => {
      if (!t.enviaStock || t.variosDepositos) return 0;
      const pendientes = await this.prisma.transaccionTenant((tx) => this.desfases(tx));
      let enviados = 0;
      for (let i = 0; i < pendientes.length; i += VARIANTES_POR_ENVIO) {
        const tanda = pendientes.slice(i, i + VARIANTES_POR_ENVIO);
        const ok = new Set(
          await this.api.fijarStock(
            acceso,
            tanda.map((d) => ({ ...d, stock: d.stockLocal })),
          ),
        );
        const hechos = tanda.filter((d) => ok.has(d.varianteId));
        await this.prisma.transaccionTenant(async (tx) => {
          for (const d of hechos) {
            await tx.tiendaNubeVariante.updateMany({
              where: { id: d.id, comercioId },
              data: { stockEnTienda: d.stockLocal },
            });
          }
        });
        enviados += hechos.length;
      }
      if (enviados < pendientes.length) throw new TiendaNubeError('no aceptó parte del stock');
      return enviados;
    });
  }

  /**
   * Variantes cuyo stock en la tienda no es el que corresponde: el local menos lo pedido online
   * que todavía no es una venta. La documentación no dice si Tienda Nube descuenta al crear el
   * pedido o al pagarlo; restándolo acá, el valor enviado sirve en los dos casos.
   */
  private desfases(tx: TransaccionRaw, tope?: number): Promise<Desfase[]> {
    const { comercioId } = TenantContext.requerido();
    return tx.$queryRaw<Desfase[]>`
      SELECT * FROM (
        SELECT v.id, v.tienda_producto_id AS "tiendaProductoId", v.variante_id AS "varianteId",
               p.codigo, p.nombre, v.stock_en_tienda AS "stockTienda",
               GREATEST(0, p.stock_actual - COALESCE(r.cantidad, 0))::int AS "stockLocal"
        FROM tienda_nube_variante v
        JOIN producto p ON p.id = v.producto_id
        LEFT JOIN (
          SELECT l->>'varianteId' AS variante_id, SUM((l->>'cantidad')::int) AS cantidad
          FROM tienda_nube_pedido o, jsonb_array_elements(o.lineas) l
          WHERE o.comercio_id = ${comercioId}::uuid
            AND o.estado IN ('PENDIENTE', 'REVISAR') AND cardinality(o.movimiento_ids) = 0
          GROUP BY 1
        ) r ON r.variante_id = v.variante_id
        WHERE v.comercio_id = ${comercioId}::uuid
      ) d
      WHERE d."stockTienda" IS DISTINCT FROM d."stockLocal"
      ORDER BY d.nombre
      LIMIT ${tope ?? null}`;
  }

  // --- Avisos ------------------------------------------------------------------------------------

  /** Aviso de Tienda Nube. Si falla, el error hace que lo reintenten. */
  async recibirAviso(cuerpo: Buffer | undefined, firma: string | undefined): Promise<void> {
    const aviso = this.leerAviso(cuerpo, firma);
    if (aviso.event === 'app/uninstalled') return this.darDeBaja(aviso.store_id);
    if (!aviso.event?.startsWith('order/') || !aviso.id) return;
    const orderId = aviso.id;
    await this.comoTienda(aviso.store_id, async ({ plan }) => {
      // Sin plan PRO se ignora: al volver, la sincronización recupera los pedidos.
      if (planCumple(plan, 'PRO')) await this.procesar(orderId);
    });
  }

  /** Pedido de borrar los datos de la tienda (`store/redact`). */
  async borrarTienda(cuerpo: Buffer | undefined, firma: string | undefined): Promise<void> {
    await this.darDeBaja(this.leerAviso(cuerpo, firma).store_id);
  }

  /** El aviso puede llegar tarde: si la conexión sigue viva es que la volvieron a instalar. */
  private async darDeBaja(storeId: string): Promise<void> {
    await this.comoTienda(storeId, async () => {
      const t = await this.tienda();
      try {
        await this.api.nombre(this.accesoDe(t));
      } catch (err) {
        if (!(err instanceof SinAccesoError)) throw this.aErrorDeApi(err);
        await this.desconectar();
      }
    });
  }

  private leerAviso(cuerpo: Buffer | undefined, firma: string | undefined) {
    const secreto = this.config.get('TIENDANUBE_CLIENT_SECRET', { infer: true });
    if (!secreto || !cuerpo || !firmaValida(cuerpo, firma, secreto)) {
      throw noAutenticado('La firma del aviso no es válida.');
    }
    try {
      return AvisoSchema.parse(JSON.parse(cuerpo.toString('utf8')));
    } catch {
      throw validacion('El aviso no tiene el formato esperado.');
    }
  }

  // --- Tareas periódicas ---------------------------------------------------------------------------

  /** Recorre las tiendas conectadas de comercios PRO, cada una con su contexto. */
  async enCadaTienda(tarea: () => Promise<unknown>): Promise<void> {
    if (!this.claves()) return;
    // ponytail: en serie y en una sola instancia; con cientos de tiendas, en paralelo.
    for (const info of await this.tiendas()) {
      if ((this.pausadas.get(info.comercioId) ?? 0) > Date.now()) continue;
      try {
        await TenantContext.correr(info, tarea);
      } catch (err) {
        this.pausadas.set(info.comercioId, Date.now() + PAUSA_POR_FALLA_MS);
        this.logger.warn(`Tienda Nube en pausa por una falla: ${(err as Error).message}`);
      }
    }
  }

  private async tiendas(storeId?: string): Promise<TenantInfo[]> {
    const filas = await this.prisma.comoSistema((tx) =>
      tx.tiendaNube.findMany({
        where: storeId
          ? { storeId }
          : { sinAcceso: false, comercio: { plan: { in: ['PRO', 'PREMIUM'] } } },
        select: { comercioId: true, usuarioId: true, comercio: { select: { plan: true } } },
      }),
    );
    return filas.map((f) => ({
      comercioId: f.comercioId,
      usuarioId: f.usuarioId,
      rol: 'DUENIO' as const,
      plan: f.comercio.plan,
    }));
  }

  /** Una tienda que nadie tiene conectada se ignora: el aviso se da por recibido. */
  private async comoTienda(
    storeId: string,
    fn: (info: TenantInfo) => Promise<void>,
  ): Promise<void> {
    const [info] = await this.tiendas(storeId);
    if (info) await TenantContext.correr(info, () => fn(info));
  }

  // --- Comunes ---------------------------------------------------------------------------------------

  private async tienda(): Promise<TiendaNube> {
    const t = await this.prisma.tenant.tiendaNube.findFirst();
    if (!t) throw noEncontrado('Todavía no conectaste una tienda.');
    return t;
  }

  private accesoDe(t: TiendaNube): Acceso {
    const clave = this.clavesRequeridas().token;
    try {
      return { storeId: t.storeId, token: descifrar(t.tokenCifrado, clave, t.comercioId) };
    } catch {
      // Cambió TIENDANUBE_TOKEN_KEY: el token guardado ya no se puede leer.
      throw new SinAccesoError('no se pudo leer el token guardado');
    }
  }

  private async conTienda<T>(fn: (t: TiendaNube, acceso: Acceso) => Promise<T>): Promise<T> {
    const t = await this.tienda();
    try {
      return await fn(t, this.accesoDe(t));
    } catch (err) {
      if (err instanceof SinAccesoError) {
        // Sólo si nadie reconectó mientras tanto.
        await this.prisma.tenant.tiendaNube.updateMany({
          where: { id: t.id, tokenCifrado: t.tokenCifrado },
          data: { sinAcceso: true },
        });
      }
      throw this.aErrorDeApi(err);
    }
  }

  private aErrorDeApi(err: unknown): unknown {
    if (err instanceof SinAccesoError) {
      return conflicto('Tienda Nube ya no acepta la conexión. Volvé a conectar la tienda.');
    }
    if (err instanceof TiendaNubeError) {
      this.logger.warn(`Tienda Nube ${err.message}`);
      return servicioNoDisponible(
        'Tienda Nube no está respondiendo. Probá de nuevo en unos minutos.',
      );
    }
    return err;
  }

  private claves(): { token: string } | null {
    const leer = (k: 'TIENDANUBE_APP_ID' | 'TIENDANUBE_CLIENT_SECRET' | 'TIENDANUBE_TOKEN_KEY') =>
      this.config.get(k, { infer: true });
    const token = leer('TIENDANUBE_TOKEN_KEY');
    return token && leer('TIENDANUBE_APP_ID') && leer('TIENDANUBE_CLIENT_SECRET')
      ? { token }
      : null;
  }

  private clavesRequeridas(): { token: string } {
    const claves = this.claves();
    if (!claves) {
      throw servicioNoDisponible('La conexión con Tienda Nube todavía no está configurada.');
    }
    return claves;
  }
}
