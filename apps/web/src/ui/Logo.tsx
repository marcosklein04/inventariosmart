/**
 * Logo de InventarioSmart: una caja de cartón con su cinta, como las del camión de la portada, en
 * tinta sobre baldosa ámbar. El mismo dibujo está en public/favicon.svg.
 */
function Marca({ className = '' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <path d="M16 3 28 9.5v13L16 29 4 22.5v-13z" fill="currentColor" />
      <path d="M16 3 28 9.5 16 16 4 9.5z" fill="var(--color-brand)" opacity=".55" />
      <path
        d="M9.8 6.3 22 12.9v5.2"
        fill="none"
        stroke="var(--color-brand)"
        strokeWidth="2.4"
        strokeLinecap="square"
      />
    </svg>
  );
}

export function Logo({
  conTexto = true,
  grande = false,
  className = '',
}: {
  conTexto?: boolean;
  grande?: boolean;
  className?: string;
}) {
  return (
    <span className={`inline-flex items-center gap-2.5 tracking-tight ${className}`}>
      <span
        className={`${grande ? 'w-10 h-10 rounded-xl p-2' : 'w-8 h-8 rounded-lg p-1.5'} bg-brand text-on-brand grid place-items-center shrink-0`}
      >
        <Marca className="w-full h-full" />
      </span>
      {conTexto && (
        <span className={grande ? 'text-xl' : 'text-[17px]'}>
          <span className="font-medium">Inventario</span>
          <span className="font-extrabold">Smart</span>
        </span>
      )}
    </span>
  );
}
