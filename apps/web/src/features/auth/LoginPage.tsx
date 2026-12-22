import { type FormEvent, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router';
import { mensajeFirebase, useAuth } from '@/lib/auth';
import { Aviso } from '@/ui/Aviso';
import { CampoContrasena, PantallaAcceso } from './PantallaAcceso';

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
    <PantallaAcceso
      titulo="Hola de nuevo"
      bajada="Entrá a tu panel para ver tu stock y tus números."
      foto="/fotos/estacionado.jpg"
      frase={
        <>
          Sabé qué te deja plata y qué se te va a acabar,{' '}
          <span className="acento-serif text-[#e0a54a]">antes de que pase</span>.
        </>
      }
      pie={
        <>
          ¿Primera vez?{' '}
          <Link to="/registro" className="text-brand-3 font-semibold hover:underline">
            Creá tu cuenta gratis
          </Link>
        </>
      }
    >
      <button
        type="button"
        className="btn btn-ghost w-full"
        disabled={enviando}
        onClick={() => void ejecutar(loginConGoogle)}
      >
        <GoogleIcon />
        Continuar con Google
      </button>

      <div className="flex items-center gap-3 my-6 text-xs text-t3">
        <span className="flex-1 h-px bg-line-2" />o con tu email
        <span className="flex-1 h-px bg-line-2" />
      </div>

      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <label className="block">
          <span className="block text-xs font-semibold text-t2 mb-1.5">Email</span>
          <input
            type="email"
            autoComplete="email"
            inputMode="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="campo"
            placeholder="nombre@tucomercio.com"
          />
        </label>
        <CampoContrasena
          value={password}
          onChange={setPassword}
          autoComplete="current-password"
          extra={
            <button
              type="button"
              className="text-xs font-semibold text-brand-3 hover:underline"
              disabled={enviando}
              onClick={recuperar}
            >
              ¿La olvidaste?
            </button>
          }
        />

        {aviso && <Aviso tono="ok">{aviso}</Aviso>}

        {error && (
          <p
            role="alert"
            className="text-sm text-crit bg-crit/10 border border-crit/30 rounded-lg px-3 py-2"
          >
            {error}
          </p>
        )}

        <button type="submit" className="btn btn-primary w-full !mt-6" disabled={enviando}>
          {enviando ? 'Entrando…' : 'Ingresar'}
        </button>
      </form>
    </PantallaAcceso>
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
