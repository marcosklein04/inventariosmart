import { Module } from '@nestjs/common';
import { AlertsModule } from '../alerts/alerts.module';
import { MovementsModule } from '../movements/movements.module';
import { PrismaModule } from '../prisma/prisma.module';
import { PurchaseOrdersController } from './purchase-orders.controller';
import { PurchaseOrdersService } from './purchase-orders.service';

/** Órdenes de compra en modo copiloto (HU-07, RN-06). */
@Module({
  imports: [PrismaModule, AlertsModule, MovementsModule],
  controllers: [PurchaseOrdersController],
  providers: [PurchaseOrdersService],
  exports: [PurchaseOrdersService],
})
export class PurchaseOrdersModule {}
