import type { Workbook } from 'exceljs';

/** Hora de Buenos Aires: sin horario de verano, el desfase es fijo. */
const DESFASE_MS = 3 * 60 * 60_000;

/** Paleta clara de la web (ADR 0022), en ARGB. */
const COLOR = {
  tinta: 'FF1F1A14',
  ambar: 'FFE0A54A',
  crema: 'FFF4EFE6',
  papel: 'FFFBF8F2',
  linea: 'FFE3DACB',
  gris: 'FF5C5244',
  ok: 'FF2F7D55',
  warn: 'FFB4561F',
  crit: 'FFBF3A30',
} as const;

const FORMATO = {
  monto: '"$" #,##0.00;[Red]-"$" #,##0.00',
  entero: '#,##0;[Red]-#,##0',
  pct: '0.0%;[Red]-0.0%',
  fecha: 'dd/mm/yyyy hh:mm',
} as const;
type Formato = keyof typeof FORMATO;

type Valor = string | number | Date | null;

export interface ColumnaExcel<T> {
  titulo: string;
  ancho: number;
  valor: (fila: T) => Valor;
  formato?: Formato;
  /** Suma al pie; respeta los filtros que se apliquen en Excel. */
  total?: boolean;
  color?: (fila: T) => 'ok' | 'warn' | 'crit' | undefined;
}

export interface PlanillaExcel<T> {
  titulo: string;
  comercio: string;
  /** Qué incluye: período, filtros aplicados. */
  detalle: string;
  /** Hasta 4: cada uno ocupa dos columnas. */
  indicadores: { etiqueta: string; valor: string | number; formato?: Formato }[];
  columnas: ColumnaExcel<T>[];
  filas: T[];
}

const relleno = (argb: string) =>
  ({ type: 'pattern', pattern: 'solid', fgColor: { argb } }) as const;

const aCelda = (v: Valor) => (v instanceof Date ? new Date(v.getTime() - DESFASE_MS) : v);

