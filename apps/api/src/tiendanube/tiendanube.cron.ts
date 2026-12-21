import { Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Cron, Interval } from '@nestjs/schedule';
import type { Env } from '../config/env';
import { TiendaNubeService } from './tiendanube.service';

/**
 * El stock se manda cada 15 segundos en lugar de con cada movimiento: así alcanza a todo lo que
 * lo cambia (ventas, recepciones, importaciones) sin que ninguno dependa de la tienda. Los pedidos
 * entran por los avisos; la vuelta de cada 10 minutos trae los que se perdieron.
 */
@Injectable()
export class TiendaNubeCron {
  private enviando = false;
  private sincronizando = false;

  constructor(
    private readonly tiendaNube: TiendaNubeService,
    private readonly config: ConfigService<Env, true>,
  ) {}

  @Interval('tiendanube-stock', 15_000)
  async stock(): Promise<void> {
    if (this.enPruebas() || this.enviando) return;
    this.enviando = true;
    try {
      await this.tiendaNube.enCadaTienda(() => this.tiendaNube.enviarStock());
    } finally {
      this.enviando = false;
    }
  }

  @Cron('*/10 * * * *', { name: 'tiendanube-pedidos' })
  async pedidos(): Promise<void> {
    if (this.enPruebas() || this.sincronizando) return;
    this.sincronizando = true;
    try {
      await this.tiendaNube.enCadaTienda(() => this.tiendaNube.sincronizar());
    } finally {
      this.sincronizando = false;
    }
  }

  private enPruebas(): boolean {
    return this.config.get('NODE_ENV', { infer: true }) === 'test';
  }
}
