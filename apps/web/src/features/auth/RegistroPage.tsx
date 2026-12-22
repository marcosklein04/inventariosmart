import { OnboardingSchema } from '@inventariosmart/shared';
import { type FormEvent, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router';
import { api, desenvolver, mensajeDe } from '@/lib/api';
import { mensajeFirebase, useAuth } from '@/lib/auth';
import { useInvalidarMe } from '@/lib/me';
import { Campo } from '@/ui/Campo';
import { CampoContrasena, PantallaAcceso } from './PantallaAcceso';

/** Registro con email: crea la cuenta en Firebase y confirma el nombre del comercio (CP-11.2c). */
export function RegistroPage() {
  const { user, cargando, registrarConEmail } = useAuth();
  const invalidarMe = useInvalidarMe();
  const navigate = useNavigate();
  const [nombreComercio, setNombreComercio] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [acepta, setAcepta] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  if (cargando) return null;
  if (user) return <Navigate to="/" replace />;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const nombre = OnboardingSchema.safeParse({ nombreComercio });
    if (!nombre.success) {
      setError(nombre.error.issues[0]?.message ?? 'Revisá el nombre del comercio.');
      return;
    }
    if (password.length < 8) {
      setError('La contraseña tiene que tener al menos 8 caracteres.');
      return;
    }
    if (!acepta) {
      setError('Tenés que aceptar los términos y la política de privacidad.');
      return;
    }
    setEnviando(true);
    try {
      await registrarConEmail(email.trim(), password);
    } catch (err) {
      setError(mensajeFirebase(err, 'No pudimos crear la cuenta. Intentá de nuevo.'));
      setEnviando(false);
      return;
    }
    try {
      desenvolver(
        await api.POST('/api/v1/me/onboarding', {
          body: { nombreComercio: nombre.data.nombreComercio },
        }),
      );
      await invalidarMe();
      navigate('/', { replace: true });
    } catch (err) {
      // La cuenta ya existe: el onboarding se completa en /onboarding.
      setError(mensajeDe(err));
      navigate('/onboarding', { replace: true });
    } finally {
      setEnviando(false);
    }
  };

  return (
    <PantallaAcceso
      titulo={
        <>
          Empezá <span className="acento-serif text-[1.1em] text-brand-3">gratis</span>
        </>
      }
      bajada="Creá la cuenta de tu comercio. Sin tarjeta, en un minuto."
      foto="/fotos/calle.jpg"
      frase="Tu mercadería en camino y vos sabiendo qué reponer."
      pie={
        <>
          ¿Ya tenés cuenta?{' '}
          <Link to="/login" className="text-brand-3 font-semibold hover:underline">
            Ingresá
          </Link>
        </>
      }
    >
      <form onSubmit={(e) => void onSubmit(e)} className="space-y-4" noValidate>
        <Campo
          label="Nombre del comercio"
          value={nombreComercio}
          onChange={setNombreComercio}
          placeholder="Ej.: Ferretería San Martín"
          autoComplete="organization"
        />
        <Campo
          label="Email"
          type="email"
          inputMode="email"
          value={email}
          onChange={setEmail}
          placeholder="nombre@tucomercio.com"
          autoComplete="email"
        />
        <CampoContrasena
          value={password}
          onChange={setPassword}
          autoComplete="new-password"
          placeholder="Mínimo 8 caracteres"
        />
        <label className="flex items-start gap-2.5 text-sm text-t2 cursor-pointer pt-1">
          <input
            type="checkbox"
            checked={acepta}
            onChange={(e) => setAcepta(e.target.checked)}
            className="accent-brand w-4 h-4 mt-0.5 shrink-0"
          />
          <span>
            Acepto los{' '}
            <Link
              to="/terminos"
              target="_blank"
              className="text-brand-3 font-semibold hover:underline"
            >
              términos
            </Link>{' '}
            y la{' '}
            <Link
              to="/privacidad"
              target="_blank"
              className="text-brand-3 font-semibold hover:underline"
            >
              política de privacidad
            </Link>
          </span>
        </label>

        {error && (
          <p
            role="alert"
            className="text-sm text-crit bg-crit/10 border border-crit/30 rounded-lg px-3 py-2"
          >
            {error}
          </p>
        )}

        <button type="submit" className="btn btn-primary w-full !mt-6" disabled={enviando}>
          {enviando ? 'Creando tu cuenta…' : 'Crear cuenta'}
        </button>
      </form>
    </PantallaAcceso>
  );
}
