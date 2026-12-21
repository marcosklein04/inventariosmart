import ExcelJS from 'exceljs';
import type { Response } from 'supertest';
import { type AppDePrueba, crearAppDePrueba, persona } from './helpers';

describe('excel-export: descargas en .xlsx (e2e)', () => {
  let t: AppDePrueba;
  const duenio = persona('duenio');
  const ajeno = persona('ajeno');
  const empleada = persona('empleada');
  const contador = persona('contador');

  const auth = (p: { token: string }) => ({ Authorization: `Bearer ${p.token}` });
  const pedir = (ruta: string, quien = duenio) =>
    t
      .http()
      .get(`/api/v1/export/${ruta}`)
      .set(auth(quien))
      .buffer(true)
      .parse((res, cb) => {
        const partes: Buffer[] = [];
        res.on('data', (d: Buffer) => partes.push(d));
        res.on('end', () => cb(null, Buffer.concat(partes)));
      });
  /** Encabezados (fila 7) y filas como objetos, sin el pie. */
  const leer = async (res: Response) => {
    const libro = new ExcelJS.Workbook();
    await libro.xlsx.load(res.body);
    const hoja = libro.worksheets[0]!;
    const titulos = (hoja.getRow(7).values as string[]).slice(1);
    const filas: Record<string, unknown>[] = [];
    for (let r = 8; r <= hoja.rowCount; r += 1) {
      const celdas = titulos.map((_, i) => hoja.getRow(r).getCell(i + 1).value);
      if (celdas[0] === 'Total') break;
      filas.push(Object.fromEntries(titulos.map((x, i) => [x, celdas[i]])));
    }
    return { hoja, titulos, filas };
  };

  beforeAll(async () => {
    t = await crearAppDePrueba();
    const me = await t.http().get('/api/v1/me').set(auth(duenio)).expect(200);
    await t.http().get('/api/v1/me').set(auth(ajeno)).expect(200);
    await t.prisma.comoSistema((tx) =>
      tx.comercio.update({ where: { id: me.body.comercio.id }, data: { plan: 'PRO' } }),
    );
    for (const [p, rol] of [
      [empleada, 'EMPLEADO'],
      [contador, 'CONTADOR'],
    ] as const) {
      await t
        .http()
        .post('/api/v1/users')
        .set(auth(duenio))
        .send({ email: p.email, rol })
        .expect(201);
      await t.http().get('/api/v1/me').set(auth(p)).expect(200);
    }
    const alta = (quien: typeof duenio, codigo: string, nombre: string) =>
      t
        .http()
        .post('/api/v1/products')
        .set(auth(quien))
        .send({ codigo, nombre, precioVenta: 1210, costoReposicion: 600, stockInicial: 10 })
        .expect(201);
    const filtro = (await alta(duenio, 'FA-220', 'Filtro Aire')).body.id;
    await alta(duenio, 'AM-1L', '=1+1');
    await alta(ajeno, 'AJENO', 'Producto ajeno');
    const vender = (cantidad: number) =>
      t
        .http()
        .post('/api/v1/movements')
        .set(auth(duenio))
        .send({ tipo: 'VENTA', productoId: filtro, cantidad })
        .expect(201);
    await vender(2);
    const anulada = await vender(3);
    await t
      .http()
      .post(`/api/v1/movements/${anulada.body.id}/anular`)
      .set(auth(duenio))
      .send({})
      .expect(201);
  });

  afterAll(async () => {
    await t.limpiar();
  });

  it('CP-EX.1 inventario con números reales, totales y sólo el comercio propio', async () => {
    const res = await pedir('products').expect(200);
    expect(res.headers['content-type']).toContain('spreadsheetml');
    const { hoja, filas } = await leer(res);
    expect(filas.map((f) => f['Código']).sort()).toEqual(['AM-1L', 'FA-220']);
    const filtro = filas.find((f) => f['Código'] === 'FA-220')!;
    expect(filtro).toMatchObject({ Stock: 8, 'Precio (con IVA)': 1210, 'Stock a costo': 4800 });
    // Un nombre que parece fórmula viaja como texto.
    expect(filas.find((f) => f['Código'] === 'AM-1L')!['Producto']).toBe('=1+1');
    expect(hoja.getRow(10).getCell(7).value).toMatchObject({
      formula: 'SUBTOTAL(109,G8:G9)',
      result: 18,
    });
  });

  it('CP-EX.1b respeta los filtros y avisa si no hay datos', async () => {
    expect((await leer(await pedir('products?q=FA').expect(200))).filas).toHaveLength(1);
    const { hoja } = await leer(await pedir('products?estado=SIN_STOCK').expect(200));
    expect(hoja.getRow(8).getCell(1).value).toMatch(/No hay datos/);
  });

  it('CP-EX.2 en movimientos, la venta anulada figura pero no suma', async () => {
    const { hoja, filas } = await leer(await pedir('movements?tipo=VENTA').expect(200));
    expect(filas).toHaveLength(2);
    expect(filas.map((f) => f['Total vendido']).sort()).toEqual([2420, null]);
    expect(filas.filter((f) => f['Situación'] === 'Anulado')).toHaveLength(1);
    expect(hoja.getRow(5).getCell(7).value).toBe(2420);
  });

  it('CP-EX.3 rentabilidad del mes', async () => {
    const { filas } = await leer(await pedir('profitability').expect(200));
    expect(filas.find((f) => f['Código'] === 'FA-220')).toMatchObject({
      'Precio neto': 1000,
      'Margen bruto': 400,
      '% bruto': 0.4,
      'Unidades vendidas': 2,
      'Bruto del mes': 800,
    });
  });

  it('CP-EX.4 permisos: EMPLEADO sin costos ni rentabilidad, CONTADOR sin inventario', async () => {
    const { titulos } = await leer(await pedir('products', empleada).expect(200));
    expect(titulos.some((x) => /costo|margen/i.test(x))).toBe(false);
    await pedir('profitability', empleada).expect(403);
    await pedir('products', contador).expect(403);
    await pedir('movements', contador).expect(200);
    await pedir('profitability', contador).expect(200);
  });
});
