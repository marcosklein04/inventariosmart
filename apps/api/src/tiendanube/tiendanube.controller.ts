import {
  Body,
  Controller,
  Delete,
  Get,
  Headers,
  HttpCode,
  HttpStatus,
  Param,
  ParseUUIDPipe,
  Post,
  Req,
} from '@nestjs/common';
import {
  ApiBadRequestResponse,
  ApiBearerAuth,
  ApiBody,
  ApiConflictResponse,
  ApiExcludeEndpoint,
  ApiForbiddenResponse,
  ApiNoContentResponse,
  ApiNotFoundResponse,
  ApiOkResponse,
  ApiOperation,
  ApiPaymentRequiredResponse,
  ApiServiceUnavailableResponse,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import { SkipThrottle } from '@nestjs/throttler';
import {
  type TiendaNubeEstado,
  type TiendaNubeVuelta,
  TiendaNubeVueltaSchema,
} from '@inventariosmart/shared';
import type { Request } from 'express';
import { Public } from '../common/decorators/public.decorator';
import { RequierePlan, Roles } from '../common/decorators/roles.decorator';
import { ApiErrorDto } from '../common/dto/api-error.dto';
import { ZodValidationPipe } from '../common/pipes/zod-validation.pipe';
import { TiendaNubeEstadoDto, TiendaNubeUrlDto, TiendaNubeVueltaBodyDto } from './tiendanube.dto';
import { TiendaNubeService } from './tiendanube.service';

const FIRMA = 'x-linkedstore-hmac-sha256';
type ConCuerpoCrudo = Request & { rawBody?: Buffer };

@ApiTags('tienda-nube')
@ApiBearerAuth()
@ApiUnauthorizedResponse({ type: ApiErrorDto })
@ApiForbiddenResponse({ type: ApiErrorDto, description: 'Sólo DUENIO' })
@ApiPaymentRequiredResponse({ type: ApiErrorDto, description: 'Requiere PRO (PLAN_REQUERIDO)' })
@Controller('integrations/tiendanube')
@RequierePlan('PRO')
@Roles('DUENIO')
export class TiendaNubeController {
  constructor(private readonly tiendaNube: TiendaNubeService) {}

  @Get()
  @ApiOperation({ summary: 'Conexión, vínculos, diferencias de stock y pedidos para revisar' })
  @ApiOkResponse({ type: TiendaNubeEstadoDto })
  estado(): Promise<TiendaNubeEstado> {
    return this.tiendaNube.estado();
  }

  @Post('connect')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({ summary: 'Empezar la conexión: devuelve la página donde se autoriza' })
  @ApiOkResponse({ type: TiendaNubeUrlDto })
  @ApiServiceUnavailableResponse({ type: ApiErrorDto })
  conectar(): TiendaNubeUrlDto {
    return this.tiendaNube.conectar();
  }

  @Post('callback')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({ summary: 'Terminar la conexión con lo que devolvió Tienda Nube' })
  @ApiBody({ type: TiendaNubeVueltaBodyDto })
  @ApiOkResponse({ type: TiendaNubeEstadoDto })
  @ApiBadRequestResponse({ type: ApiErrorDto, description: 'Autorización vencida o ajena' })
  @ApiConflictResponse({ type: ApiErrorDto, description: 'La tienda es de otro comercio' })
  @ApiServiceUnavailableResponse({ type: ApiErrorDto })
  volver(
    @Body(new ZodValidationPipe(TiendaNubeVueltaSchema)) body: TiendaNubeVuelta,
  ): Promise<TiendaNubeEstado> {
    return this.tiendaNube.volver(body);
  }

  @Post('sync')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({ summary: 'Sincronizar ahora: vínculos, pedidos y stock' })
  @ApiOkResponse({ type: TiendaNubeEstadoDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({ type: ApiErrorDto, description: 'Hay que volver a conectar la tienda' })
  @ApiServiceUnavailableResponse({ type: ApiErrorDto })
  sincronizar(): Promise<TiendaNubeEstado> {
    return this.tiendaNube.sincronizar();
  }

  @Post('stock')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({
    summary: 'Empezar a enviar el stock',
    description: 'Desde acá el stock de InventarioSmart reemplaza al de la tienda.',
  })
  @ApiOkResponse({ type: TiendaNubeEstadoDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiConflictResponse({ type: ApiErrorDto, description: 'Tienda con varios depósitos' })
  @ApiServiceUnavailableResponse({ type: ApiErrorDto })
  activarStock(): Promise<TiendaNubeEstado> {
    return this.tiendaNube.activarStock();
  }

  @Post('orders/:id/register')
  @HttpCode(HttpStatus.OK)
  @ApiOperation({ summary: 'Volver a intentar un pedido que quedó para revisar' })
  @ApiOkResponse({ type: TiendaNubeEstadoDto })
  @ApiNotFoundResponse({ type: ApiErrorDto })
  @ApiServiceUnavailableResponse({ type: ApiErrorDto })
  registrar(
    @Param('id', new ParseUUIDPipe({ version: '4' })) id: string,
  ): Promise<TiendaNubeEstado> {
    return this.tiendaNube.registrar(id);
  }

  /** Sin exigir plan: quien baja a FREE tiene que poder cortar el acceso. */
  @Delete()
  @RequierePlan('FREE')
  @HttpCode(HttpStatus.NO_CONTENT)
  @ApiOperation({ summary: 'Desconectar: borra la credencial y los vínculos, no las ventas' })
  @ApiNoContentResponse()
  desconectar(): Promise<void> {
    return this.tiendaNube.desconectar();
  }

  @Post('webhook')
  @Public()
  @SkipThrottle({ global: true })
  @HttpCode(HttpStatus.OK)
  @ApiExcludeEndpoint()
  aviso(@Req() req: ConCuerpoCrudo, @Headers(FIRMA) firma?: string): Promise<void> {
    return this.tiendaNube.recibirAviso(req.rawBody, firma);
  }

  @Post('webhook/store-redact')
  @Public()
  @SkipThrottle({ global: true })
  @HttpCode(HttpStatus.OK)
  @ApiExcludeEndpoint()
  borrarTienda(@Req() req: ConCuerpoCrudo, @Headers(FIRMA) firma?: string): Promise<void> {
    return this.tiendaNube.borrarTienda(req.rawBody, firma);
  }

  /** `customers/redact` y `customers/data_request`: no se guarda ningún dato de compradores. */
  @Post('webhook/customers')
  @Public()
  @HttpCode(HttpStatus.OK)
  @ApiExcludeEndpoint()
  compradores(): void {}
}
