import { Bell, GraduationCap, Plus } from 'lucide-react';
import { useState } from 'react';
import { NavLink } from 'react-router';
import { Recorrido } from '@/features/tutorial/Recorrido';
import type { PasoTutorial } from '@/lib/tutorial';
import { Logo } from '@/ui/Logo';
import type { Alertas } from './ContenidoNav';

/**
 * Banda fina sobre el contenido (design D4): el logo en el celular, la campana de
 * alertas y la acción principal "Registrar movimiento".
 */
export function BarraSuperior({
  alertas,
  conAlertas,
  puedeRegistrar,
  tutorial,
}: {
  alertas: Alertas;
  conAlertas: boolean;
  puedeRegistrar: boolean;
  tutorial: PasoTutorial[];
}) {
  const [recorrido, setRecorrido] = useState(false);
  const n = alertas.activas;
  const nombreCampana = n > 0 ? `Alertas, ${n} ${n === 1 ? 'activa' : 'activas'}` : 'Alertas';
  return (
    <header className="sticky top-0 z-20 border-b border-line bg-bg/80 backdrop-blur">
      <div className="h-14 max-w-6xl mx-auto px-4 md:px-8 flex items-center gap-3">
        <NavLink to="/" aria-label="InventarioSmart, inicio" className="md:hidden rounded-lg">
          <Logo conTexto={false} />
        </NavLink>
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            onClick={() => setRecorrido(true)}
            className="btn btn-texto !min-h-0 h-10 !px-2.5 !text-t2 hover:!text-t1"
            aria-label="Ver el tutorial"
          >
            <GraduationCap className="w-[18px] h-[18px]" aria-hidden />
            <span className="hidden sm:inline">Tutorial</span>
          </button>
          {recorrido && <Recorrido pasos={tutorial} onCerrar={() => setRecorrido(false)} />}
          {conAlertas && (
            <NavLink
              to="/alertas"
              aria-label={nombreCampana}
              title={nombreCampana}
              className="btn btn-texto relative !p-0 w-10 h-10 !min-h-0 !text-t2"
            >
              <Bell className="w-[18px] h-[18px]" aria-hidden />
              {n > 0 && (
                <span
                  className={`absolute -top-0.5 -right-0.5 min-w-4 h-4 px-1 rounded-full text-[10px] leading-4 font-bold text-center ${
                    alertas.criticas > 0 ? 'bg-crit text-on-brand' : 'bg-warn text-on-brand'
                  }`}
                  aria-hidden
                >
                  {n > 99 ? '99+' : n}
                </span>
              )}
            </NavLink>
          )}
          {puedeRegistrar && (
            <NavLink
              to="/movimientos/nuevo"
              className="btn btn-primary !py-2 !min-h-0 h-10"
              aria-label="Registrar movimiento"
            >
              <Plus className="w-4 h-4" aria-hidden />
              <span className="hidden sm:inline">Registrar movimiento</span>
            </NavLink>
          )}
        </div>
      </div>
    </header>
  );
}
