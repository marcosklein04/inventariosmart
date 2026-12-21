import type { IncomingMessage, ServerResponse } from 'node:http';
import { type INestApplication } from '@nestjs/common';
import type { NestExpressApplication } from '@nestjs/platform-express';
import { ConfigService } from '@nestjs/config';
import { NestFactory } from '@nestjs/core';
import { DocumentBuilder, type OpenAPIObject, SwaggerModule } from '@nestjs/swagger';
import helmet from 'helmet';
import { Logger } from 'nestjs-pino';
import { AppModule } from './app.module';
import { TenantContext } from './auth/tenant-context';
import type { Env } from './config/env';

export const API_PREFIX = 'api/v1';
export const LIMITE_JSON = '2mb';
const RUTA_AVISOS = '/integrations/tiendanube/webhook';

/** Crea la aplicación con toda la configuración transversal, sin escuchar en un puerto. */
export async function crearApp(): Promise<INestApplication> {
  const app = await NestFactory.create(AppModule, { bufferLogs: true });
  app.useLogger(app.get(Logger));
  configurarApp(app);
  return app;
}

/** Configuración compartida entre main.ts y los tests e2e. */
export function configurarApp(app: INestApplication): void {
  const config = app.get(ConfigService<Env, true>);
  app.setGlobalPrefix(API_PREFIX);
  // Una remarcación o una importación de 5.000 productos supera los 100 kB por defecto.
  (app as NestExpressApplication).useBodyParser('json', {
    limit: LIMITE_JSON,
    // La firma de los avisos de Tienda Nube se calcula sobre el cuerpo tal como llegó.
    verify: (req: IncomingMessage & { rawBody?: Buffer }, _res: ServerResponse, buf: Buffer) => {
      if (req.url?.includes(RUTA_AVISOS)) req.rawBody = buf;
    },
  });
  // Detrás del proxy, req.ip tiene que ser la del cliente: si no, el límite de pedidos es uno para todos.
  // Sólo se confía en proxies de redes privadas; desde internet la cabecera se ignora.
  (app as NestExpressApplication).set('trust proxy', ['loopback', 'linklocal', 'uniquelocal']);
  app.use(TenantContext.middleware);
  app.use(helmet());
  app.enableCors({
    origin: config.get('CORS_ORIGINS', { infer: true }),
    credentials: false,
    methods: ['GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'],
    allowedHeaders: ['Authorization', 'Content-Type', 'Idempotency-Key'],
  });
  app.enableShutdownHooks();
}

export function crearDocumentoOpenApi(app: INestApplication): OpenAPIObject {
  const builder = new DocumentBuilder()
    .setTitle('InventarioSmart API')
    .setDescription(
      'API REST de InventarioSmart. Todas las rutas salvo /health requieren `Authorization: Bearer <ID token de Firebase>`.',
    )
    .setVersion('0.1.0')
    .addBearerAuth({ type: 'http', scheme: 'bearer', bearerFormat: 'JWT' })
    .addServer('http://localhost:3000', 'Desarrollo local')
    .build();
  return SwaggerModule.createDocument(app, builder);
}
