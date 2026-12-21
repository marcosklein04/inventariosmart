import {
  Body,
  Controller,
  Get,
  HttpCode,
  HttpStatus,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  Query,
} from '@nestjs/common';
import {
  ApiBadRequestResponse,
  ApiBearerAuth,
  ApiBody,
  ApiConflictResponse,
  ApiCreatedResponse,
  ApiForbiddenResponse,
  ApiNotFoundResponse,
  ApiOkResponse,
  ApiOperation,
  ApiPaymentRequiredResponse,
  ApiQuery,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import {
  type ConfirmarOrden,
  ConfirmarOrdenSchema,
  ESTADOS_ORDEN,
  type ListaOrdenes,
  type OrdenCompra,
  type OrdenCreate,
  OrdenCreateSchema,
  type OrdenPatch,
  OrdenPatchSchema,
  type OrdenesQuery,
  OrdenesQuerySchema,
  type RecepcionOrden,
  RecepcionOrdenSchema,
  SEVERIDADES_SUGERENCIA,
  type SugerenciaOrdenes,
  type SugerenciaQuery,
  SugerenciaQuerySchema,
} from '@inventariosmart/shared';
import { RequierePlan, Roles } from '../common/decorators/roles.decorator';
import { ApiErrorDto } from '../common/dto/api-error.dto';
import { ZodValidationPipe } from '../common/pipes/zod-validation.pipe';
import {
  ConfirmarOrdenBodyDto,
  ListaOrdenesDto,
  OrdenCompraDto,
  OrdenCreateBodyDto,
  OrdenPatchBodyDto,
  RecepcionOrdenBodyDto,
  SugerenciaOrdenesDto,
} from './purchase-orders.dto';
import { PurchaseOrdersService } from './purchase-orders.service';

const UUID_V4 = new ParseUUIDPipe({ version: '4' });

@ApiTags('ordenes-de-compra')
@ApiBearerAuth()
@ApiUnauthorizedResponse({ type: ApiErrorDto })
@ApiForbiddenResponse({
  type: ApiErrorDto,
  description: 'EMPLEADO sin acceso; CONTADOR sólo lectura',
})
@ApiPaymentRequiredResponse({
  type: ApiErrorDto,
  description: 'Plan FREE: las órdenes requieren PRO (PLAN_REQUERIDO)',
})
@Controller('purchase-orders')
@RequierePlan('PRO')
@Roles('DUENIO', 'CONTADOR')
export class PurchaseOrdersController {
  constructor(private readonly ordenes: PurchaseOrdersService) {}

  @Get('suggest')
  @ApiOperation({
    summary: 'Sugerencia de órdenes por proveedor más conveniente (HU-07 criterio 1)',
    description:
      'Agrupa las alertas ACTIVA (CRITICA por defecto) por el proveedor de menor costo vigente; a igual costo, menor lead time y mayor confiabilidad; sin precios, el proveedor principal. Sólo lectura: no crea ni envía nada (RN-06).',
  })
  @ApiQuery({ name: 'severidad', required: false, enum: SEVERIDADES_SUGERENCIA })
  @ApiOkResponse({ type: SugerenciaOrdenesDto })
  sugerir(
    @Query(new ZodValidationPipe(SugerenciaQuerySchema)) query: SugerenciaQuery,
  ): Promise<SugerenciaOrdenes> {
    return this.ordenes.sugerir(query);
  }

  @Get()
  @ApiOperation({ summary: 'Órdenes del comercio, de la más reciente a la más antigua' })
  @ApiQuery({ name: 'estado', required: false, enum: [...ESTADOS_ORDEN, 'TODAS'] })
  @ApiQuery({ name: 'cursor', required: false })
  @ApiQuery({ name: 'limit', required: false, example: 25 })
  @ApiOkResponse({ type: ListaOrdenesDto })
  listar(
    @Query(new ZodValidationPipe(OrdenesQuerySchema)) query: OrdenesQuery,
  ): Promise<ListaOrdenes> {
    return this.ordenes.listar(query);
  }

  @Post()
  @Roles('DUENIO')
  @ApiOperation({ summary: 'Crear un borrador con el texto redactado automáticamente' })
  @ApiBody({ type: OrdenCreateBodyDto })
  @ApiCreatedResponse({ type: OrdenCompraDto })
  @ApiBadRequestResponse({ type: ApiErrorDto, description: 'VALIDACION con details por campo' })
  @ApiNotFoundResponse({ type: ApiErrorDto, description: 'Proveedor o producto de otro comercio' })
  crear(@Body(new ZodValidationPipe(OrdenCreateSchema)) body: OrdenCreate): Promise<OrdenCompra> {
    return this.ordenes.crear(body);
  }

  @Get(':id')
  @ApiOperation({ summary: 'Detalle con ítems, texto y datos de confirmación y envío' })
  @ApiOkResponse({ type: OrdenCompraDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  obtener(@Param('id', UUID_V4) id: string): Promise<OrdenCompra> {
    return this.ordenes.obtener(id);
  }

  @Patch(':id')
  @Roles('DUENIO')
  @ApiOperation({ summary: 'Editar un borrador: proveedor, ítems, notas, asunto y texto' })
  @ApiBody({ type: OrdenPatchBodyDto })
  @ApiOkResponse({ type: OrdenCompraDto })
  @ApiBadRequestResponse({ type: ApiErrorDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({ type: ApiErrorDto, description: 'La orden ya no está en BORRADOR' })
  editar(
    @Param('id', UUID_V4) id: string,
    @Body(new ZodValidationPipe(OrdenPatchSchema)) body: OrdenPatch,
  ): Promise<OrdenCompra> {
    return this.ordenes.editar(id, body);
  }

  @Post(':id/confirm')
  @Roles('DUENIO')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({
    summary: 'Confirmar con un clic (RN-06): atiende las alertas y envía la orden al proveedor',
    description:
      'El canal es el indicado o el que corresponde al proveedor. Por correo queda ENVIADA (o CONFIRMADA con motivoNoEnvio si el envío falla). Por WhatsApp queda CONFIRMADA con whatsappUrl: el dueño abre el enlace y envía el mensaje. Sin canal queda CONFIRMADA con motivoNoEnvio y el texto listo para copiar.',
  })
  @ApiBody({ type: ConfirmarOrdenBodyDto, required: false })
  @ApiOkResponse({ type: OrdenCompraDto })
  @ApiBadRequestResponse({
    type: ApiErrorDto,
    description: 'Al proveedor le faltan datos para ese canal (VALIDACION, details.canal)',
  })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({ type: ApiErrorDto, description: 'La orden ya fue confirmada o cancelada' })
  confirmar(
    @Param('id', UUID_V4) id: string,
    @Body(new ZodValidationPipe(ConfirmarOrdenSchema)) body: ConfirmarOrden,
  ): Promise<OrdenCompra> {
    return this.ordenes.confirmar(id, body);
  }

  @Post(':id/mark-sent')
  @Roles('DUENIO')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({
    summary: 'Marcar como enviada una orden confirmada (HU-16)',
    description:
      'El dueño avisa que ya la envió: por WhatsApp si se confirmó por ese canal, o por otro medio. Queda ENVIADA con fecha, canal y destinatario.',
  })
  @ApiOkResponse({ type: OrdenCompraDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({ type: ApiErrorDto, description: 'La orden no está CONFIRMADA' })
  marcarEnviada(@Param('id', UUID_V4) id: string): Promise<OrdenCompra> {
    return this.ordenes.marcarEnviada(id);
  }

  @Post(':id/receive')
  @Roles('DUENIO')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({
    summary: 'Registrar lo que llegó de una orden, total o parcial',
    description:
      'Registra un INGRESO por producto recibido. Queda RECIBIDA cuando llegó todo o con `cerrar`. `actualizadoEn` tiene que ser el de la orden que se está viendo: si cambió, responde 409.',
  })
  @ApiBody({ type: RecepcionOrdenBodyDto })
  @ApiOkResponse({ type: OrdenCompraDto })
  @ApiBadRequestResponse({ type: ApiErrorDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({
    type: ApiErrorDto,
    description: 'La orden no está confirmada ni enviada, o cambió desde que se abrió',
  })
  recibir(
    @Param('id', UUID_V4) id: string,
    @Body(new ZodValidationPipe(RecepcionOrdenSchema)) body: RecepcionOrden,
  ): Promise<OrdenCompra> {
    return this.ordenes.recibir(id, body);
  }

  @Post(':id/cancel')
  @Roles('DUENIO')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({
    summary: 'Cancelar una orden de la que no llegó nada (se conserva como CANCELADA)',
  })
  @ApiOkResponse({ type: OrdenCompraDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({
    type: ApiErrorDto,
    description: 'La orden ya está cerrada o recibida en parte',
  })
  cancelar(@Param('id', UUID_V4) id: string): Promise<OrdenCompra> {
    return this.ordenes.cancelar(id);
  }
}
