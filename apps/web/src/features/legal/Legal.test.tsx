import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, describe, expect, it } from 'vitest';
import { Privacidad, Terminos } from './Legal';

describe('páginas legales', () => {
  afterEach(cleanup);

  it('los términos tienen su título y enlazan a la privacidad', () => {
    render(
      <MemoryRouter>
        <Terminos />
      </MemoryRouter>,
    );
    expect(screen.getByRole('heading', { level: 1, name: 'Términos y condiciones' })).toBeTruthy();
    expect(
      screen.getAllByRole('link', { name: 'política de privacidad' })[0]?.getAttribute('href'),
    ).toBe('/privacidad');
  });

  it('la privacidad trae la leyenda obligatoria de la AAIP y el contacto', () => {
    render(
      <MemoryRouter>
        <Privacidad />
      </MemoryRouter>,
    );
    expect(screen.getByText(/Órgano de Control de la Ley/)).toBeTruthy();
    expect(
      screen.getAllByRole('link', { name: /WhatsApp 11 4185-0207/ })[0]?.getAttribute('href'),
    ).toBe('https://wa.me/5491141850207');
  });
});
