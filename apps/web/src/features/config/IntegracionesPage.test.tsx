import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { StrictMode } from 'react';
import { MemoryRouter, useLocation } from 'react-router';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const mutate = vi.hoisted(() => vi.fn());
const conectar = vi.hoisted(() => vi.fn());
const estado = vi.hoisted(() => ({ data: undefined as unknown }));
vi.mock('@/lib/api', () => ({ ErrorApi: class {}, mensajeDe: (e: Error) => e.message }));
vi.mock('@/lib/movimientos', () => ({ formatearFechaHora: (f: string) => f }));
vi.mock('@/lib/tiendas', () => ({
  useTiendas: () => ({ data: estado.data, isPending: false, isError: false }),
  useAccionTienda: () => ({ mutate, isPending: false }),
  useConectarTienda: () => ({ mutate: conectar, isPending: false }),
  useDesconectarTienda: () => ({ mutate: vi.fn(), isPending: false }),
}));

import { IntegracionesPage } from './IntegracionesPage';

const Direccion = () => <output>{useLocation().search || 'limpia'}</output>;
const abrir = (query: string) =>
  render(
    <StrictMode>
      <MemoryRouter initialEntries={[`/configuracion/integraciones${query}`]}>
        <IntegracionesPage />
        <Direccion />
      </MemoryRouter>
    </StrictMode>,
  );
const vacio = {
  plataforma: 'tiendanube',
  configurada: true,
  tienda: null,
  vinculados: 0,
  sinVincular: 0,
  soloEnTienda: [],
  repetidos: [],
  diferencias: [],
  porRevisar: [],
};

afterEach(cleanup);

beforeEach(() => {
  mutate.mockClear();
  estado.data = [vacio];
});

it('CP-20.1 al volver de Tienda Nube usa el código una sola vez y lo saca de la dirección', async () => {
  abrir('?code=abc&state=tiendanube:xyz');
  await waitFor(() => expect(screen.getByText('limpia')).toBeDefined());
  expect(mutate).toHaveBeenCalledTimes(1);
  expect(mutate.mock.calls[0]![0]).toEqual({
    plataforma: 'tiendanube',
    tipo: 'volver',
    datos: { code: 'abc', state: 'tiendanube:xyz' },
  });
});

it('CP-20.1 un código que no se pidió desde acá no se usa', async () => {
  abrir('?code=abc&state=xyz');
  expect(await screen.findByText(/conectá la tienda desde esta página/)).toBeDefined();
  expect(mutate).not.toHaveBeenCalled();
});

it('CP-20.5c muestra qué va a cambiar en la tienda antes de activar el envío', () => {
  estado.data = [
    {
      ...vacio,
      tienda: {
        nombre: 'Mi tienda',
        conectadaEn: '2026-12-21',
        sincronizadaEn: null,
        enviaStock: false,
        variosDepositos: false,
        sinAcceso: false,
      },
      diferencias: [{ codigo: 'A-1', nombre: 'Aceite', stockLocal: 0, stockTienda: 7 }],
    },
  ];
  abrir('');
  expect(screen.getByText('A-1').closest('tr')?.textContent).toMatch(/Aceite.*7.*0/);
  expect(screen.getByRole('button', { name: 'Activar el envío de stock' })).toBeDefined();
});

it('Mercado Libre vuelve con su propio estado', async () => {
  abrir('?code=ml1&state=mercadolibre:xyz');
  await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
  expect(mutate.mock.calls[0]![0]).toMatchObject({ plataforma: 'mercadolibre', tipo: 'volver' });
});

it('WooCommerce sincroniza al volver conectado', async () => {
  abrir('?plataforma=woocommerce');
  await waitFor(() => expect(screen.getByText('limpia')).toBeDefined());
  expect(mutate.mock.calls[0]![0]).toEqual({ plataforma: 'woocommerce', tipo: 'sincronizar' });
});

it('WooCommerce se conecta con la dirección y las claves de la tienda', () => {
  estado.data = [vacio, { ...vacio, plataforma: 'woocommerce' }];
  abrir('');
  const escribir = (campo: string, value: string) =>
    fireEvent.change(screen.getByLabelText(campo), { target: { value } });
  escribir('Dirección de tu tienda', 'https://tienda.test');
  escribir('Clave del cliente', ' ck_1 ');
  escribir('Clave secreta del cliente', 'cs_1');
  fireEvent.click(screen.getByRole('button', { name: 'Conectar' }));
  expect(conectar.mock.calls[0]![0]).toEqual({
    plataforma: 'woocommerce',
    woo: { url: 'https://tienda.test', clave: 'ck_1', secreto: 'cs_1' },
  });
  expect(screen.getByRole('button', { name: 'Conectar Tienda Nube' })).toBeDefined();
});
