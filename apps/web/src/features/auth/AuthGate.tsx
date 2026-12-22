import { LogOut } from 'lucide-react';
import { useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router';
import { CargaPublica, LandingPublica } from '@/features/publico/carga';
import { ErrorApi, mensajeDe } from '@/lib/api';
import { mensajeFirebase, useAuth } from '@/lib/auth';
import { useMe } from '@/lib/me';

/**
 * Rutas privadas: exige sesión de Firebase, resuelve el usuario contra la API y
 * redirige al onboarding mientras falte el nombre del comercio (CP-11.2c).
 */
export function AuthGate() {
  const { user, cargando, logout } = useAuth();
  const location = useLocation();
  const me = useMe();

  if (cargando) return <Pantalla>Cargando tu sesión…</Pantalla>;
  if (!user) {
    // La raíz sin sesión es la portada pública (design D8); el resto va al login.
    if (location.pathname === '/') {
      return (
        <CargaPublica>
          <LandingPublica />
        </CargaPublica>
      );
    }
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (me.isPending) return <Pantalla>Buscando tu comercio…</Pantalla>;

  if (me.isError) {
    const err = me.error;
    if (err instanceof ErrorApi && err.es('EMAIL_SIN_VERIFICAR')) {
      return <VerificarEmail mensaje={err.message} onListo={() => me.refetch()} />;
    }
    const dadoDeBaja = err instanceof ErrorApi && err.status === 403;
    return (
      <Pantalla>
        <p className="text-crit font-semibold mb-2">
          {dadoDeBaja ? 'Tu acceso fue dado de baja' : 'No pudimos cargar tu comercio'}
        </p>
        <p className="text-t2 text-sm mb-6 max-w-sm text-center">{mensajeDe(err)}</p>
        <div className="flex gap-3">
          {!dadoDeBaja && (
            <button type="button" className="btn btn-primary" onClick={() => void me.refetch()}>
              Reintentar
            </button>
          )}
          <button type="button" className="btn btn-ghost" onClick={() => void logout()}>
            <LogOut className="w-4 h-4" aria-hidden />
            Cerrar sesión
          </button>
        </div>
      </Pantalla>
    );
  }

  const enOnboarding = location.pathname === '/onboarding';
  if (me.data.onboardingPendiente && !enOnboarding && me.data.rol === 'DUENIO') {
    return <Navigate to="/onboarding" replace />;
  }
  if (!me.data.onboardingPendiente && enOnboarding) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}

/** Primer ingreso con el email sin verificar (CP-11.2e, CP-11.3g). */
function VerificarEmail({
  mensaje,
  onListo,
}: {
  mensaje: string;
  onListo: () => Promise<unknown>;
}) {
  const { user, enviarVerificacion, comprobarVerificacion, logout } = useAuth();
  const [aviso, setAviso] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const ejecutar = async (fn: () => Promise<string>) => {
    setAviso(null);
    setEnviando(true);
    try {
      setAviso(await fn());
    } catch (err) {
      setAviso(mensajeFirebase(err));
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Pantalla>
      <h1 className="text-t1 font-semibold mb-2">Verificá tu email</h1>
      <p className="mb-4 max-w-sm text-center">{mensaje}</p>
      {aviso && (
        <p role="status" className="mb-4 max-w-sm text-center text-t1">
          {aviso}
        </p>
      )}
      <div className="flex flex-wrap justify-center gap-3">
        <button
          type="button"
          className="btn btn-primary"
          disabled={enviando}
          onClick={() =>
            void ejecutar(async () => {
              await enviarVerificacion();
              return `Te mandamos el enlace a ${user?.email ?? 'tu correo'}.`;
            })
          }
        >
          Enviarme el correo
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          disabled={enviando}
          onClick={() =>
            void ejecutar(async () => {
              if (!(await comprobarVerificacion())) return 'Tu email todavía no figura verificado.';
              await onListo();
              return '';
            })
          }
        >
          Ya lo verifiqué
        </button>
        <button type="button" className="btn btn-ghost" onClick={() => void logout()}>
          <LogOut className="w-4 h-4" aria-hidden />
          Cerrar sesión
        </button>
      </div>
    </Pantalla>
  );
}

function Pantalla({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-full grid place-items-center p-6" aria-busy>
      <div className="flex flex-col items-center text-t2 text-sm">{children}</div>
    </div>
  );
}
