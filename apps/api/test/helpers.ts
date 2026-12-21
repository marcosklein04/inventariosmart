import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { ConfigService } from '@nestjs/config';
import type { INestApplication, Type } from '@nestjs/common';
import { Test, type TestingModuleBuilder } from '@nestjs/testing';
import request from 'supertest';
import { Mailer } from '../src/alerts/mailer';
import { AppModule } from '../src/app.module';
import { TokenVerifier } from '../src/auth/firebase.service';
import type { Identidad } from '../src/auth/provisioning.service';
import { configurarApp } from '../src/bootstrap';
import { MODELO_ASISTENTE, ModeloFalso, type PedidoModelo } from '../src/assistant/modelo';
import { TenantContext } from '../src/auth/tenant-context';
import { RELOJ } from '../src/common/reloj';
import { FUENTES_INDICADORES, FuenteFalsa } from '../src/indicators/fuentes';
import { ReportsCron } from '../src/reports/reports.cron';
import { TiendaNubeService } from '../src/tiendanube/tiendanube.service';
import { PrismaPg } from '@prisma/adapter-pg';
import { PrismaClient } from '../src/generated/prisma/client';
import { PrismaService } from '../src/prisma/prisma.service';

/**
 * Doble del verificador de Firebase. Un token `sim:<uid>:<email>[:<nombre>]`
 * se acepta con esa identidad y el email verificado (`simnv:` = sin verificar); cualquier otro
 * se rechaza.
 */
export class VerificadorSimulado extends TokenVerifier {
  async verificar(idToken: string): Promise<Identidad> {
    const [prefijo, uid, email, nombre] = idToken.split(':');
    if ((prefijo !== 'sim' && prefijo !== 'simnv') || !uid) throw new Error('token inválido');
    return {
      uid,
      email: email || null,
      emailVerificado: prefijo === 'sim',
      nombre: nombre || null,
    };
  }
}

/**
 * Identificador único por archivo de test (Jest evalúa los módulos por archivo y corre
 * varios en paralelo): así la limpieza de una suite nunca borra datos de otra.
 */
export const RUN = `${Date.now().toString(36)}${randomBytes(3).toString('hex')}`;
export const DOMINIO = `${RUN}.e2e.test`;

export interface Persona {
  uid: string;
  email: string;
  nombre: string;
  token: string;
}

export function persona(alias: string): Persona {
  const uid = `uid-${alias}-${RUN}`;
  const email = `${alias}@${DOMINIO}`;
  const nombre = `e2e-${alias}`;
  return { uid, email, nombre, token: `sim:${uid}:${email}:${nombre}` };
}

export interface AppDePrueba {
  app: INestApplication;
  prisma: PrismaService;
  http: () => request.Agent;
  limpiar: () => Promise<void>;
}

export async function crearAppDePrueba(
  controllers: Type[] = [],
  /** Reemplazos extra de proveedores (p. ej. el modelo real del asistente). */
  ajustar: (modulo: TestingModuleBuilder) => TestingModuleBuilder = (modulo) => modulo,
): Promise<AppDePrueba> {
  if (process.env['BACKEND'] === 'django') return crearAppDjango(ajustar);
  const moduleRef = await ajustar(
    Test.createTestingModule({ imports: [AppModule], controllers })
      .overrideProvider(TokenVerifier)
      .useClass(VerificadorSimulado),
  ).compile();
  const app = moduleRef.createNestApplication({ bufferLogs: true });
  configurarApp(app);
  await app.init();
  return {
    app,
    prisma: app.get(PrismaService),
    http: () => request(app.getHttpServer()),
    limpiar: async () => {
      await limpiarBase();
      await app.close();
    },
  };
}

