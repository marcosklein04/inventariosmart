import { Module } from '@nestjs/common';
import { MovementsModule } from '../movements/movements.module';
import { ProductsModule } from '../products/products.module';
import { ProfitabilityModule } from '../profitability/profitability.module';
import { ExportController } from './export.controller';

/** Descarga en Excel de los listados. Reutiliza sus servicios: mismos filtros y mismas cuentas. */
@Module({
  imports: [ProductsModule, MovementsModule, ProfitabilityModule],
  controllers: [ExportController],
})
export class ExportModule {}
