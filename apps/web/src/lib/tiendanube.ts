import type { TiendaNubeEstado, TiendaNubeVuelta } from '@inventariosmart/shared';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, desenvolver } from './api';
import { useInvalidarStock } from './movimientos';

export const TIENDANUBE_KEY = ['tiendanube'] as const;
export const RUTA_INTEGRACIONES = '/configuracion/integraciones';

/** Conexión con Tienda Nube (HU-20). Sólo DUENIO con plan PRO. */
export function useTiendaNube(enabled = true) {
  return useQuery({
    queryKey: TIENDANUBE_KEY,
    enabled,
    queryFn: async (): Promise<TiendaNubeEstado> =>
      desenvolver(await api.GET('/api/v1/integrations/tiendanube')),
    staleTime: 60_000,
  });
}

export type AccionTienda =
  | { tipo: 'volver'; datos: TiendaNubeVuelta }
  | { tipo: 'sincronizar' }
  | { tipo: 'enviarStock' }
  | { tipo: 'registrar'; pedidoId: string };

/** Todas devuelven el estado nuevo, y pueden haber registrado ventas. */
export function useAccionTienda() {
  const qc = useQueryClient();
  const invalidarStock = useInvalidarStock();
  return useMutation({
    mutationFn: async (a: AccionTienda): Promise<TiendaNubeEstado> => {
      switch (a.tipo) {
        case 'volver':
          return desenvolver(
            await api.POST('/api/v1/integrations/tiendanube/callback', { body: a.datos }),
          );
        case 'sincronizar':
          return desenvolver(await api.POST('/api/v1/integrations/tiendanube/sync'));
        case 'enviarStock':
          return desenvolver(await api.POST('/api/v1/integrations/tiendanube/stock'));
        case 'registrar':
          return desenvolver(
            await api.POST('/api/v1/integrations/tiendanube/orders/{id}/register', {
              params: { path: { id: a.pedidoId } },
            }),
          );
      }
    },
    onSuccess: (estado) => {
      qc.setQueryData(TIENDANUBE_KEY, estado);
      void invalidarStock();
    },
    onError: () => void qc.invalidateQueries({ queryKey: TIENDANUBE_KEY }),
  });
}

/** Lleva a la página de Tienda Nube donde se autoriza la conexión. */
export function useConectarTienda() {
  return useMutation({
    mutationFn: async () => {
      const { url } = desenvolver(await api.POST('/api/v1/integrations/tiendanube/connect'));
      window.location.assign(url);
    },
  });
}

export function useDesconectarTienda() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => desenvolver(await api.DELETE('/api/v1/integrations/tiendanube')),
    onSuccess: () => void qc.invalidateQueries({ queryKey: TIENDANUBE_KEY }),
  });
}
