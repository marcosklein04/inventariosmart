import { NOMBRE_PLAN } from '@inventariosmart/shared';
import { Link } from 'react-router';
import { WHATSAPP } from '@/features/publico/PiePagina';
import { useMe } from '@/lib/me';
import { RUTA_PLAN } from '@/lib/plan-formato';
import { pasosDelTutorial } from '@/lib/tutorial';

/** Guía de uso, en el orden en que conviene arrancar. Muestra sólo lo que el rol puede usar. */
export function TutorialPage() {
  const me = useMe();
  if (!me.data) return null;
  const pasos = pasosDelTutorial({ rol: me.data.rol, plan: me.data.plan });
  return (
    <div className="max-w-3xl space-y-8">
      <header>
        <h1 className="text-2xl font-extrabold tracking-tight">Tutorial</h1>
        <p className="mt-1 text-t2">
          Cómo usar InventarioSmart, en el orden en que conviene arrancar. Cada paso tiene un acceso
          directo a la pantalla que explica.
        </p>
      </header>
      <ol className="space-y-4">
        {pasos.map((p, i) => (
          <li key={p.titulo} className="card p-5 sm:p-6 flex gap-4">
            <span
              className="w-8 h-8 shrink-0 rounded-full border border-line-2 grid place-items-center text-sm font-bold tabular-nums text-t2"
              aria-hidden
            >
              {i + 1}
            </span>
            <div className="min-w-0 space-y-3">
              <h2 className="text-lg font-bold leading-snug">{p.titulo}</h2>
              <div className="space-y-2 text-t2 leading-relaxed">
                {p.texto.map((t) => (
                  <p key={t}>{t}</p>
                ))}
              </div>
              {p.bloqueado ? (
                <p className="text-sm text-t3">
                  Disponible desde el plan {NOMBRE_PLAN[p.plan]}.{' '}
                  {me.data.rol === 'DUENIO' && (
                    <Link to={RUTA_PLAN} className="font-semibold text-brand-3 hover:underline">
                      Ver planes
                    </Link>
                  )}
                </p>
              ) : (
                <div className="flex flex-wrap gap-2 pt-1">
                  {p.acciones.map((a, j) => (
                    <Link
                      key={a.to}
                      to={a.to}
                      className={`btn !min-h-0 !py-2 text-sm ${j === 0 ? 'btn-primary' : 'btn-ghost'}`}
                    >
                      {a.etiqueta}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
      <p className="text-sm text-t3">
        ¿Te quedó alguna duda? Escribinos por{' '}
        <a
          href={WHATSAPP.url}
          target="_blank"
          rel="noopener noreferrer"
          className="font-semibold text-brand-3 hover:underline"
        >
          WhatsApp al {WHATSAPP.texto}
        </a>
        .
      </p>
    </div>
  );
}
