import { ArrowLeft, Eye, EyeOff } from 'lucide-react';
import { type ReactNode, useState } from 'react';
import { Link } from 'react-router';
import { Logo } from '@/ui/Logo';
import { Animado } from '@/features/publico/Animado';
import { Escalonado, Item } from '@/features/publico/Revelar';

/**
 * Pantalla de ingreso y de registro: el formulario a la izquierda y, desde 1024 px, una foto real
 * de la toma aérea de la portada a la derecha. Mismo lenguaje visual que la portada.
 */
export function PantallaAcceso({
  titulo,
  bajada,
  foto,
  frase,
  pie,
  children,
}: {
  titulo: ReactNode;
  bajada: string;
  foto: string;
  frase: ReactNode;
  pie: ReactNode;
  children: ReactNode;
}) {
  return (
    <Animado>
      <main className="min-h-full grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <section className="flex flex-col p-6 sm:p-10">
          <div className="flex items-center justify-between">
            <Link to="/" className="rounded-lg" aria-label="InventarioSmart, ir a la portada">
              <Logo />
            </Link>
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-t2 hover:text-t1 transition-colors"
            >
              <ArrowLeft className="w-4 h-4" aria-hidden />
              Volver
            </Link>
          </div>
          <Escalonado alMontar paso={0.06} className="w-full max-w-sm m-auto py-12">
            <Item>
              <h1 className="text-3xl font-extrabold tracking-tight leading-tight">{titulo}</h1>
            </Item>
            <Item>
              <p className="text-t2 mt-2 mb-8">{bajada}</p>
            </Item>
            <Item>{children}</Item>
            <Item>
              <p className="text-sm text-t2 text-center mt-8">{pie}</p>
            </Item>
          </Escalonado>
        </section>

        <aside className="relative hidden lg:block overflow-hidden m-3 rounded-3xl" aria-hidden>
          <img src={foto} alt="" className="absolute inset-0 w-full h-full object-cover" />
          <div className="absolute inset-0 bg-[linear-gradient(0deg,rgba(12,10,8,0.8),transparent_55%)]" />
          <p className="absolute inset-x-10 bottom-10 text-white text-3xl font-extrabold tracking-tight leading-tight max-w-md">
            {frase}
          </p>
        </aside>
      </main>
    </Animado>
  );
}

/** Contraseña con el botón para mostrarla: evita errores de tipeo sin un segundo campo. */
export function CampoContrasena({
  value,
  onChange,
  autoComplete,
  placeholder,
  extra,
}: {
  value: string;
  onChange: (v: string) => void;
  autoComplete: 'current-password' | 'new-password';
  placeholder?: string;
  extra?: ReactNode;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div>
      <div className="flex items-baseline justify-between mb-1.5">
        <label htmlFor={autoComplete} className="text-xs font-semibold text-t2">
          Contraseña
        </label>
        {extra}
      </div>
      <div className="relative">
        <input
          id={autoComplete}
          type={visible ? 'text' : 'password'}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="campo !pr-11"
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? 'Ocultar la contraseña' : 'Mostrar la contraseña'}
          aria-pressed={visible}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 p-2 rounded-lg text-t3 hover:text-t1"
        >
          {visible ? (
            <EyeOff className="w-4 h-4" aria-hidden />
          ) : (
            <Eye className="w-4 h-4" aria-hidden />
          )}
        </button>
      </div>
    </div>
  );
}
