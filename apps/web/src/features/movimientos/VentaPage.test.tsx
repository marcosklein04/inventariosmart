import type { Producto } from '@inventariosmart/shared';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { expect, it, vi } from 'vitest';

const mutate = vi.hoisted(() => vi.fn());
vi.mock('@/lib/movimientos', () => ({
  useRegistrarVenta: () => ({ mutate, isPending: false }),
}));
vi.mock('@/lib/api', () => ({ mensajeDe: (e: Error) => e.message }));
vi.mock('@/lib/productos', () => ({ formatearPesos: (n: string | number) => `$${Number(n)}` }));
vi.mock('./BuscadorProducto', () => ({
  BuscadorProducto: ({ onElegir }: { onElegir: (p: Producto) => void }) => (
    <>
      {[
        { id: 'a', nombre: 'Aceite', precioVenta: '1000.00', stockActual: 5 },
        { id: 'b', nombre: 'Bujía', precioVenta: '250.50', stockActual: 1 },
      ].map((p) => (
        <button key={p.id} type="button" onClick={() => onElegir(p as Producto)}>
          {`elegir ${p.nombre}`}
        </button>
      ))}
    </>
  ),
}));

import { VentaPage } from './VentaPage';

it('CP-10.12 junta los productos, suma el total y conserva la venta si falla', () => {
  render(
    <MemoryRouter>
      <VentaPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByText('elegir Aceite'));
  fireEvent.click(screen.getByText('elegir Aceite')); // otra vez el mismo: suma una unidad
  fireEvent.click(screen.getByText('elegir Bujía'));
  expect(screen.getByText('$2250.5')).toBeDefined();

  fireEvent.change(screen.getByLabelText('Cantidad de Bujía'), { target: { value: '2' } });
  expect(screen.getByText(/No alcanza el stock de Bujía/)).toBeDefined();
  fireEvent.change(screen.getByLabelText('Cantidad de Bujía'), { target: { value: '1' } });

  fireEvent.click(screen.getByText('Registrar venta'));
  const [datos, opciones] = mutate.mock.calls[0]!;
  expect(datos).toEqual({
    items: [
      { productoId: 'a', cantidad: 2 },
      { productoId: 'b', cantidad: 1 },
    ],
  });
  fireEvent.click(screen.getByText('elegir Aceite'));
  expect(screen.getByLabelText<HTMLInputElement>('Cantidad de Aceite').value).toBe('3');
  expect(opciones.onSuccess).toBeTypeOf('function');
});
