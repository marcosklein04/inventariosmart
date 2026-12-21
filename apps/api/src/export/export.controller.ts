import { applyDecorators, Controller, Get, Query, StreamableFile } from '@nestjs/common';
import {
  ApiBadRequestResponse,
  ApiBearerAuth,
  ApiForbiddenResponse,
  ApiOkResponse,
  ApiOperation,
  ApiProduces,
  ApiQuery,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import {
  ESTADOS_STOCK,
  ETIQUETA_CANAL_VENTA,
  ETIQUETA_MOTIVO,
  ETIQUETA_TIPO,
  type EstadoStock,
  type Movimiento,
  type MovimientosQuery,
  MovimientosQuerySchema,
  type Producto,
  type ProductosQuery,
  ProductosQuerySchema,
  type RentabilidadProducto,
  type RentabilidadQuery,
  RentabilidadQuerySchema,
  TIPOS_MOVIMIENTO,
} from '@inventariosmart/shared';
import { type AuthUser, CurrentUser } from '../common/decorators/current-user.decorator';
import { Roles } from '../common/decorators/roles.decorator';
import { ApiErrorDto } from '../common/dto/api-error.dto';
import { validacion } from '../common/errors';
import { ZodValidationPipe } from '../common/pipes/zod-validation.pipe';
import { MovementsService } from '../movements/movements.service';
import { ProductsService } from '../products/products.service';
import { ProfitabilityService } from '../profitability/profitability.service';
import { armarExcel, type ColumnaExcel, type PlanillaExcel } from './excel';

const XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

// ponytail: el libro se arma entero en memoria; si hace falta más, usar el WorkbookWriter por
// streaming de exceljs.
const TOPE_FILAS = 10_000;

const DescargaExcel = () =>
  applyDecorators(
    ApiProduces(XLSX),
    ApiOkResponse({ schema: { type: 'string', format: 'binary' } }),
    ApiBadRequestResponse({
      type: ApiErrorDto,
      description: `Parámetros inválidos o más de ${TOPE_FILAS} filas`,
    }),
  );

const NOMBRE_ESTADO: Record<EstadoStock, string> = {
  OK: 'OK',
  BAJO: 'Bajo',
  SIN_STOCK: 'Sin stock',
};
const COLOR_ESTADO = { OK: 'ok', BAJO: 'warn', SIN_STOCK: 'crit' } as const;

const num = (v: string | null | undefined) => (v === null || v === undefined ? null : Number(v));
const pct = (v: string | null) => (v === null ? null : Number(v) / 100);
const signo = (v: string | null) =>
  v === null ? undefined : Number(v) < 0 ? ('crit' as const) : ('ok' as const);
const dia = (iso: string) =>
  new Date(iso).toLocaleDateString('es-AR', { timeZone: 'America/Argentina/Buenos_Aires' });

/** Lo vendido, con IVA; una venta anulada no suma. */
const importe = (m: Movimiento) =>
  m.tipo === 'VENTA' && !m.anuladoPorId && m.precioUnitario !== null
    ? Number(m.precioUnitario) * m.cantidad
    : null;

/** Descargas en .xlsx de los listados, con los mismos permisos y filtros que en pantalla. */
@ApiTags('exportacion')
@ApiBearerAuth()
@ApiUnauthorizedResponse({ type: ApiErrorDto })
@ApiForbiddenResponse({ type: ApiErrorDto, description: 'Rol sin permiso (SIN_PERMISO)' })
@Controller('export')
export class ExportController {
  constructor(
    private readonly products: ProductsService,
    private readonly movements: MovementsService,
    private readonly profitability: ProfitabilityService,
  ) {}

  @Get('products')
  @Roles('DUENIO', 'EMPLEADO')
  @ApiOperation({
    summary: 'Descargar el inventario en Excel',
    description: 'Mismos filtros que el listado. El rol EMPLEADO no recibe costos.',
  })
  @ApiQuery({ name: 'q', required: false })
  @ApiQuery({ name: 'estado', required: false, enum: ESTADOS_STOCK })
  @ApiQuery({ name: 'activo', required: false, enum: ['true', 'false'] })
  @DescargaExcel()
  async productos(
    @CurrentUser() user: AuthUser,
    @Query(new ZodValidationPipe(ProductosQuerySchema)) q: ProductosQuery,
  ): Promise<StreamableFile> {
    const filas = completas(
      await this.products.listar({ ...q, cursor: undefined, limit: TOPE_FILAS }),
    );
    const verCostos = user.rol !== 'EMPLEADO';
    const aCosto = (p: Producto) => Number(p.costoReposicion) * p.stockActual;
    const costos: ColumnaExcel<Producto>[] = [
      {
        titulo: 'Costo (sin IVA)',
        ancho: 15,
        formato: 'monto',
        valor: (p) => num(p.costoReposicion),
      },
      { titulo: 'Stock a costo', ancho: 17, formato: 'monto', total: true, valor: aCosto },
    ];
    return excel({
      titulo: 'Inventario',
      comercio: user.comercio.nombre,
      detalle: [
        q.activo ? 'Productos activos' : 'Productos dados de baja',
        q.estado && `Estado: ${NOMBRE_ESTADO[q.estado]}`,
        q.q && `Búsqueda: "${q.q}"`,
      ]
        .filter(Boolean)
        .join(' · '),
      indicadores: [
        { etiqueta: 'Productos', valor: filas.length, formato: 'entero' },
        {
          etiqueta: 'Unidades en stock',
          valor: filas.reduce((s, p) => s + p.stockActual, 0),
          formato: 'entero',
        },
        {
          etiqueta: 'Para reponer (bajo o sin stock)',
          valor: filas.filter((p) => p.estadoStock !== 'OK').length,
          formato: 'entero',
        },
        ...(verCostos
          ? [
              {
                etiqueta: 'Stock a costo (sin IVA)',
                valor: filas.reduce((s, p) => s + aCosto(p), 0),
                formato: 'monto' as const,
              },
            ]
          : []),
      ],
      columnas: [
        { titulo: 'Código', ancho: 16, valor: (p) => p.codigo },
        { titulo: 'Producto', ancho: 38, valor: (p) => p.nombre },
        { titulo: 'Categoría', ancho: 18, valor: (p) => p.categoria },
        { titulo: 'Proveedor', ancho: 22, valor: (p) => p.proveedorPrincipal?.nombre ?? null },
        {
          titulo: 'Precio (con IVA)',
          ancho: 15,
          formato: 'monto',
          valor: (p) => num(p.precioVenta),
        },
        { titulo: 'IVA', ancho: 9, formato: 'pct', valor: (p) => pct(p.alicuotaIva) },
        {
          titulo: 'Stock',
          ancho: 10,
          formato: 'entero',
          total: true,
          valor: (p) => p.stockActual,
        },
        { titulo: 'Stock mínimo', ancho: 11, formato: 'entero', valor: (p) => p.stockSeguridad },
        {
          titulo: 'Estado',
          ancho: 12,
          valor: (p) => NOMBRE_ESTADO[p.estadoStock],
          color: (p) => COLOR_ESTADO[p.estadoStock],
        },
        ...(verCostos ? costos : []),
      ],
      filas,
    });
  }

  @Get('movements')
  @Roles('DUENIO', 'EMPLEADO', 'CONTADOR')
  @ApiOperation({
    summary: 'Descargar los movimientos en Excel',
    description: 'Mismos filtros que el historial. Las ventas anuladas figuran, pero no suman.',
  })
  @ApiQuery({ name: 'productoId', required: false, format: 'uuid' })
  @ApiQuery({ name: 'tipo', required: false, enum: TIPOS_MOVIMIENTO })
  @ApiQuery({ name: 'desde', required: false, description: 'ISO 8601, inclusive' })
  @ApiQuery({ name: 'hasta', required: false, description: 'ISO 8601, inclusive' })
  @DescargaExcel()
  async movimientos(
    @CurrentUser() user: AuthUser,
    @Query(new ZodValidationPipe(MovimientosQuerySchema)) q: MovimientosQuery,
  ): Promise<StreamableFile> {
    const filas = completas(
      await this.movements.listar({ ...q, cursor: undefined, limit: TOPE_FILAS }),
    );
    const ventas = filas.filter((m) => m.tipo === 'VENTA' && !m.anuladoPorId);
    return excel({
      titulo: 'Movimientos',
      comercio: user.comercio.nombre,
      detalle: [
        q.desde || q.hasta
          ? `Período: ${[q.desde && `desde el ${dia(q.desde)}`, q.hasta && `hasta el ${dia(q.hasta)}`].filter(Boolean).join(' ')}`
          : 'Historial completo',
        q.tipo && `Tipo: ${ETIQUETA_TIPO[q.tipo]}`,
        q.productoId && filas[0] && `Producto: ${filas[0].producto.nombre}`,
      ]
        .filter(Boolean)
        .join(' · '),
      indicadores: [
        { etiqueta: 'Movimientos', valor: filas.length, formato: 'entero' },
        { etiqueta: 'Ventas', valor: ventas.length, formato: 'entero' },
        {
          etiqueta: 'Unidades vendidas',
          valor: ventas.reduce((s, m) => s + m.cantidad, 0),
          formato: 'entero',
        },
        {
          etiqueta: 'Total vendido (con IVA)',
          valor: ventas.reduce((s, m) => s + (importe(m) ?? 0), 0),
          formato: 'monto',
        },
      ],
      columnas: [
        { titulo: 'Fecha', ancho: 17, formato: 'fecha', valor: (m) => new Date(m.fecha) },
        { titulo: 'Tipo', ancho: 11, valor: (m) => ETIQUETA_TIPO[m.tipo] },
        {
          titulo: 'Canal',
          ancho: 13,
          valor: (m) => (m.tipo === 'VENTA' ? ETIQUETA_CANAL_VENTA[m.canal] : null),
        },
        { titulo: 'Código', ancho: 16, valor: (m) => m.producto.codigo },
        { titulo: 'Producto', ancho: 36, valor: (m) => m.producto.nombre },
        {
          titulo: 'Cantidad',
          ancho: 11,
          formato: 'entero',
          valor: (m) => m.efectoStock,
          color: (m) => (m.efectoStock < 0 ? 'crit' : 'ok'),
        },
        { titulo: 'Stock', ancho: 10, formato: 'entero', valor: (m) => m.stockResultante },
        {
          titulo: 'Precio unitario',
          ancho: 15,
          formato: 'monto',
          valor: (m) => num(m.precioUnitario),
        },
        { titulo: 'Total vendido', ancho: 17, formato: 'monto', total: true, valor: importe },
        {
          titulo: 'Motivo',
          ancho: 22,
          valor: (m) => (m.motivo ? ETIQUETA_MOTIVO[m.motivo] : null),
        },
        { titulo: 'Registró', ancho: 20, valor: (m) => m.usuario.nombre },
        {
          titulo: 'Situación',
          ancho: 12,
          valor: (m) => (m.anuladoPorId ? 'Anulado' : null),
          color: () => 'crit',
        },
        { titulo: 'Observación', ancho: 32, valor: (m) => m.observacion },
      ],
      filas,
    });
  }

  @Get('profitability')
  @Roles('DUENIO', 'CONTADOR')
  @ApiOperation({ summary: 'Descargar la rentabilidad del mes en Excel' })
  @ApiQuery({ name: 'periodo', required: false, example: '2026-09' })
  @ApiQuery({ name: 'q', required: false })
  @DescargaExcel()
  async rentabilidad(
    @CurrentUser() user: AuthUser,
    @Query(new ZodValidationPipe(RentabilidadQuerySchema)) q: RentabilidadQuery,
  ): Promise<StreamableFile> {
    const [lista, r] = await Promise.all([
      this.profitability.listar({ ...q, cursor: undefined, limit: TOPE_FILAS }),
      this.profitability.resumen(q.periodo),
    ]);
    const [anio, mes] = lista.periodo.split('-');
    return excel<RentabilidadProducto>({
      titulo: 'Rentabilidad',
      comercio: user.comercio.nombre,
      detalle: [
        `Período ${mes}/${anio}`,
        'Márgenes sin IVA, con el costo de reposición actual',
        q.q && `Búsqueda: "${q.q}"`,
      ]
        .filter(Boolean)
        .join(' · '),
      indicadores: [
        { etiqueta: 'Ventas netas del mes', valor: Number(r.ventasNetas), formato: 'monto' },
        { etiqueta: 'Margen bruto del mes', valor: Number(r.margenBruto), formato: 'monto' },
        { etiqueta: 'Gastos del mes', valor: Number(r.gastos), formato: 'monto' },
        {
          etiqueta: 'Margen neto del mes',
          valor: num(r.margenNeto) ?? 'No calculable',
          formato: 'monto',
        },
      ],
      columnas: [
        { titulo: 'Código', ancho: 16, valor: (i) => i.producto.codigo },
        { titulo: 'Producto', ancho: 38, valor: (i) => i.producto.nombre },
        {
          titulo: 'Precio (con IVA)',
          ancho: 15,
          formato: 'monto',
          valor: (i) => num(i.precioVenta),
        },
        { titulo: 'Precio neto', ancho: 15, formato: 'monto', valor: (i) => num(i.precioNeto) },
        { titulo: 'Costo', ancho: 15, formato: 'monto', valor: (i) => num(i.costoReposicion) },
        {
          titulo: 'Margen bruto',
          ancho: 15,
          formato: 'monto',
          valor: (i) => num(i.margenBruto),
          color: (i) => signo(i.margenBruto),
        },
        { titulo: '% bruto', ancho: 10, formato: 'pct', valor: (i) => pct(i.margenBrutoPct) },
        {
          titulo: 'Unidades vendidas',
          ancho: 12,
          formato: 'entero',
          total: true,
          valor: (i) => i.unidadesVendidas,
        },
        {
          titulo: 'Bruto del mes',
          ancho: 17,
          formato: 'monto',
          total: true,
          valor: (i) => num(i.margenBrutoMes),
        },
        {
          titulo: 'Margen neto',
          ancho: 15,
          formato: 'monto',
          valor: (i) => num(i.margenNeto),
          color: (i) => signo(i.margenNeto),
        },
        { titulo: '% neto', ancho: 10, formato: 'pct', valor: (i) => pct(i.margenNetoPct) },
      ],
      filas: completas(lista),
    });
  }
}

/** Nunca se entrega una planilla recortada sin avisar. */
function completas<T>(lista: { items: T[]; siguienteCursor: string | null }): T[] {
  if (lista.siguienteCursor) {
    throw validacion(
      `Son más de ${TOPE_FILAS.toLocaleString('es-AR')} filas. Acotá la búsqueda o el rango de fechas y volvé a descargar.`,
    );
  }
  return lista.items;
}

async function excel<T>(planilla: PlanillaExcel<T>): Promise<StreamableFile> {
  return new StreamableFile(await armarExcel(planilla), {
    type: XLSX,
    disposition: `attachment; filename="${planilla.titulo.toLowerCase()}.xlsx"`,
  });
}