/** Arma un .xlsx de una hoja: portada, indicadores, tabla con filtros y totales, lista para imprimir. */
export async function armarExcel<T>(p: PlanillaExcel<T>): Promise<Buffer> {
  // Carga diferida, como en la importación: exceljs es pesado.
  const ExcelJS = await import('exceljs');
  const libro: Workbook = new ExcelJS.Workbook();
  libro.creator = 'InventarioSmart';
  libro.created = new Date();

  const FILA_ENCABEZADO = 7;
  const n = p.columnas.length;
  const hoja = libro.addWorksheet(p.titulo, {
    views: [{ state: 'frozen', ySplit: FILA_ENCABEZADO, showGridLines: false }],
    pageSetup: {
      paperSize: 9, // A4
      orientation: 'landscape',
      fitToPage: true,
      fitToWidth: 1,
      fitToHeight: 0,
      printTitlesRow: `${FILA_ENCABEZADO}:${FILA_ENCABEZADO}`,
      margins: { left: 0.4, right: 0.4, top: 0.5, bottom: 0.6, header: 0.3, footer: 0.3 },
    },
    headerFooter: { oddFooter: '&L&8InventarioSmart&R&8Página &P de &N' },
  });
  hoja.columns = p.columnas.map((c) => ({ width: c.ancho }));

  // Portada
  hoja.mergeCells(1, 1, 1, n);
  hoja.mergeCells(2, 1, 2, n);
  hoja.getRow(1).height = 34;
  hoja.getRow(2).height = 20;
  const titulo = hoja.getCell(1, 1);
  titulo.value = `${p.titulo} · ${p.comercio}`;
  titulo.font = { name: 'Calibri', size: 18, bold: true, color: { argb: COLOR.papel } };
  titulo.fill = relleno(COLOR.tinta);
  titulo.alignment = { vertical: 'middle', indent: 1 };
  const generado = new Date().toLocaleString('es-AR', {
    timeZone: 'America/Argentina/Buenos_Aires',
    dateStyle: 'short',
    timeStyle: 'short',
  });
  const detalle = hoja.getCell(2, 1);
  detalle.value = `${p.detalle} · Generado el ${generado}`;
  detalle.font = { name: 'Calibri', size: 10, color: { argb: COLOR.ambar } };
  detalle.fill = relleno(COLOR.tinta);
  detalle.alignment = { vertical: 'middle', indent: 1 };

  // Indicadores
  hoja.getRow(5).height = 26;
  p.indicadores.forEach((k, i) => {
    const col = i * 2 + 1;
    hoja.mergeCells(4, col, 4, col + 1);
    hoja.mergeCells(5, col, 5, col + 1);
    const etiqueta = hoja.getCell(4, col);
    etiqueta.value = k.etiqueta;
    etiqueta.font = { name: 'Calibri', size: 9, color: { argb: COLOR.gris } };
    const valor = hoja.getCell(5, col);
    valor.value = k.valor;
    if (k.formato) valor.numFmt = FORMATO[k.formato];
    valor.font = { name: 'Calibri', size: 15, bold: true, color: { argb: COLOR.tinta } };
    for (const c of [etiqueta, valor]) {
      c.fill = relleno(COLOR.crema);
      // shrinkToFit: un monto que no entra se achica en vez de verse como ####.
      c.alignment = { horizontal: 'left', vertical: 'middle', indent: 1, shrinkToFit: true };
      c.border = { left: { style: 'thick', color: { argb: COLOR.ambar } } };
    }
  });

  // Tabla
  const alineacion = (c: ColumnaExcel<T>) =>
    c.formato && c.formato !== 'fecha' ? ('right' as const) : ('left' as const);
  const encabezado = hoja.getRow(FILA_ENCABEZADO);
  encabezado.height = 30;
  p.columnas.forEach((c, i) => {
    const celda = encabezado.getCell(i + 1);
    celda.value = c.titulo;
    celda.font = { name: 'Calibri', size: 11, bold: true, color: { argb: COLOR.tinta } };
    celda.fill = relleno(COLOR.ambar);
    celda.alignment = { horizontal: alineacion(c), vertical: 'middle', indent: 1, wrapText: true };
  });
  p.filas.forEach((f, r) => {
    const fila = hoja.getRow(FILA_ENCABEZADO + 1 + r);
    p.columnas.forEach((c, i) => {
      const celda = fila.getCell(i + 1);
      const color = c.color?.(f);
      celda.value = aCelda(c.valor(f));
      if (c.formato) celda.numFmt = FORMATO[c.formato];
      celda.font = {
        name: 'Calibri',
        size: 11,
        bold: !!color,
        color: { argb: color ? COLOR[color] : COLOR.tinta },
      };
      celda.alignment = {
        horizontal: alineacion(c),
        vertical: 'middle',
        indent: 1,
        shrinkToFit: !!c.formato,
      };
      celda.border = { bottom: { style: 'thin', color: { argb: COLOR.linea } } };
      if (r % 2 === 1) celda.fill = relleno(COLOR.papel);
    });
  });

  if (p.filas.length === 0) {
    hoja.getCell(FILA_ENCABEZADO + 1, 1).value = 'No hay datos con estos filtros.';
    return Buffer.from(await libro.xlsx.writeBuffer());
  }

  const primera = FILA_ENCABEZADO + 1;
  const ultima = FILA_ENCABEZADO + p.filas.length;
  hoja.autoFilter = { from: { row: FILA_ENCABEZADO, column: 1 }, to: { row: ultima, column: n } };
  if (p.columnas.some((c) => c.total)) {
    const pie = hoja.getRow(ultima + 1);
    pie.height = 22;
    p.columnas.forEach((c, i) => {
      const celda = pie.getCell(i + 1);
      if (i === 0) celda.value = 'Total';
      if (c.total) {
        const letra = hoja.getColumn(i + 1).letter;
        celda.value = {
          // 109 = SUMA sin contar las filas que oculte un filtro.
          formula: `SUBTOTAL(109,${letra}${primera}:${letra}${ultima})`,
          result: p.filas.reduce((s, f) => s + (Number(c.valor(f)) || 0), 0),
        };
        if (c.formato) celda.numFmt = FORMATO[c.formato];
      }
      celda.font = { name: 'Calibri', size: 11, bold: true, color: { argb: COLOR.tinta } };
      celda.alignment = {
        horizontal: alineacion(c),
        vertical: 'middle',
        indent: 1,
        shrinkToFit: !!c.formato,
      };
      celda.fill = relleno(COLOR.crema);
      celda.border = { top: { style: 'medium', color: { argb: COLOR.ambar } } };
    });
  }
  return Buffer.from(await libro.xlsx.writeBuffer());
}
