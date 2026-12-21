import type { TiendaNubeEstado } from '@inventariosmart/shared';
import { Plug, RefreshCw } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { ErrorApi, mensajeDe } from '@/lib/api';
import { formatearFechaHora } from '@/lib/movimientos';
import { formatearPesos } from '@/lib/productos';
import {
  type AccionTienda,
  useAccionTienda,
  useConectarTienda,
  useDesconectarTienda,
  useTiendaNube,
} from '@/lib/tiendanube';
import { Aviso } from '@/ui/Aviso';
import { Confirmar } from '@/ui/Confirmar';
import { SkeletonFilas } from '@/ui/Skeleton';

type Pendiente = 'enviarStock' | 'desconectar' | null;
type Mensaje = { tono: 'ok' | 'warn' | 'error'; texto: string } | null;

function resultado(a: AccionTienda, e: TiendaNubeEstado): Mensaje {
  if (a.tipo === 'volver') {
    return { tono: 'ok', texto: `Tienda conectada. ${e.vinculados} productos vinculados.` };
  }
  if (a.tipo === 'enviarStock') {
    return { tono: 'ok', texto: 'Listo. La tienda ya muestra tu stock.' };
  }
  if (a.tipo === 'registrar') {
    const sigue = e.porRevisar.find((p) => p.id === a.pedidoId);
    return sigue
      ? { tono: 'warn', texto: `El pedido #${sigue.numero} sigue pendiente: ${sigue.motivo}` }
      : { tono: 'ok', texto: 'Pedido registrado. El stock ya está actualizado.' };
  }
  return { tono: 'ok', texto: 'Tienda sincronizada.' };
}

