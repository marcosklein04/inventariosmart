import { describe, expect, it } from 'vitest';
import { pasosDelTutorial } from './tutorial';

const titulos = (...a: Parameters<typeof pasosDelTutorial>) =>
  pasosDelTutorial(...a).map((p) => p.titulo);

describe('tutorial', () => {
  it('cada rol recorre sólo lo que tiene en el menú', () => {
    expect(titulos({ rol: 'EMPLEADO', plan: 'PREMIUM' })).toEqual([
      'Te mostramos cómo funciona',
      'Movimientos',
      'Inventario',
    ]);
    const free = titulos({ rol: 'DUENIO', plan: 'FREE' });
    expect(free).toContain('Gastos');
    expect(free).not.toContain('Alertas');
    expect(free).not.toContain('Asistente');
    expect(titulos({ rol: 'DUENIO', plan: 'PREMIUM' })).toContain('Asistente');
    expect(titulos({ rol: 'CONTADOR', plan: 'PRO' })).not.toContain('Usuarios');
  });
});
