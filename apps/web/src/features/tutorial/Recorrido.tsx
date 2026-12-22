import { X } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { PasoTutorial } from '@/lib/tutorial';

const ANCHO = 340;
const MARGEN = 12;

/** El ítem visible del menú que apunta a esa ruta (lateral o barra inferior), o null. */
function buscar(ruta: string): HTMLElement | null {
  const candidatos = document.querySelectorAll<HTMLElement>(`nav a[href="${ruta}"]`);
  return [...candidatos].find((e) => e.getBoundingClientRect().width > 0) ?? null;
}

/** Recorrido guiado: resalta cada parte del menú y la explica, con Siguiente y una X. */
export function Recorrido({ pasos, onCerrar }: { pasos: PasoTutorial[]; onCerrar: () => void }) {
  const [i, setI] = useState(0);
  const [marco, setMarco] = useState<DOMRect | null>(null);
  const siguienteRef = useRef<HTMLButtonElement>(null);
  const paso = pasos[i]!;
  const ultimo = i === pasos.length - 1;

  useLayoutEffect(() => {
    const medir = () => {
      const el = paso.ancla ? buscar(paso.ancla) : null;
      el?.scrollIntoView({ block: 'nearest' });
      setMarco(el?.getBoundingClientRect() ?? null);
    };
    medir();
    window.addEventListener('resize', medir);
    return () => window.removeEventListener('resize', medir);
  }, [paso]);

  useEffect(() => siguienteRef.current?.focus(), [i]);

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCerrar();
    };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onCerrar]);

  // A la derecha del ítem si entra (menú lateral); si no, arriba (barra inferior) o centrado.
  let posicion: React.CSSProperties;
  if (!marco) {
    posicion = { left: '50%', top: '50%', transform: 'translate(-50%, -50%)' };
  } else if (marco.right + MARGEN + ANCHO < window.innerWidth) {
    posicion = {
      left: marco.right + MARGEN,
      top: Math.max(MARGEN, Math.min(marco.top - 8, window.innerHeight - 260)),
    };
  } else {
    posicion = {
      left: Math.max(MARGEN, Math.min(marco.left, window.innerWidth - ANCHO - MARGEN)),
      bottom: window.innerHeight - marco.top + MARGEN,
    };
  }

  return createPortal(
    <div className="fixed inset-0 z-50">
      {marco ? (
        <div
          className="fixed rounded-lg outline-2 outline-brand pointer-events-none transition-all duration-200"
          style={{
            left: marco.left - 4,
            top: marco.top - 4,
            width: marco.width + 8,
            height: marco.height + 8,
            boxShadow: '0 0 0 9999px rgba(0, 0, 0, 0.6)',
          }}
        />
      ) : (
        <div className="fixed inset-0 bg-black/60" />
      )}
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="recorrido-titulo"
        className="fixed card !bg-card-2 border border-line-2 p-5 shadow-3 max-w-[calc(100vw-24px)]"
        style={{ width: ANCHO, ...posicion }}
      >
        <button
          type="button"
          onClick={onCerrar}
          aria-label="Cerrar tutorial"
          className="absolute top-3 right-3 w-8 h-8 grid place-items-center rounded-md text-t3 hover:text-t1 hover:bg-fill"
        >
          <X className="w-4 h-4" aria-hidden />
        </button>
        <p className="text-xs text-t3 tabular-nums">
          {i + 1} de {pasos.length}
        </p>
        <h2 id="recorrido-titulo" className="mt-1 pr-8 text-lg font-bold">
          {paso.titulo}
        </h2>
        <p className="mt-2 text-sm text-t2 leading-relaxed">{paso.texto}</p>
        <div className="mt-4 flex items-center justify-end gap-2">
          {i > 0 && (
            <button
              type="button"
              className="btn btn-ghost !min-h-0 !py-2 text-sm"
              onClick={() => setI(i - 1)}
            >
              Anterior
            </button>
          )}
          <button
            ref={siguienteRef}
            type="button"
            className="btn btn-primary !min-h-0 !py-2 text-sm"
            onClick={() => (ultimo ? onCerrar() : setI(i + 1))}
          >
            {ultimo ? 'Terminar' : 'Siguiente'}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
