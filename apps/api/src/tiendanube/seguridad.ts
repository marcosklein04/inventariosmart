import {
  createCipheriv,
  createDecipheriv,
  createHash,
  createHmac,
  randomBytes,
  timingSafeEqual,
} from 'node:crypto';

const VENCIMIENTO_ESTADO_MS = 10 * 60_000;

const claveDe = (secreto: string) => createHash('sha256').update(secreto).digest();
const hmac = (secreto: string, datos: string | Buffer) =>
  createHmac('sha256', secreto).update(datos).digest('hex');

function iguales(a: string, b: string): boolean {
  const x = Buffer.from(a);
  const y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
}

/** AES-256-GCM: iv (12) + marca (16) + texto, en base64. El comercio queda atado al cifrado. */
export function cifrar(texto: string, secreto: string, comercioId: string): string {
  const iv = randomBytes(12);
  const c = createCipheriv('aes-256-gcm', claveDe(secreto), iv).setAAD(Buffer.from(comercioId));
  const cuerpo = Buffer.concat([c.update(texto, 'utf8'), c.final()]);
  return Buffer.concat([iv, c.getAuthTag(), cuerpo]).toString('base64');
}

export function descifrar(cifrado: string, secreto: string, comercioId: string): string {
  const b = Buffer.from(cifrado, 'base64');
  const d = createDecipheriv('aes-256-gcm', claveDe(secreto), b.subarray(0, 12), {
    authTagLength: 16,
  })
    .setAAD(Buffer.from(comercioId))
    .setAuthTag(b.subarray(12, 28));
  return Buffer.concat([d.update(b.subarray(28)), d.final()]).toString('utf8');
}

/** `state` de la autorización: ata la vuelta al comercio que la empezó (CP-20.1b). */
export function firmarEstado(comercioId: string, secreto: string, ahora = Date.now()): string {
  const datos = `${comercioId}.${ahora + VENCIMIENTO_ESTADO_MS}`;
  return `${datos}.${hmac(secreto, `estado:${datos}`)}`;
}

export function estadoValido(
  estado: string,
  comercioId: string,
  secreto: string,
  ahora = Date.now(),
): boolean {
  const [id, vence, firma] = estado.split('.');
  if (!id || !vence || !firma) return false;
  return (
    iguales(firma, hmac(secreto, `estado:${id}.${vence}`)) &&
    id === comercioId &&
    Number(vence) > ahora
  );
}

/** Firma de un aviso: HMAC-SHA256 del cuerpo crudo con el secreto de la app (CP-20.6). */
export function firmaValida(cuerpo: Buffer, firma: string | undefined, secreto: string): boolean {
  return !!firma && iguales(firma, hmac(secreto, cuerpo));
}