/** Las mismas pruebas contra la API en Django: BACKEND=django pnpm test:e2e. */
/** `FuenteFalsa` del proceso de Django: lo que se le asigna viaja por la carpeta de control. */
function fuenteDjango(carpeta: string, fijar: (cambios: Record<string, unknown>) => void) {
  const llamadas = join(carpeta, 'fuente.txt');
  return Object.defineProperties(new FuenteFalsa(), {
    lecturas: { set: (lecturas: unknown) => fijar({ lecturas }) },
    fallar: { set: (fallar: boolean) => fijar({ fallar }) },
    llamadas: { get: () => (existsSync(llamadas) ? readFileSync(llamadas, 'utf8').length : 0) },
  });
}
/** Django le pregunta al `ModeloFalso` de la prueba por HTTP: el guion puede tener funciones. */
async function servirModelo(modelo: ModeloFalso) {
  const servidor = createServer((pedido, respuesta) => {
    const partes: Buffer[] = [];
    pedido.on('data', (p: Buffer) => partes.push(p));
    pedido.on('end', () => {
      const cuerpo = Buffer.concat(partes).toString();
      const listo = cuerpo
        ? modelo.responder(JSON.parse(cuerpo) as PedidoModelo)
        : Promise.resolve(modelo.disponible);
      listo.then(
        (r) => respuesta.end(JSON.stringify(r)),
        () => respuesta.writeHead(500).end(),
      );
    });
  });
  await new Promise<void>((ok) => servidor.listen(0, '127.0.0.1', ok));
  const { port } = servidor.address() as AddressInfo;
  return { url: `http://127.0.0.1:${port}`, cerrar: () => servidor.close() };
}
async function crearAppDjango(
  ajustar: (modulo: TestingModuleBuilder) => TestingModuleBuilder,
): Promise<AppDePrueba> {
  const carpeta = mkdtempSync(join(tmpdir(), 'pruebas-'));
  const control: Record<string, unknown> = {};
  const fijar = (cambios: Record<string, unknown>) =>
    writeFileSync(join(carpeta, 'control.json'), JSON.stringify(Object.assign(control, cambios)));
  const modelo = new ModeloFalso();
  const servidorModelo = await servirModelo(modelo);
  fijar({ modelo: servidorModelo.url });
  const dobles = new Map<unknown, unknown>([
    [MODELO_ASISTENTE, modelo],
    [Mailer, correoDjango(carpeta, fijar)],
    [FUENTES_INDICADORES, [fuenteDjango(carpeta, fijar)]],
  ]);
  const modulo = {
    overrideProvider: (que: unknown) => ({
      useValue: (valor: unknown) => {
        if (que !== RELOJ) throw new Error('Reemplazo sin equivalente en Django.');
        fijar({ reloj: (valor as () => Date)().toISOString() });
        return modulo;
      },
    }),
  };
  ajustar(modulo as unknown as TestingModuleBuilder);
  const servidor = spawn('python', ['-m', 'pruebas.servidor'], {
    cwd: resolve(__dirname, '../../backend'),
    env: {
      ...process.env,
      SECRET_KEY: 'solo-para-pruebas',
      PYTHONUTF8: '1',
      CARPETA_PRUEBAS: carpeta,
    },
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  const puerto = await new Promise<string>((ok, mal) => {
    servidor.stdout.on('data', (d: Buffer) => {
      const m = /puerto (\d+)/.exec(d.toString());
      if (m) ok(m[1]!);
    });
    servidor.once('exit', (codigo) => mal(new Error(`Django no arrancó (${codigo})`)));
  });
  const prisma = new PrismaService(
    new ConfigService({ DATABASE_URL: process.env['DATABASE_URL'] }),
  );
  const http = () => request(`http://127.0.0.1:${puerto}`);
  const tarea =
    (nombre: string) =>
    async (...argumentos: unknown[]): Promise<unknown> => {
      const r = await http().post('/api/v1/_test/tarea').send({ nombre, argumentos });
      if (r.status !== 200) throw new Error((r.body as { message: string }).message);
      return r.body;
    };
  const enviarStock = tarea('tiendanube-stock');
  dobles.set(TiendaNubeService, { enviarStock: () => enviarStock(TenantContext.requerido()) });
  const config: Record<string, unknown> = {};
  dobles.set(ConfigService, {
    set: (nombre: string, valor: unknown) =>
      fijar({ config: Object.assign(config, { [nombre]: valor }) }),
  });
  dobles.set(ReportsCron, { correr: tarea('reportes') });
  const app = {
    get(que: unknown) {
      if (dobles.has(que)) return dobles.get(que);
      throw new Error('Esta prueba usa la aplicación de Nest por dentro: falta pasarla a Django.');
    },
  } as unknown as INestApplication;
  return {
    app,
    prisma,
    http,
    limpiar: async () => {
      servidor.kill();
      servidorModelo.cerrar();
      await limpiarBase();
      await prisma.onModuleDestroy();
      rmSync(carpeta, { recursive: true, force: true });
    },
  };
}

/** El correo de prueba de Django con la forma de `LogMailer`; se hablan por archivos. */
function correoDjango(carpeta: string, fijar: (cambios: Record<string, unknown>) => void) {
  const rechazados = new Set<string>();
  const avisar = () => fijar({ rechazarA: [...rechazados] });
  const archivo = join(carpeta, 'correos.jsonl');
  // El mismo arreglo siempre: las pruebas lo vacían con `length = 0`.
  const enviados: unknown[] = [];
  let leidos = 0;
  return {
    get enviados() {
      const lineas = existsSync(archivo) ? readFileSync(archivo, 'utf8').trim().split('\n') : [];
      enviados.push(...lineas.slice(leidos).map((l) => JSON.parse(l) as unknown));
      leidos = lineas.length;
      return enviados;
    },
    set configurado(si: boolean) {
      fijar({ configurado: si });
    },
    rechazarA: {
      add: (correo: string) => (rechazados.add(correo), avisar()),
      delete: (correo: string) => (rechazados.delete(correo), avisar()),
    },
  };
}

/**
 * Limpieza como propietaria de la base: `app_api` no puede borrar `movimiento`
 * (inmutabilidad, RN-07) y RLS no aplica a la propietaria.
 */
async function limpiarBase(): Promise<void> {
  await comoPropietaria(async (owner) => {
    const usuarios = await owner.usuario.findMany({
      where: { email: { endsWith: `@${DOMINIO}` } },
      select: { comercioId: true },
    });
    const comercios = [...new Set(usuarios.map((u) => u.comercioId))];
    // Tablas de negocio primero (FK a comercio), después usuarios y comercios.
    await owner.tiendaNubePedido.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.tiendaNubeVariante.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.tiendaNube.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.cambioPlan.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.mensajeAsistente.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.conversacion.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.remarcacionItem.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.remarcacion.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.precioVentaHistorial.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.reporteSemanal.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.ordenCompraItem.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.ordenCompra.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.alerta.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.gasto.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.movimiento.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.precioProveedor.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.producto.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.proveedor.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.usuario.deleteMany({ where: { email: { endsWith: `@${DOMINIO}` } } });
    await owner.usuario.deleteMany({ where: { comercioId: { in: comercios } } });
    await owner.comercio.deleteMany({ where: { id: { in: comercios } } });
  });
}

export const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/**
 * Ejecuta `fn` con la conexión de la propietaria de la base (DIRECT_URL; en CI, el superusuario):
 * sin RLS y con todos los privilegios. Sólo para preparar y limpiar datos de prueba.
 */
export async function comoPropietaria<T>(fn: (owner: PrismaClient) => Promise<T>): Promise<T> {
  const url = process.env['DIRECT_URL']?.trim() || process.env['DATABASE_URL']?.trim() || '';
  const owner = new PrismaClient({ adapter: new PrismaPg({ connectionString: url }) });
  try {
    return await fn(owner);
  } finally {
    await owner.$disconnect();
  }
}

/**
 * Serializa las pruebas de carga entre suites (Jest las corre en paralelo): un advisory lock
 * global mientras dura `fn`, así dos cargas de 50.000 movimientos no compiten por el mismo
 * Postgres de CI y la medición de RNF-04 es fiel.
 */
export async function conCargaExclusiva<T>(fn: () => Promise<T>): Promise<T> {
  return comoPropietaria((owner) =>
    owner.$transaction(
      async (tx) => {
        await tx.$executeRaw`SELECT pg_advisory_xact_lock(424242)`;
        return fn();
      },
      { maxWait: 600_000, timeout: 600_000 },
    ),
  );
}
