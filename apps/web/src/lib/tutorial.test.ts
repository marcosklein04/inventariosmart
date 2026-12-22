import { describe, expect, it } from 'vitest';
import { pasosDelTutorial } from './tutorial';

describe('tutorial', () => {
  it('cada rol ve sólo lo suyo y lo que pide otro plan queda bloqueado', () => {
    const duenio = pasosDelTutorial({ rol: 'DUENIO', plan: 'FREE' });
    const empleado = pasosDelTutorial({ rol: 'EMPLEADO', plan: 'PREMIUM' });
    const contador = pasosDelTutorial({ rol: 'CONTADOR', plan: 'PRO' });

    expect(duenio.find((p) => p.titulo.includes('asistente'))?.bloqueado).toBe(true);
    expect(duenio.find((p) => p.titulo.includes('productos'))?.bloqueado).toBe(false);
    // El empleado no ve gastos ni costos, ni botones a pantallas que no puede abrir.
    expect(empleado.map((p) => p.titulo)).toEqual([
      'Cargá tus productos',
      'Registrá cada venta y cada compra',
    ]);
    expect(empleado[0]!.acciones.map((a) => a.to)).toEqual(['/productos']);
    expect(contador.some((p) => p.titulo.includes('equipo'))).toBe(false);
    expect(contador.find((p) => p.titulo.includes('Anotá'))!.acciones.map((a) => a.to)).toEqual([
      '/gastos',
    ]);
  });
});