/** Conexión con Tienda Nube (HU-20): estado, vínculos, stock y pedidos para revisar. */
export function IntegracionesPage() {
  const [params, setParams] = useSearchParams();
  const estado = useTiendaNube();
  const accion = useAccionTienda();
  const conectar = useConectarTienda();
  const desconectar = useDesconectarTienda();
  const [aviso, setAviso] = useState<Mensaje>(null);
  const [confirmar, setConfirmar] = useState<Pendiente>(null);

  const ejecutar = (a: AccionTienda) => {
    setAviso(null);
    accion.mutate(a, {
      onSuccess: (e) => setAviso(resultado(a, e)),
      onError: (err) => setAviso({ tono: 'error', texto: mensajeDe(err) }),
    });
  };

  // Vuelta de Tienda Nube. El código sirve una sola vez: se usa y se saca de la dirección.
  const usado = useRef(false);
  useEffect(() => {
    const code = params.get('code');
    if (!code || usado.current) return;
    usado.current = true;
    const state = params.get('state');
    setParams({}, { replace: true });
    if (state) ejecutar({ tipo: 'volver', datos: { code, state } });
    else setAviso({ tono: 'warn', texto: 'Para terminar, conectá la tienda desde esta página.' });
  });

  const ocupado = accion.isPending || conectar.isPending || desconectar.isPending;
  const e = estado.data;
  const t = e?.tienda;
  const irATiendaNube = () => {
    setAviso(null);
    conectar.mutate(undefined, {
      onError: (err) => setAviso({ tono: 'error', texto: mensajeDe(err) }),
    });
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <header>
        <h1 className="text-2xl font-extrabold tracking-tight">Integraciones</h1>
        <p className="text-t2 text-sm mt-1">
          Conectá tu Tienda Nube: lo que vendés online se descuenta solo del stock.
        </p>
      </header>

      {aviso && <Aviso tono={aviso.tono}>{aviso.texto}</Aviso>}
      {accion.isPending && <Aviso>Hablando con Tienda Nube. Puede tardar unos segundos…</Aviso>}
      {estado.isPending && <SkeletonFilas />}
      {estado.isError && (
        <Aviso
          tono={
            estado.error instanceof ErrorApi && estado.error.es('PLAN_REQUERIDO') ? 'plan' : 'error'
          }
        >
          {mensajeDe(estado.error)}
        </Aviso>
      )}

      {e && !t && (
        <section className="card p-5 space-y-4">
          <h2 className="font-bold">Tienda Nube</h2>
          <ul className="text-sm text-t2 list-disc pl-5 space-y-1">
            <li>Cada pedido pagado se registra como venta, al precio que se cobró.</li>
            <li>Los productos se unen por código: el SKU de la tienda tiene que ser igual.</li>
            <li>
              El stock de la tienda no cambia hasta que lo actives, después de ver las diferencias.
            </li>
            <li>No guardamos datos de tus compradores.</li>
          </ul>
          {e.configurada ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={irATiendaNube}
              disabled={ocupado}
            >
              <Plug className="w-4 h-4" aria-hidden />
              Conectar mi tienda
            </button>
          ) : (
            <Aviso>Todavía no está disponible: falta configurar la conexión en el servidor.</Aviso>
          )}
        </section>
      )}

      {e && t && (
        <>
          <section className="card p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="font-bold">{t.nombre}</h2>
                <p className="text-sm text-t2">
                  {t.sincronizadaEn
                    ? `Última sincronización: ${formatearFechaHora(t.sincronizadaEn)}`
                    : 'Todavía no se sincronizó.'}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => ejecutar({ tipo: 'sincronizar' })}
                  disabled={ocupado}
                >
                  <RefreshCw className="w-4 h-4" aria-hidden />
                  Sincronizar ahora
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => setConfirmar('desconectar')}
                  disabled={ocupado}
                >
                  Desconectar
                </button>
              </div>
            </div>
            {t.sinAcceso && (
              <div className="space-y-3">
                <Aviso tono="error">
                  Tienda Nube ya no acepta la conexión. Volvé a conectar para no perder ventas.
                </Aviso>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={irATiendaNube}
                  disabled={ocupado}
                >
                  Volver a conectar
                </button>
              </div>
            )}
            <dl className="grid gap-3 sm:grid-cols-2 text-sm">
              <div>
                <dt className="text-t2">Productos vinculados</dt>
                <dd className="font-semibold tabular-nums">{e.vinculados}</dd>
              </div>
              <div>
                <dt className="text-t2">Tuyos que no están en la tienda</dt>
                <dd className="font-semibold tabular-nums">{e.sinVincular}</dd>
              </div>
            </dl>
            {e.soloEnTienda.length > 0 && (
              <details className="text-sm">
                <summary className="cursor-pointer font-semibold">
                  SKU de la tienda sin producto acá ({e.soloEnTienda.length})
                </summary>
                <p className="mt-2 font-mono text-xs text-t2 break-words">
                  {e.soloEnTienda.join(', ')}
                </p>
              </details>
            )}
            {e.repetidos.length > 0 && (
              <Aviso tono="warn">
                Estos SKU están en más de un artículo de la tienda y no se vinculan:{' '}
                {e.repetidos.join(', ')}. Dejá cada uno en un solo artículo y sincronizá.
              </Aviso>
            )}
          </section>

          {e.porRevisar.length > 0 && (
            <section className="card p-5 space-y-3">
              <h2 className="font-bold">Pedidos para revisar</h2>
              <p className="text-sm text-t2">
                Están pagados, pero no se pudieron registrar. Corregí lo que falta y probá de nuevo,
                o cancelalos en la tienda.
              </p>
              <ul className="divide-y divide-line">
                {e.porRevisar.map((p) => (
                  <li key={p.id} className="py-3 flex flex-wrap items-start justify-between gap-3">
                    <div className="text-sm min-w-0">
                      <p className="font-semibold">Pedido #{p.numero}</p>
                      <p className="text-crit">{p.motivo}</p>
                      <ul className="text-xs text-t2 mt-1">
                        {p.lineas.map((l) => (
                          <li key={l.id}>
                            {l.cantidad} × {l.nombre} a {formatearPesos(l.precio)}
                          </li>
                        ))}
                      </ul>
                    </div>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() => ejecutar({ tipo: 'registrar', pedidoId: p.id })}
                      disabled={ocupado}
                    >
                      Registrar
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="card p-5 space-y-3">
            <h2 className="font-bold">Stock de la tienda</h2>
            {t.variosDepositos ? (
              <Aviso tono="warn">
                Tu tienda tiene varios depósitos. Las ventas se registran igual, pero el stock lo
                tenés que cargar en Tienda Nube.
              </Aviso>
            ) : t.enviaStock ? (
              <p className="text-sm text-t2">
                Activado. Cada cambio de stock llega a la tienda en menos de un minuto. No lo
                cargues a mano en Tienda Nube: se reemplaza por el de acá.
              </p>
            ) : (
              <>
                <p className="text-sm text-t2">
                  Cuando lo actives, el stock de InventarioSmart reemplaza al de la tienda.
                  {e.diferencias.length > 0
                    ? ' Esto es lo que cambiaría:'
                    : ' Hoy los dos coinciden.'}
                </p>
                {e.diferencias.length > 0 && (
                  <div className="overflow-auto max-h-80">
                    <table className="w-full text-sm">
                      <thead className="text-xs text-t3 text-left">
                        <tr>
                          <th className="py-2">Producto</th>
                          <th className="py-2 text-right">En la tienda</th>
                          <th className="py-2 text-right">Va a quedar</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {e.diferencias.map((d) => (
                          <tr key={d.codigo}>
                            <td className="py-2">
                              {d.nombre}{' '}
                              <span className="text-xs text-t3 font-mono">{d.codigo}</span>
                            </td>
                            <td className="py-2 text-right tabular-nums">
                              {d.stockTienda ?? 'Sin límite'}
                            </td>
                            <td
                              className={`py-2 text-right tabular-nums font-semibold ${d.stockLocal === 0 ? 'text-crit' : ''}`}
                            >
                              {d.stockLocal}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => setConfirmar('enviarStock')}
                  disabled={ocupado || t.sinAcceso}
                >
                  Activar el envío de stock
                </button>
              </>
            )}
          </section>
        </>
      )}

      <Confirmar
        abierto={confirmar === 'enviarStock'}
        titulo="¿Activar el envío de stock?"
        textoConfirmar="Activar"
        onConfirmar={() => {
          setConfirmar(null);
          ejecutar({ tipo: 'enviarStock' });
        }}
        onCancelar={() => setConfirmar(null)}
      >
        El stock de los productos vinculados en Tienda Nube se reemplaza por el de InventarioSmart.
      </Confirmar>
      <Confirmar
        abierto={confirmar === 'desconectar'}
        titulo="¿Desconectar la tienda?"
        textoConfirmar="Desconectar"
        peligroso
        onConfirmar={() => {
          setConfirmar(null);
          setAviso(null);
          desconectar.mutate(undefined, {
            onSuccess: () => setAviso({ tono: 'ok', texto: 'Tienda desconectada.' }),
            onError: (err) => setAviso({ tono: 'error', texto: mensajeDe(err) }),
          });
        }}
        onCancelar={() => setConfirmar(null)}
      >
        Las ventas ya registradas se conservan. Las nuevas ventas online dejan de descontar stock
        {e && e.porRevisar.length > 0 && ', y los pedidos para revisar se descartan'}. Si no la vas
        a usar más, desinstalá también la aplicación en Tienda Nube.
      </Confirmar>
    </div>
  );
}
