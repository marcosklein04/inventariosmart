import { createHmac } from 'node:crypto';
import { cifrar, descifrar, estadoValido, firmaValida, firmarEstado } from './seguridad';

const SECRETO = 'x'.repeat(32);

describe('seguridad de Tienda Nube', () => {
  it('el token cifrado sólo se abre con su clave y su comercio', () => {
    const c = cifrar('token-secreto', SECRETO, 'A');
    expect(c).not.toContain('token-secreto');
    expect(descifrar(c, SECRETO, 'A')).toBe('token-secreto');
    expect(() => descifrar(c, SECRETO, 'B')).toThrow();
    expect(() => descifrar(c, 'y'.repeat(32), 'A')).toThrow();
    const alterado = Buffer.from(c, 'base64');
    alterado[alterado.length - 1]! ^= 1;
    expect(() => descifrar(alterado.toString('base64'), SECRETO, 'A')).toThrow();
  });

  it('CP-20.1b el estado no sirve alterado, vencido ni para otro comercio', () => {
    const e = firmarEstado('A', SECRETO, 1_000);
    expect(estadoValido(e, 'A', SECRETO, 2_000)).toBe(true);
    expect(estadoValido(e, 'B', SECRETO, 2_000)).toBe(false);
    expect(estadoValido(e.replace(/^A/, 'B'), 'B', SECRETO, 2_000)).toBe(false);
    expect(estadoValido(e, 'A', SECRETO, 1_000 + 10 * 60_000)).toBe(false);
    expect(estadoValido('cualquier-cosa', 'A', SECRETO)).toBe(false);
  });

  it('CP-20.6 la firma se calcula sobre el cuerpo exacto', () => {
    const cuerpo = Buffer.from('{"id":1}');
    const firma = createHmac('sha256', SECRETO).update(cuerpo).digest('hex');
    expect(firmaValida(cuerpo, firma, SECRETO)).toBe(true);
    expect(firmaValida(Buffer.from('{"id":2}'), firma, SECRETO)).toBe(false);
    expect(firmaValida(cuerpo, undefined, SECRETO)).toBe(false);
  });
});
