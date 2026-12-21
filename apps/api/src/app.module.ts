import { Module } from '@nestjs/common';
import { ConfigModule, ConfigService } from '@nestjs/config';
import { APP_FILTER, APP_GUARD } from '@nestjs/core';
import { ScheduleModule } from '@nestjs/schedule';
import { ThrottlerGuard, ThrottlerModule } from '@nestjs/throttler';
import { LoggerModule } from 'nestjs-pino';
import { AlertsModule } from './alerts/alerts.module';
import { AssistantModule } from './assistant/assistant.module';
import { AuthModule } from './auth/auth.module';
import { ComercioModule } from './comercio/comercio.module';
import { DashboardModule } from './dashboard/dashboard.module';
import { ExpensesModule } from './expenses/expenses.module';
import { ExportModule } from './export/export.module';
import { ApiExceptionFilter } from './common/filters/api-exception.filter';
import { type Env, validateEnv } from './config/env';
import { HealthModule } from './health/health.module';
import { ImportModule } from './import/import.module';
import { IndicatorsModule } from './indicators/indicators.module';
import { InsightsModule } from './insights/insights.module';
import { MeModule } from './me/me.module';
import { MovementsModule } from './movements/movements.module';
import { PlansModule } from './plans/plans.module';
import { PrismaModule } from './prisma/prisma.module';
import { ProductsModule } from './products/products.module';
import { ProfitabilityModule } from './profitability/profitability.module';
import { PurchaseOrdersModule } from './purchase-orders/purchase-orders.module';
import { ReportsModule } from './reports/reports.module';
import { RepricingModule } from './repricing/repricing.module';
import { DeadStockModule } from './dead-stock/dead-stock.module';
import { StockoutsModule } from './stockouts/stockouts.module';
import { SupplierComparisonModule } from './supplier-comparison/supplier-comparison.module';
import { SuppliersModule } from './suppliers/suppliers.module';
import { TiendaNubeModule } from './tiendanube/tiendanube.module';
import { UsersModule } from './users/users.module';

@Module({
  imports: [
    ConfigModule.forRoot({ isGlobal: true, validate: validateEnv, cache: true }),
    LoggerModule.forRootAsync({
      inject: [ConfigService],
      useFactory: (config: ConfigService<Env, true>) => ({
        pinoHttp: {
          level: config.get('LOG_LEVEL', { infer: true }),
          redact: ['req.headers.authorization', 'req.headers.cookie'],
          autoLogging: { ignore: (req) => req.url === '/api/v1/health' },
          transport:
            config.get('NODE_ENV', { infer: true }) === 'development'
              ? { target: 'pino-pretty', options: { colorize: true, singleLine: true } }
              : undefined,
        },
      }),
    }),
    ThrottlerModule.forRoot({ throttlers: [{ name: 'global', ttl: 60_000, limit: 120 }] }),
    ScheduleModule.forRoot(),
    PrismaModule,
    AuthModule,
    HealthModule,
    MeModule,
    ComercioModule,
    UsersModule,
    ProductsModule,
    MovementsModule,
    SuppliersModule,
    ExpensesModule,
    ProfitabilityModule,
    DashboardModule,
    ImportModule,
    ExportModule,
    AlertsModule,
    PurchaseOrdersModule,
    ReportsModule,
    IndicatorsModule,
    InsightsModule,
    RepricingModule,
    SupplierComparisonModule,
    AssistantModule,
    PlansModule,
    StockoutsModule,
    DeadStockModule,
    TiendaNubeModule,
  ],
  providers: [
    { provide: APP_FILTER, useClass: ApiExceptionFilter },
    { provide: APP_GUARD, useClass: ThrottlerGuard },
  ],
})
export class AppModule {}
