import type { Plataforma, TiendaEstado, TiendaVuelta } from '@inventariosmart/shared';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, desenvolver } from './api';
import { useInvalidarStock } from './movimientos';

export const TIENDAS_KEY = ['tiendas'] as const;
export const RUTA_INTEGRACIONES = '/configuracion/integraciones';

/** Tiendas online (HU-20), una por plataforma. Sólo DUENIO con plan PRO. */
export function useTiendas(enabled = true) {
  return useQuery({
    queryKey: TIENDAS_KEY,
    enabled,
    queryFn: async (): Promise<TiendaEstado[]> =>
      desenvolver(await api.GET('/api/v1/integrations')),
    staleTime: 60_000,
  });
}

export type AccionTienda = { plataforma: Plataforma } & (
  | { tipo: 'volver'; datos: TiendaVuelta }
  | { tipo: 'sincronizar' }
  | { tipo: 'enviarStock' }
  | { tipo: 'registrar'; pedidoId: string }
);

/** Todas devuelven el estado nuevo, y pueden haber registrado ventas. */
export function useAccionTienda() {
  const qc = useQueryClient();
  const invalidarStock = useInvalidarStock();
  return useMutation({
    mutationFn: async (a: AccionTienda): Promise<TiendaEstado[]> => {
      const path = { plataforma: a.plataforma };
      switch (a.tipo) {
        case 'volver':
          return desenvolver(
            await api.POST('/api/v1/integrations/{plataforma}/callback', {
              params: { path },
              body: a.datos,
            }),
          );
        case 'sincronizar':
          return desenvolver(
            await api.POST('/api/v1/integrations/{plataforma}/sync', { params: { path } }),
          );
        case 'enviarStock':
          return desenvolver(
            await api.POST('/api/v1/integrations/{plataforma}/stock', { params: { path } }),
          );
        case 'registrar':
          return desenvolver(
            await api.POST('/api/v1/integrations/{plataforma}/orders/{id}/register', {
              params: { path: { ...path, id: a.pedidoId } },
            }),
          );
      }
    },
    onSuccess: (estados) => {
      qc.setQueryData(TIENDAS_KEY, estados);
      void invalidarStock();
    },
    onError: () => void qc.invalidateQueries({ queryKey: TIENDAS_KEY }),
  });
}

/** La dirección y las claves de una tienda WooCommerce. */
export type DatosWoo = { url: string; clave: string; secreto: string };

/** Lleva a la página de la plataforma donde se autoriza la conexión. WooCommerce se conecta con sus
 * claves y vuelve directo a Integraciones. */
export function useConectarTienda() {
  return useMutation({
    mutationFn: async ({ plataforma, woo }: { plataforma: Plataforma; woo?: DatosWoo }) => {
      const { url: destino } = desenvolver(
        await api.POST('/api/v1/integrations/{plataforma}/connect', {
          params: { path: { plataforma } },
          body: woo ?? {},
        }),
      );
      window.location.assign(destino);
    },
  });
}

export function useDesconectarTienda() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (plataforma: Plataforma) =>
      desenvolver(
        await api.DELETE('/api/v1/integrations/{plataforma}', {
          params: { path: { plataforma } },
        }),
      ),
    onSuccess: () => void qc.invalidateQueries({ queryKey: TIENDAS_KEY }),
  });
}
