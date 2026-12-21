import type { MovimientoCreate } from '@inventariosmart/shared';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { expect, it, vi } from 'vitest';

const POST = vi.hoisted(() => vi.fn());
vi.mock('./api', () => ({
  api: { POST },
  desenvolver: (r: { data?: unknown }) => {
    if (!r.data) throw new Error('sin red');
    return r.data;
  },
}));

import { useRegistrarMovimiento } from './movimientos';

it('la Idempotency-Key se repite en un reintento igual y cambia si se corrigen los datos', async () => {
  const qc = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(() => useRegistrarMovimiento(), { wrapper });
  const venta = (cantidad: number) =>
    ({ tipo: 'VENTA', productoId: 'p', cantidad }) as MovimientoCreate;
  const enviar = (cantidad: number) =>
    result.current.mutateAsync(venta(cantidad)).catch(() => undefined);
  const claves = () => POST.mock.calls.map((c) => c[1].params.header['Idempotency-Key'] as string);

  POST.mockResolvedValue({});
  await enviar(2);
  await enviar(2);
  await enviar(3);
  POST.mockResolvedValue({ data: { id: 'm' } });
  await enviar(3);
  await enviar(3);

  const [a, b, c, d, e] = claves();
  expect(b).toBe(a);
  expect(c).not.toBe(a);
  expect(d).toBe(c);
  expect(e).not.toBe(d); // tras un éxito, otra venta igual es otra venta
});
