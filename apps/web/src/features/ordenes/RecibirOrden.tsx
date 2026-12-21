import type { OrdenCompra } from '@inventariosmart/shared';
import { PackageCheck } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { mensajeDe } from '@/lib/api';
import { useRecibirOrden } from '@/lib/ordenes';
import { Aviso } from '@/ui/Aviso';

/** Lo que falta recibir de cada producto; nunca negativo si llegó de más. */
const pendiente = (i: OrdenCompra['items'][number]) => Math.max(0, i.cantidad - i.cantidadRecibida);

/**
 * Registro de una entrega (HU-07, CP-07.7). Se monta con `key={orden.actualizadoEn}`: después de
 * cada recepción arranca de nuevo con lo que falta.
 */
export function RecibirOrden({
  orden,
  onRecibida,
}: {
  orden: OrdenCompra;
  onRecibida: (o: OrdenCompra) => void;
}) {
  const recibir = useRecibirOrden();
  const [cantidades, setCantidades] = useState<Record<string, string>>(() =>
    Object.fromEntries(orden.items.map((i) => [i.producto.id, String(pendiente(i))])),
  );
  const [actualizarCostos, setActualizarCostos] = useState(false);
  const [cerrar, setCerrar] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const items = orden.items.map((i) => ({
      productoId: i.producto.id,
      cantidad: Number(cantidades[i.producto.id] || 0),
    }));
    if (!cerrar && items.every((i) => i.cantidad === 0)) {
      setError('Indicá cuánto llegó de al menos un producto.');
      return;
    }
    recibir.mutate(
      { id: orden.id, actualizadoEn: orden.actualizadoEn, items, actualizarCostos, cerrar },
      { onSuccess: onRecibida, onError: (err) => setError(mensajeDe(err)) },
    );
  };

  return (
    <form className="card p-5 space-y-4" onSubmit={enviar}>
      <div>
        <h2 className="font-bold">Recibir mercadería</h2>
        <p className="text-sm text-t2 mt-1">
          Poné lo que llegó en esta entrega. Entra al stock como ingreso.
        </p>
      </div>
      <ul className="divide-y divide-line">
        {orden.items.map((i) => (
          <li key={i.producto.id} className="py-2 flex items-center justify-between gap-4 text-sm">
            <span>
              <span className="font-semibold">{i.producto.nombre}</span>
              <span className="block text-xs text-t3">
                Pedidas {i.cantidad} · recibidas {i.cantidadRecibida}
              </span>
            </span>
            <input
              type="number"
              min={0}
              step={1}
              required
              aria-label={`Unidades recibidas de ${i.producto.nombre}`}
              value={cantidades[i.producto.id] ?? ''}
              onChange={(e) => setCantidades((c) => ({ ...c, [i.producto.id]: e.target.value }))}
              className="w-24 rounded-lg bg-field border border-line px-2 py-1 text-right text-sm outline-none focus:border-brand-2"
            />
          </li>
        ))}
      </ul>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={actualizarCostos}
          onChange={(e) => setActualizarCostos(e.target.checked)}
        />
        Actualizar el costo de los productos con el de esta orden
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={cerrar}
          onChange={(e) => setCerrar(e.target.checked)}
        />
        Lo que falta no va a llegar: cerrar la orden
      </label>
      {error && <Aviso tono="error">{error}</Aviso>}
      <button type="submit" className="btn btn-primary" disabled={recibir.isPending}>
        <PackageCheck className="w-4 h-4" aria-hidden />
        Registrar recepción
      </button>
    </form>
  );
}
