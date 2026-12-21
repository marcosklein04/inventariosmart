import { BellRing, LogIn, ShoppingCart, TrendingUp } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router';
import { mensajeFirebase, useAuth } from '@/lib/auth';
import { Aviso } from '@/ui/Aviso';
import { GraficaBarras } from '@/ui/GraficaBarras';
import { Logo } from '@/ui/Logo';
import { Animado } from '@/features/publico/Animado';
import { FondoAnimado } from '@/features/publico/FondoAnimado';
import { Escalonado, Item, Revelar } from '@/features/publico/Revelar';
import { TarjetaInclinable } from '@/features/publico/TarjetaInclinable';

const BENEFICIOS = [
  { Icono: TrendingUp, titulo: 'Margen real', texto: 'Bruto y neto por producto, sin IVA.' },
  { Icono: BellRing, titulo: 'Reponés a tiempo', texto: 'Alertas antes del quiebre de stock.' },
  {
    Icono: ShoppingCart,
    titulo: 'Pedidos en un clic',
    texto: 'La orden se redacta sola; vos confirmás.',
  },
];

export function LoginPage() {
  const { user, cargando, loginConGoogle, loginConEmail, restablecerContrasena } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  if (cargando) return null;
  if (user) {
    const destino = (location.state as { from?: string } | null)?.from ?? '/';
    return <Navigate to={destino} replace />;
  }

  const ejecutar = async (fn: () => Promise<void>) => {
    setError(null);
    setAviso(null);
    setEnviando(true);
    try {
      await fn();
    } catch (err) {
      setError(mensajeFirebase(err, 'No pudimos completar la operación. Intentá de nuevo.'));
    } finally {
      setEnviando(false);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void ejecutar(() => loginConEmail(email, password));
  };

  const recuperar = () =>
    void ejecutar(async () => {
      await restablecerContrasena(email.trim());
      setAviso(
        'Si hay una cuenta con ese email, te mandamos un enlace para elegir otra contraseña. Revisá también el correo no deseado.',
      );
    });

  return (
    <Animado>
      <FondoAnimado />
      <main className="min-h-full grid lg:grid-cols-2">
        <section className="flex items-center justify-center p-6">
          <Escalonado alMontar paso={0.07} className="w-full max-w-sm">
            <Item>
              <Logo grande className="mb-8" />
            </Item>

            <Item>
              <h1 className="text-2xl font-extrabold tracking-tight leading-tight mb-1">
                Tu stock y tus <span className="acento-serif text-[1.15em]">números reales</span>,
                en un solo lugar.
              </h1>
            </Item>
            <Item>
              <p className="text-t2 text-sm mb-6">Entrá a tu panel.</p>
            </Item>

            <Item>
              <form onSubmit={onSubmit} className="space-y-4" noValidate>
                <label className="block">
                  <span className="block text-xs font-semibold text-t2 mb-1.5">Email</span>
                  <input
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="campo"
                    placeholder="carlos@repuestoscarlos.com.ar"
                  />
                </label>
                <label className="block">
                  <span className="block text-xs font-semibold text-t2 mb-1.5">Contraseña</span>
                  <input
                    type="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="campo"
                    placeholder="••••••••••"
                  />
                </label>
                <button
                  type="button"
                  className="text-xs font-semibold text-brand-3 hover:underline"
                  disabled={enviando}
                  onClick={recuperar}
                >
                  ¿Olvidaste tu contraseña?
                </button>

                {aviso && <Aviso tono="ok">{aviso}</Aviso>}

                {error && (
                  <p
                    role="alert"
                    className="text-sm text-crit bg-crit/10 border border-crit/30 rounded-lg px-3 py-2"
                  >
                    {error}
                  </p>
                )}

                <button type="submit" className="btn btn-primary w-full" disabled={enviando}>
                  <LogIn className="w-4 h-4" aria-hidden />
                  Iniciar sesión
                </button>
              </form>
            </Item>

            <Item>
              <div className="flex items-center gap-3 my-4 text-xs text-t3">
                <span className="flex-1 h-px bg-line-2" />o
                <span className="flex-1 h-px bg-line-2" />
              </div>
            </Item>

            <Item>
              <button
                type="button"
                className="btn btn-ghost w-full"
                disabled={enviando}
                onClick={() => void ejecutar(loginConGoogle)}
              >
                <GoogleIcon />
                Continuar con Google
              </button>
            </Item>

            <Item>
              <p className="text-sm text-t2 text-center mt-8">
                ¿No tenés cuenta?{' '}
                <Link to="/registro" className="text-brand-3 font-semibold">
                  Creá una gratis
                </Link>
              </p>
            </Item>
          </Escalonado>
        </section>

        <Revelar desde="derecha" retraso={0.2} className="hidden lg:flex m-4">
          <TarjetaInclinable max={4} elevacion={0} redondeo="rounded-3xl" className="flex w-full">
            <aside
              className="flex flex-col justify-between p-10 w-full card card-inversa !rounded-3xl shadow-3"
              aria-label="Qué hace InventarioSmart"
            >
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.2em] text-acento-inverso">
                  Para PyMEs argentinas
                </p>
                <h2 className="text-3xl font-extrabold leading-tight mt-3 max-w-md">
                  Sabé qué te deja plata y qué se te va a acabar,{' '}
                  <span className="acento-serif">antes de que pase</span>.
                </h2>
              </div>
              <div className="my-8">
                <GraficaBarras className="text-acento-inverso" />
              </div>
              <Escalonado como="ul" alMontar inicio={0.7} paso={0.15} className="space-y-3">
                {BENEFICIOS.map((b) => (
                  <Item como="li" desde="derecha" key={b.titulo} className="flex items-start gap-3">
                    <span className="w-9 h-9 rounded-xl bg-brand text-on-brand grid place-items-center shrink-0">
                      <b.Icono className="w-4 h-4" aria-hidden />
                    </span>
                    <span>
                      <span className="block font-bold">{b.titulo}</span>
                      <span className="block text-sm opacity-70">{b.texto}</span>
                    </span>
                  </Item>
                ))}
              </Escalonado>
            </aside>
          </TarjetaInclinable>
        </Revelar>
      </main>
    </Animado>
  );
}

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="w-4 h-4" aria-hidden>
      <path
        fill="#4285F4"
        d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5c-.3 1.5-1.1 2.7-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.7z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.7-5H1.3v3.1C3.3 21.3 7.3 24 12 24z"
      />
      <path
        fill="#FBBC04"
        d="M5.3 14.3c-.5-1.5-.5-3.1 0-4.6V6.6H1.3c-1.7 3.4-1.7 7.4 0 10.8l4-3.1z"
      />
      <path
        fill="#EA4335"
        d="M12 4.7c1.8 0 3.3.6 4.6 1.8l3.4-3.4C17.9 1.2 15.2 0 12 0 7.3 0 3.3 2.7 1.3 6.6l4 3.1c.9-2.9 3.6-5 6.7-5z"
      />
    </svg>
  );
}
