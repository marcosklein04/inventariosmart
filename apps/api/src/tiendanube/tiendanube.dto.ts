import { ApiProperty } from '@nestjs/swagger';

export class LineaPedidoTiendaDto {
  @ApiProperty()
  id!: string;

  @ApiProperty()
  varianteId!: string;

  @ApiProperty({ example: 'Filtro Aire FA-220' })
  nombre!: string;

  @ApiProperty({ nullable: true, type: String, example: 'FA-220' })
  sku!: string | null;

  @ApiProperty({ example: 2 })
  cantidad!: number;

  @ApiProperty({ example: '3500.00', description: 'Unitario con su parte del descuento' })
  precio!: string;
}

export class PedidoTiendaDto {
  @ApiProperty({ format: 'uuid' })
  id!: string;

  @ApiProperty({ example: '306' })
  numero!: string;

  @ApiProperty({ nullable: true, type: String })
  motivo!: string | null;

  @ApiProperty({ type: LineaPedidoTiendaDto, isArray: true })
  lineas!: LineaPedidoTiendaDto[];

  @ApiProperty({ format: 'date-time' })
  creadoEn!: string;
}

export class DiferenciaStockDto {
  @ApiProperty({ example: 'FA-220' })
  codigo!: string;

  @ApiProperty({ example: 'Filtro Aire FA-220' })
  nombre!: string;

  @ApiProperty({ example: 8 })
  stockLocal!: number;

  @ApiProperty({ nullable: true, type: Number, description: 'Null: sin límite en la tienda' })
  stockTienda!: number | null;
}

export class TiendaConectadaDto {
  @ApiProperty()
  nombre!: string;

  @ApiProperty({ format: 'date-time' })
  conectadaEn!: string;

  @ApiProperty({ nullable: true, type: String, format: 'date-time' })
  sincronizadaEn!: string | null;

  @ApiProperty({ description: 'El stock local se manda a la tienda' })
  enviaStock!: boolean;

  @ApiProperty({ description: 'Con varios depósitos en la tienda no se envía stock' })
  variosDepositos!: boolean;

  @ApiProperty({ description: 'Tienda Nube rechazó la conexión: hay que conectar de nuevo' })
  sinAcceso!: boolean;
}

export class TiendaNubeEstadoDto {
  @ApiProperty({ description: 'false: al servidor le faltan las claves de la app' })
  configurada!: boolean;

  @ApiProperty({ type: TiendaConectadaDto, nullable: true })
  tienda!: TiendaConectadaDto | null;

  @ApiProperty()
  vinculados!: number;

  @ApiProperty({ description: 'Productos activos sin variante en la tienda' })
  sinVincular!: number;

  @ApiProperty({ type: String, isArray: true, description: 'SKU sin producto acá' })
  soloEnTienda!: string[];

  @ApiProperty({ type: String, isArray: true, description: 'SKU usados en más de una variante' })
  repetidos!: string[];

  @ApiProperty({
    type: DiferenciaStockDto,
    isArray: true,
    description: 'Lo que cambiaría en la tienda al activar el envío de stock',
  })
  diferencias!: DiferenciaStockDto[];

  @ApiProperty({ type: PedidoTiendaDto, isArray: true })
  porRevisar!: PedidoTiendaDto[];
}

export class TiendaNubeUrlDto {
  @ApiProperty({ description: 'Página de Tienda Nube donde el dueño autoriza la app' })
  url!: string;
}

export class TiendaNubeVueltaBodyDto {
  @ApiProperty({ maxLength: 500 })
  code!: string;

  @ApiProperty({ maxLength: 500 })
  state!: string;
}
