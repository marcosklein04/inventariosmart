import { Module } from '@nestjs/common';
import { MovementsModule } from '../movements/movements.module';
import { TiendaNubeApi } from './tiendanube.api';
import { TiendaNubeController } from './tiendanube.controller';
import { TiendaNubeCron } from './tiendanube.cron';
import { TiendaNubeService } from './tiendanube.service';

/** HU-20: ventas y stock de Tienda Nube. */
@Module({
  imports: [MovementsModule],
  controllers: [TiendaNubeController],
  providers: [TiendaNubeService, TiendaNubeApi, TiendaNubeCron],
})
export class TiendaNubeModule {}
