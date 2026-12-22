import type { Producto } from '@inventariosmart/shared';
import { Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useProductos } from '@/lib/productos';

/** Búsqueda de un producto activo por código o nombre; al elegirlo se vacía. */
export function BuscadorProducto({
  onElegir,
  error,
}: {
  onElegir: (p: Producto) => void;
  error?: string;
}) {
  const [busqueda, setBusqueda] = useState('');
  const [q, setQ] = useState('');
  useEffect(() => {
    const id = setTimeout(() => setQ(busqueda.trim()), 300);
    return () => clearTimeout(id);
  }, [busqueda]);
  const candidatos = useProductos({ q, activo: true }, 8);
  const resultados = candidatos.data?.pages[0]?.items ?? [];
  const elegir = (p: Producto) => {
    setBusqueda('');
    setQ('');
    onElegir(p);
  };

  return (
    <div>
      {/* La lupa se centra sobre el campo solo: con la lista abierta, el contenedor crece. */}
      <div className="relative">
        <Search
          className="w-4 h-4 text-t3 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          aria-hidden
        />
        <input
          type="search"
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
          placeholder="Buscar por código o nombre…"
          aria-label="Buscar producto"
          autoFocus
          aria-invalid={error ? true : undefined}
          className={`w-full rounded-xl bg-field border pl-9 pr-4 py-3 text-sm outline-none focus:ring-4 focus:ring-brand/15 ${
            error ? 'border-crit/60 focus:border-crit' : 'border-line focus:border-brand-2'
          }`}
        />
      </div>
      {error && <span className="block text-xs text-crit mt-1.5">{error}</span>}
      {(q || resultados.length > 0) && (
        <ul className="mt-2 rounded-xl border border-line divide-y divide-line overflow-hidden">
          {candidatos.isPending && <li className="px-4 py-2 text-sm text-t2">Buscando…</li>}
          {candidatos.isSuccess && resultados.length === 0 && (
            <li className="px-4 py-2 text-sm text-t2">Ningún producto coincide.</li>
          )}
          {resultados.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => elegir(r)}
                className="w-full flex items-center justify-between gap-3 px-4 py-2.5 text-left text-sm hover:bg-fill"
              >
                <span>
                  <span className="font-semibold">{r.nombre}</span>{' '}
                  <span className="text-xs text-t2 font-mono">{r.codigo}</span>
                </span>
                <span className="text-xs text-t2 tabular-nums whitespace-nowrap">
                  {r.stockActual} en stock
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
