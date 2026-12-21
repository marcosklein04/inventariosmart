import type { Producto } from '@inventariosmart/shared';
import { ArrowLeft, Trash2 } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link } from 'react-router';
import { mensajeDe } from '@/lib/api';
import { useRegistrarVenta } from '@/lib/movimientos';
import { formatearPesos } from '@/lib/productos';
import { Aviso } from '@/ui/Aviso';
import { BuscadorProducto } from './BuscadorProducto';

interface Renglon {
  producto: Producto;
  cantidad: string;
}

const unidades = (r: Renglon) => Number(r.cantidad) || 0;

/** Venta de varios productos en un paso (CP-10.12): /movimientos/venta. */
export function VentaPage() {
  const [renglones, setRenglones] = useState<Renglon[]>([]);
  const [aviso, setAviso] = useState<{ tono: 'ok' | 'error'; texto: string } | null>(null);
  const vender = useRegistrarVenta();

  // Elegir de nuevo el mismo producto suma una unidad.
  const agregar = (producto: Producto) => {
    setAviso(null);
    setRenglones((rs) =>
      rs.some((r) => r.producto.id === producto.id)
        ? rs.map((r) =>
            r.producto.id === producto.id ? { ...r, cantidad: String(unidades(r) + 1) } : r,
          )
        : [...rs, { producto, cantidad: '1' }],
    );
  };
  const cambiar = (id: string, cantidad: string) =>
    setRenglones((rs) => rs.map((r) => (r.producto.id === id ? { ...r, cantidad } : r)));

  const total = renglones.reduce((s, r) => s + unidades(r) * Number(r.producto.precioVenta), 0);
  const faltantes = renglones.filter((r) => unidades(r) > r.producto.stockActual);

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    setAviso(null);
    vender.mutate(
      { items: renglones.map((r) => ({ productoId: r.producto.id, cantidad: unidades(r) })) },
      {
        onSuccess: (v) => {
          setRenglones([]);
          setAviso({
            tono: 'ok',
            texto: `Venta registrada por ${formatearPesos(v.total)}. El stock ya está actualizado.`,
          });
        },
        onError: (err) => setAviso({ tono: 'error', texto: mensajeDe(err) }),
      },
    );
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <Link
        to="/movimientos"
        className="inline-flex items-center gap-1 text-sm text-t2 hover:text-t1"
      >
        <ArrowLeft className="w-4 h-4" aria-hidden />
        Movimientos
      </Link>
      <header>
        <h1 className="text-2xl font-extrabold tracking-tight">Nueva venta</h1>
        <p className="text-t2 text-sm mt-1">Agregá todo lo que se lleva el cliente.</p>
      </header>

      <div className="card p-5 space-y-5">
        <BuscadorProducto onElegir={agregar} />
        {aviso && <Aviso tono={aviso.tono}>{aviso.texto}</Aviso>}
        {renglones.length > 0 && (
          <form onSubmit={enviar} className="space-y-5">
            <ul className="divide-y divide-line">
              {renglones.map(({ producto: p, cantidad }) => (
                <li key={p.id} className="py-3 flex flex-wrap items-center gap-3 text-sm">
                  <span className="flex-1 min-w-40">
                    <span className="font-semibold">{p.nombre}</span>
                    <span className="block text-xs text-t2">
                      {formatearPesos(p.precioVenta)} · {p.stockActual} en stock
                    </span>
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={p.stockActual}
                    step={1}
                    required
                    value={cantidad}
                    onChange={(e) => cambiar(p.id, e.target.value)}
                    aria-label={`Cantidad de ${p.nombre}`}
                    className="w-20 rounded-lg bg-field border border-line px-2 py-1 text-right text-sm outline-none focus:border-brand-2"
                  />
                  <span className="w-28 text-right tabular-nums font-semibold">
                    {formatearPesos((Number(cantidad) || 0) * Number(p.precioVenta))}
                  </span>
                  <button
                    type="button"
                    aria-label={`Quitar ${p.nombre}`}
                    className="p-2 text-t2 hover:text-crit"
                    onClick={() => setRenglones((rs) => rs.filter((r) => r.producto.id !== p.id))}
                  >
                    <Trash2 className="w-4 h-4" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
            {faltantes.length > 0 && (
              <Aviso tono="warn">
                No alcanza el stock de {faltantes.map((r) => r.producto.nombre).join(', ')}.
              </Aviso>
            )}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-lg font-bold">
                Total <span className="tabular-nums">{formatearPesos(total)}</span>
              </p>
              <button type="submit" className="btn btn-primary" disabled={vender.isPending}>
                {vender.isPending ? 'Registrando…' : 'Registrar venta'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
