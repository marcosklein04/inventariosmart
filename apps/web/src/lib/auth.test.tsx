import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

const fb = vi.hoisted(() => ({ emitir: (_u: { uid: string } | null) => {} }));
vi.mock('./firebase', () => ({ firebaseAuth: {}, googleProvider: {} }));
vi.mock('firebase/auth', () => ({
  onAuthStateChanged: (_auth: unknown, cb: (u: { uid: string } | null) => void) => {
    fb.emitir = cb;
    return () => {};
  },
}));

import { AuthProvider } from './auth';

it('CP-11.1e al salir o cambiar de cuenta se vacía el caché; al renovarse la misma, no', () => {
  const qc = new QueryClient();
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>x</AuthProvider>
    </QueryClientProvider>,
  );
  const emitir = (u: { uid: string } | null) => act(() => fb.emitir(u));

  emitir({ uid: 'a' });
  qc.setQueryData(['productos'], ['de A']);
  emitir({ uid: 'a' });
  expect(qc.getQueryData(['productos'])).toEqual(['de A']);

  emitir({ uid: 'b' });
  expect(qc.getQueryData(['productos'])).toBeUndefined();

  qc.setQueryData(['productos'], ['de B']);
  emitir(null);
  expect(qc.getQueryData(['productos'])).toBeUndefined();
});
