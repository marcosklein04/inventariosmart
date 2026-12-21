import { createHmac } from 'node:crypto';
import { createServer, type IncomingMessage, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { ConfigService } from '@nestjs/config';
import { TenantContext } from '../src/auth/tenant-context';
import { TiendaNubeService } from '../src/tiendanube/tiendanube.service';
import { type AppDePrueba, crearAppDePrueba, persona, RUN } from './helpers';

const SECRETO = 'secreto-de-la-app-de-prueba';
const RUTA = '/api/v1/integrations/tiendanube';

interface Variante {
  id: number;
  sku: string | null;
  stock: number | null;
  inventory_levels: { stock: number | null }[];
}
interface Pedido {
  id: number;
  number: number;
  status: string;
  payment_status: string;
  paid_at: string | null;
  created_at: string;
  updated_at: string;
  discount: string;
  products: {
    id: number;
    product_id: number;
    variant_id: string;
    name: string;
    sku: string;
    price: string;
    quantity: string;
  }[];
}
interface Tienda {
  productos: { id: number; variants: Variante[] }[];
  pedidos: Pedido[];
  avisos: { event: string; url: string }[];
  viva: boolean;
}

/** Tienda Nube de mentira: un servidor HTTP con lo que la integración usa de su API. */
class Simulador {
  tiendas = new Map<string, Tienda>();
  caido = false;
  /** Respuestas 429 antes de contestar bien. */
  limitar = 0;
  problemas: string[] = [];
  private server!: Server;

  async iniciar(): Promise<string> {
    this.server = createServer((req, res) => {
      void this.atender(req).then(({ status, cuerpo, cabeceras }) => {
        res.writeHead(status, { 'Content-Type': 'application/json', ...cabeceras });
        res.end(JSON.stringify(cuerpo));
      });
    });
    await new Promise<void>((ok) => this.server.listen(0, '127.0.0.1', ok));
    return `http://127.0.0.1:${(this.server.address() as AddressInfo).port}`;
  }

  cerrar = () => new Promise((ok) => this.server.close(ok));

  stock(storeId: string, variante: number): number | null | undefined {
    return this.tiendas
      .get(storeId)!
      .productos.flatMap((p) => p.variants)
      .find((v) => v.id === variante)?.stock;
  }

  private async atender(
    req: IncomingMessage,
  ): Promise<{ status: number; cuerpo: unknown; cabeceras?: Record<string, string> }> {
    const partes: Buffer[] = [];
    for await (const c of req) partes.push(c as Buffer);
    const cuerpo = partes.length
      ? (JSON.parse(Buffer.concat(partes).toString()) as Record<string, string>)
      : null;
    if (!req.headers['user-agent']?.startsWith('InventarioSmart (')) {
      this.problemas.push(`sin User-Agent: ${req.url}`);
    }
    if (this.caido) return { status: 503, cuerpo: {} };
    if (this.limitar > 0) {
      this.limitar--;
      return { status: 429, cuerpo: {}, cabeceras: { 'x-rate-limit-reset': '20' } };
    }
    const url = new URL(req.url!, 'http://x');
    if (url.pathname === '/apps/authorize/token') {
      const [, storeId] = cuerpo!['code']!.split('code-');
      if (cuerpo!['client_secret'] !== SECRETO || !this.tiendas.has(storeId!)) {
        return { status: 200, cuerpo: { error: 'invalid_grant' } };
      }
      this.tiendas.get(storeId!)!.viva = true;
      return { status: 200, cuerpo: { access_token: `tok-${storeId}`, user_id: storeId } };
    }
    const [, , storeId, recurso, id] = url.pathname.split('/');
    const t = this.tiendas.get(storeId!);
    if (!t?.viva || req.headers.authorization !== `Bearer tok-${storeId}`) {
      return { status: 401, cuerpo: {} };
    }
    switch (`${req.method} ${recurso}`) {
      case 'GET store':
        return { status: 200, cuerpo: { name: { es: `Tienda ${storeId}` } } };
      case 'GET webhooks':
        return { status: 200, cuerpo: t.avisos };
      case 'POST webhooks':
        t.avisos.push(cuerpo as unknown as Tienda['avisos'][number]);
        return { status: 201, cuerpo };
      case 'GET products':
        return this.pagina(url, t.productos);
      case 'PATCH products': {
        const cambios = cuerpo as unknown as Tienda['productos'];
        for (const p of cambios) {
          for (const v of p.variants) {
            const variante = t.productos
              .find((x) => x.id === p.id)!
              .variants.find((x) => x.id === v.id)!;
            variante.stock = v.inventory_levels[0]!.stock;
          }
        }
        return {
          status: 200,
          cuerpo: cambios.map((p) => ({
            id: p.id,
            variants: p.variants.map((v) => ({ id: v.id, success: true })),
          })),
        };
      }
      case 'GET orders': {
        if (id) {
          const p = t.pedidos.find((x) => String(x.id) === id);
          return p ? { status: 200, cuerpo: p } : { status: 404, cuerpo: {} };
        }
        const desde = url.searchParams.get('updated_at_min');
        const pago = url.searchParams.get('payment_status');
        return this.pagina(
          url,
          t.pedidos.filter(
            (p) =>
              (!desde || new Date(p.updated_at) >= new Date(desde)) &&
              (!pago || p.payment_status === pago),
          ),
        );
      }
      default:
        return { status: 404, cuerpo: {} };
    }
  }

  /** Páginas de a dos: así cada recorrido prueba la paginación. */
  private pagina(url: URL, filas: unknown[]) {
    const page = Number(url.searchParams.get('page'));
    const corte = filas.slice((page - 1) * 2, page * 2);
    if (!corte.length) return { status: 404, cuerpo: { description: 'Last page' } };
    const cabeceras: Record<string, string> =
      filas.length > page * 2 ? { Link: `<${url.href}>; rel="next"` } : {};
    return { status: 200, cuerpo: corte, cabeceras };
  }
}

describe('tiendanube-sync: ventas y stock de Tienda Nube (e2e)', () => {
  let t: AppDePrueba;
  const sim = new Simulador();
  const duenioA = persona('duenio-a');
  const duenioB = persona('duenio-b');
  const duenioFree = persona('duenio-free');
  const empleada = persona('empleada');
  const contador = persona('contador');
  // Únicos por corrida: la tienda es única en toda la base.
  const base = Number.parseInt(RUN.slice(-6), 16) + 1_000;
  const storeA = `${base}1`;
  const storeB = `${base}2`;
  const comercio: Record<string, string> = {};
  const prod: Record<string, string> = {};
  let siguiente = 9_000_000_000;

  const auth = (p: { token: string }) => ({ Authorization: `Bearer ${p.token}` });
  const estado = (quien = duenioA) => t.http().get(RUTA).set(auth(quien));
  const post = (ruta: string, quien = duenioA, body: object = {}) =>
    t.http().post(`${RUTA}/${ruta}`).set(auth(quien)).send(body);
  const stock = async (id: string, quien = duenioA) =>
    (await t.http().get(`/api/v1/products/${id}`).set(auth(quien)).expect(200)).body
      .stockActual as number;
  const ventas = async (id: string, quien = duenioA) =>
    (
      await t
        .http()
        .get(`/api/v1/movements?productoId=${id}&tipo=VENTA&limit=100`)
        .set(auth(quien))
        .expect(200)
    ).body.items as Record<string, unknown>[];
  const vender = (productoId: string, cantidad: number) =>
    t
      .http()
      .post('/api/v1/movements')
      .set(auth(duenioA))
      .send({ tipo: 'VENTA', productoId, cantidad })
      .expect(201);
  const avisar = (cuerpo: object, ruta = 'webhook', firma?: string) => {
    const crudo = JSON.stringify(cuerpo);
    return t
      .http()
      .post(`${RUTA}/${ruta}`)
      .set('Content-Type', 'application/json')
      .set(
        'x-linkedstore-hmac-sha256',
        firma ?? createHmac('sha256', SECRETO).update(crudo).digest('hex'),
      )
      .send(crudo);
  };
  const avisarPedido = (p: Pedido, store = storeA) =>
    avisar({ store_id: Number(store), event: 'order/updated', id: p.id });
  const ahora = () => new Date().toISOString().replace('Z', '+0000');
  const cambiar = (p: Pedido, cambios: Partial<Pedido>) =>
    Object.assign(p, { updated_at: ahora() }, cambios);
  const pagar = (p: Pedido) => cambiar(p, { payment_status: 'paid', paid_at: ahora() });
  const pedido = (
    lineas: { variante: number; sku?: string; cantidad: number; precio?: string }[],
    store = storeA,
    extra: Partial<Pedido> = {},
  ): Pedido => {
    const p: Pedido = {
      id: siguiente++,
      number: 300 + sim.tiendas.get(store)!.pedidos.length,
      status: 'open',
      payment_status: 'pending',
      paid_at: null,
      created_at: ahora(),
      updated_at: ahora(),
      discount: '0.00',
      products: lineas.map((l) => ({
        id: siguiente++,
        product_id: 1,
        variant_id: String(l.variante),
        name: `Artículo ${l.sku ?? l.variante}`,
        sku: l.sku ?? 'FA-220',
        price: l.precio ?? '3500.00',
        quantity: String(l.cantidad),
      })),
      ...extra,
    };
    sim.tiendas.get(store)!.pedidos.push(p);
    return p;
  };
  const conectar = async (store: string, quien = duenioA) => {
    const { url } = (await post('connect', quien).expect(200)).body as { url: string };
    const state = new URL(url).searchParams.get('state')!;
    return post('callback', quien, { code: `code-${store}`, state });
  };
  const enviarStock = async () => {
    const [u] = await t.prisma.comoSistema((tx) =>
      tx.usuario.findMany({ where: { comercioId: comercio['a']!, rol: 'DUENIO' } }),
    );
    return TenantContext.correr(
      { comercioId: comercio['a']!, usuarioId: u!.id, rol: 'DUENIO', plan: 'PRO' },
      () => t.app.get(TiendaNubeService).enviarStock(),
    );
  };
  const variante = (id: number, sku: string | null, s: number | null): Variante => ({
    id,
    sku,
    stock: s,
    inventory_levels: [{ stock: s }],
  });

  beforeAll(async () => {
    const url = await sim.iniciar();
    t = await crearAppDePrueba();
    // La configuración se valida al importar los módulos: acá se apunta al simulador.
    const config = t.app.get(ConfigService);
    config.set('TIENDANUBE_APP_ID', '123');
    config.set('TIENDANUBE_CLIENT_SECRET', SECRETO);
    config.set('TIENDANUBE_TOKEN_KEY', 'k'.repeat(40));
    config.set('TIENDANUBE_API_URL', `${url}/2026-11`);
    config.set('TIENDANUBE_APPS_URL', `${url}/apps`);

    for (const [clave, quien] of [
      ['a', duenioA],
      ['b', duenioB],
      ['free', duenioFree],
    ] as const) {
      const me = await t.http().get('/api/v1/me').set(auth(quien)).expect(200);
      comercio[clave] = me.body.comercio.id;
    }
    await t.prisma.comoSistema(async (tx) => {
      await tx.comercio.updateMany({
        where: { id: { in: [comercio['a']!, comercio['b']!] } },
        data: { plan: 'PRO' },
      });
      for (const [p, rol] of [
        [empleada, 'EMPLEADO'],
        [contador, 'CONTADOR'],
      ] as const) {
        await tx.usuario.create({ data: { comercioId: comercio['a']!, email: p.email, rol } });
      }
    });
    const crear = async (clave: string, codigo: string, stockInicial: number, quien = duenioA) => {
      const r = await t
        .http()
        .post('/api/v1/products')
        .set(auth(quien))
        .send({
          codigo,
          nombre: `Producto ${codigo}`,
          precioVenta: 3900,
          costoReposicion: 2000,
          alicuotaIva: 21,
          stockInicial,
          stockSeguridad: 2,
        })
        .expect(201);
      prod[clave] = r.body.id;
    };
    await crear('fa', 'FA-220', 10);
    await crear('am', 'AM-1L', 5);
    await crear('bu', 'BU-9', 3);
    await crear('faB', 'FA-220', 10, duenioB);

    sim.tiendas.set(storeA, {
      viva: true,
      avisos: [],
      pedidos: [],
      productos: [
        { id: 11, variants: [variante(101, 'fa-220', 99)] },
        { id: 12, variants: [variante(102, 'ZZ-9', 1), variante(103, 'AM-1L', 1)] },
        { id: 13, variants: [variante(104, 'am-1l', 1), variante(105, null, 1)] },
        { id: 14, variants: [variante(106, 'BU-9', null)] },
      ],
    });
    sim.tiendas.set(storeB, {
      viva: true,
      avisos: [],
      pedidos: [],
      productos: [{ id: 21, variants: [variante(201, 'FA-220', 10)] }],
    });
  }, 120_000);

  afterAll(async () => {
    await t.limpiar();
    await sim.cerrar();
  });

  it('CP-20.1c roles y plan', async () => {
    await post('connect', empleada).expect(403);
    await post('connect', contador).expect(403);
    expect((await post('connect', duenioFree).expect(402)).body.code).toBe('PLAN_REQUERIDO');
    await t.http().delete(RUTA).set(auth(duenioFree)).expect(204);
  });

  it('CP-20.1b autorización ajena, alterada o rechazada', async () => {
    const { url } = (await post('connect', duenioB).expect(200)).body as { url: string };
    const deB = new URL(url).searchParams.get('state')!;
    const code = `code-${storeA}`;
    expect((await post('callback', duenioA, { code, state: deB }).expect(400)).body.code).toBe(
      'VALIDACION',
    );
    await post('callback', duenioA, { code, state: 'x.y.z' }).expect(400);
    await post('callback', duenioA, { code }).expect(400);
    const mia = new URL((await post('connect').expect(200)).body.url as string);
    await post('callback', duenioA, {
      code: 'code-que-no-existe',
      state: mia.searchParams.get('state')!,
    }).expect(400);
    expect((await estado().expect(200)).body.tienda).toBeNull();
  });

  it('CP-20.1 y CP-20.2 conecta, vincula por SKU y no toca el stock de la tienda', async () => {
    // Un pedido pagado antes de conectar no es una venta nueva.
    const viejo = pedido([{ variante: 101, cantidad: 1 }], storeA, {
      payment_status: 'paid',
      paid_at: '2026-01-02T10:00:00+0000',
      created_at: '2026-01-02T10:00:00+0000',
    });
    const r = await conectar(storeA);
    expect(r.status).toBe(200);
    expect(r.body).toMatchObject({
      configurada: true,
      tienda: { nombre: `Tienda ${storeA}`, enviaStock: false, sinAcceso: false },
      vinculados: 2,
      sinVincular: 1,
      soloEnTienda: ['ZZ-9'],
      porRevisar: [],
    });
    expect(r.body.repetidos).toHaveLength(1);
    expect(r.body.diferencias).toEqual([
      { codigo: 'BU-9', nombre: 'Producto BU-9', stockLocal: 3, stockTienda: null },
      { codigo: 'FA-220', nombre: 'Producto FA-220', stockLocal: 10, stockTienda: 99 },
    ]);
    expect(JSON.stringify(r.body)).not.toContain('tok-');
    expect(sim.stock(storeA, 101)).toBe(99);
    expect(sim.tiendas.get(storeA)!.avisos.map((a) => a.event)).toEqual([
      'order/created',
      'order/updated',
      'app/uninstalled',
    ]);

    await avisarPedido(viejo).expect(200);
    expect(await stock(prod['fa']!)).toBe(10);
    const [fila] = await t.prisma.comoSistema((tx) =>
      tx.tiendaNube.findMany({ where: { storeId: storeA } }),
    );
    expect(fila!.tokenCifrado).not.toContain('tok-');
  });

  it('CP-20.1d una tienda no puede ser de dos comercios', async () => {
    expect((await conectar(storeA, duenioB)).status).toBe(409);
    expect((await conectar(storeB, duenioB)).status).toBe(200);
  });

  it('CP-20.5c al activar el envío, la tienda queda con el stock local', async () => {
    const r = await post('stock').expect(200);
    expect(r.body.tienda.enviaStock).toBe(true);
    expect([sim.stock(storeA, 101), sim.stock(storeA, 106)]).toEqual([10, 3]);
    // Las que no están vinculadas no se tocan.
    expect(sim.stock(storeA, 103)).toBe(1);
  });

  it('CP-20.3 y CP-20.3b un pedido pagado es una sola venta aunque el aviso se repita', async () => {
    const p = pedido([{ variante: 101, cantidad: 2 }]);
    await avisarPedido(p).expect(200);
    // Sin pagar no es una venta, pero deja de ofrecerse en la tienda.
    expect(await stock(prod['fa']!)).toBe(10);
    await enviarStock();
    expect(sim.stock(storeA, 101)).toBe(8);

    pagar(p);
    const avisos = await Promise.all([1, 2, 3].map(() => avisarPedido(p)));
    expect(avisos.map((a) => a.status)).toEqual([200, 200, 200]);
    expect(await stock(prod['fa']!)).toBe(8);
    const [v, ...resto] = await ventas(prod['fa']!);
    expect(resto).toHaveLength(0);
    expect(v).toMatchObject({
      cantidad: 2,
      precioUnitario: '3500.00',
      canal: 'TIENDANUBE',
      observacion: `Tienda Nube · pedido #${p.number}`,
    });
    await enviarStock();
    expect(sim.stock(storeA, 101)).toBe(8);
  });

  it('CP-20.3f el descuento del pedido se reparte en el precio', async () => {
    const p = pedido(
      [
        { variante: 101, cantidad: 1, precio: '1000.00' },
        { variante: 106, sku: 'BU-9', cantidad: 1, precio: '3000.00' },
      ],
      storeA,
      { discount: '400.00' },
    );
    await avisarPedido(pagar(p)).expect(200);
    expect((await ventas(prod['fa']!))[0]!['precioUnitario']).toBe('900.00');
    expect((await ventas(prod['bu']!))[0]!['precioUnitario']).toBe('2700.00');
  });

  it('CP-20.3g un pedido editado corrige sus ventas', async () => {
    const p = pedido([{ variante: 101, cantidad: 1 }]);
    await avisarPedido(pagar(p)).expect(200);
    expect(await stock(prod['fa']!)).toBe(6);
    p.products[0]!.quantity = '3';
    await avisarPedido(cambiar(p, {})).expect(200);
    expect(await stock(prod['fa']!)).toBe(4);
    await avisarPedido(cambiar(p, { status: 'cancelled' })).expect(200);
    expect(await stock(prod['fa']!)).toBe(7);
  });

  it('CP-20.3c y CP-20.3d sin stock queda para revisar, y se registra al corregirlo', async () => {
    const p = pedido([
      { variante: 101, cantidad: 1 },
      { variante: 106, sku: 'BU-9', cantidad: 5 },
    ]);
    await avisarPedido(pagar(p)).expect(200);
    // Todo o nada: tampoco se descontó la línea que sí tenía stock.
    expect([await stock(prod['fa']!), await stock(prod['bu']!)]).toEqual([7, 2]);
    const [r] = (await estado().expect(200)).body.porRevisar;
    expect(r).toMatchObject({ numero: String(p.number) });
    expect(r.motivo).toContain('No hay stock suficiente de Producto BU-9');

    await post(`orders/${r.id}/register`, duenioB).expect(404);
    const sigue = await post(`orders/${r.id}/register`).expect(200);
    expect(sigue.body.porRevisar).toHaveLength(1);

    await t
      .http()
      .post('/api/v1/movements')
      .set(auth(duenioA))
      .send({ tipo: 'AJUSTE', productoId: prod['bu'], cantidad: 4, motivo: 'INVENTARIO' })
      .expect(201);
    const listo = await post(`orders/${r.id}/register`).expect(200);
    expect(listo.body.porRevisar).toEqual([]);
    expect([await stock(prod['fa']!), await stock(prod['bu']!)]).toEqual([6, 1]);
  });

  it('CP-20.3h un artículo sin vincular también queda para revisar', async () => {
    const p = pedido([{ variante: 103, sku: 'AM-1L', cantidad: 1 }]);
    await avisarPedido(pagar(p)).expect(200);
    const [r] = (await estado().expect(200)).body.porRevisar;
    expect(r.motivo).toContain('SKU AM-1L');
    await avisarPedido(cambiar(p, { status: 'cancelled' })).expect(200);
    expect((await estado().expect(200)).body.porRevisar).toEqual([]);
  });

  it('CP-20.3e un pedido sin aviso entra al sincronizar, y los límites se respetan', async () => {
    pagar(pedido([{ variante: 101, cantidad: 1 }]));
    sim.limitar = 2;
    await post('sync').expect(200);
    expect(await stock(prod['fa']!)).toBe(5);
    await post('sync').expect(200);
    expect(await stock(prod['fa']!)).toBe(5);
    expect(sim.stock(storeA, 101)).toBe(5);
  });

  it('CP-20.4 un pedido cancelado devuelve el stock', async () => {
    const p = pagar(pedido([{ variante: 101, cantidad: 2 }]));
    await avisarPedido(p).expect(200);
    expect(await stock(prod['fa']!)).toBe(3);
    cambiar(p, { status: 'cancelled' });
    await Promise.all([avisarPedido(p), avisarPedido(p)]);
    expect(await stock(prod['fa']!)).toBe(5);
    expect((await ventas(prod['fa']!))[0]!['anuladoPorId']).toBeTruthy();
  });

  it('CP-20.4b una lectura vieja que llega después de la cancelación no registra nada', async () => {
    const p = pagar(pedido([{ variante: 101, cantidad: 2 }]));
    const vieja = structuredClone(p);
    await new Promise((ok) => setTimeout(ok, 5));
    cambiar(p, { status: 'cancelled' });
    await avisarPedido(p).expect(200);
    const lista = sim.tiendas.get(storeA)!.pedidos;
    lista[lista.indexOf(p)] = vieja;
    await avisarPedido(vieja).expect(200);
    lista[lista.indexOf(vieja)] = p;
    expect(await stock(prod['fa']!)).toBe(5);
  });

  it('CP-20.5 y CP-20.5b la venta del local llega a la tienda, aunque estuviera caída', async () => {
    await vender(prod['fa']!, 1);
    await enviarStock();
    expect(sim.stock(storeA, 101)).toBe(4);

    sim.caido = true;
    await vender(prod['fa']!, 1);
    await expect(enviarStock()).rejects.toThrow('no está respondiendo');
    await post('sync').expect(503);
    sim.caido = false;
    expect(await stock(prod['fa']!)).toBe(3);
    await post('sync').expect(200);
    expect(sim.stock(storeA, 101)).toBe(3);
  });

  it('CP-20.6 sin una firma válida no se procesa nada', async () => {
    const p = pagar(pedido([{ variante: 101, cantidad: 1 }]));
    const aviso = { store_id: Number(storeA), event: 'order/paid', id: p.id };
    await avisar(aviso, 'webhook', 'f'.repeat(64)).expect(401);
    await t.http().post(`${RUTA}/webhook`).send(aviso).expect(401);
    await avisar({ store_id: Number(storeA) }, 'webhook/store-redact', 'nada').expect(401);
    expect(await stock(prod['fa']!)).toBe(3);
    cambiar(p, { status: 'cancelled' });
  });

  it('CP-20.6b cada tienda toca sólo a su comercio', async () => {
    const p = pagar(pedido([{ variante: 201, cantidad: 4 }], storeB));
    // El mismo número de pedido avisado para la tienda equivocada no existe ahí.
    await avisarPedido(p, storeA).expect(200);
    expect(await stock(prod['faB']!, duenioB)).toBe(10);
    await avisarPedido(p, storeB).expect(200);
    expect(await stock(prod['faB']!, duenioB)).toBe(6);
    expect(await stock(prod['fa']!)).toBe(3);
  });

  it('CP-20.6d si Tienda Nube rechaza la conexión, se avisa y se puede reconectar', async () => {
    sim.tiendas.get(storeA)!.viva = false;
    await post('sync').expect(409);
    expect((await estado().expect(200)).body.tienda.sinAcceso).toBe(true);
    const p = pagar(pedido([{ variante: 101, cantidad: 1 }]));
    const r = await conectar(storeA);
    expect(r.body.tienda).toMatchObject({ sinAcceso: false, enviaStock: true });
    // Lo que se vendió mientras tanto no se pierde, y los avisos no quedan duplicados.
    expect(p.payment_status).toBe('paid');
    expect(await stock(prod['fa']!)).toBe(2);
    expect(sim.tiendas.get(storeA)!.avisos).toHaveLength(3);
  });

  it('CP-20.6c al desinstalar se borran la credencial y los vínculos, no las ventas', async () => {
    const baja = { store_id: Number(storeA), event: 'app/uninstalled', id: 123 };
    // Un aviso atrasado de una instalación que sigue viva no la corta.
    await avisar(baja).expect(200);
    expect((await estado().expect(200)).body.tienda).not.toBeNull();

    sim.tiendas.get(storeA)!.viva = false;
    await avisar(baja).expect(200);
    expect((await estado().expect(200)).body).toMatchObject({ tienda: null, vinculados: 0 });
    expect((await ventas(prod['fa']!)).length).toBeGreaterThan(3);
    await avisar({ store_id: Number(storeA) }, 'webhook/store-redact').expect(200);
    await avisar({ store_id: Number(storeB), customer: { id: 1 } }, 'webhook/customers').expect(
      200,
    );
    expect((await estado(duenioB).expect(200)).body.tienda).not.toBeNull();
    await t.http().delete(RUTA).set(auth(duenioB)).expect(204);
    expect((await estado(duenioB).expect(200)).body.tienda).toBeNull();
    expect(sim.problemas).toEqual([]);
  });
});
