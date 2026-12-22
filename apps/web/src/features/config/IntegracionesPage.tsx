import {
  ETIQUETA_PLATAFORMA,
  PLATAFORMAS,
  type Plataforma,
  type TiendaEstado,
} from '@inventariosmart/shared';
import { Plug, RefreshCw } from 'lucide-react';
import { type ChangeEvent, type FormEvent, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { ErrorApi, mensajeDe } from '@/lib/api';
import { formatearFechaHora } from '@/lib/movimientos';
import { formatearPesos } from '@/lib/productos';
import {
  type AccionTienda,
  type DatosWoo,
  useAccionTienda,
  useConectarTienda,
  useDesconectarTienda,
  useTiendas,
} from '@/lib/tiendas';
import { Aviso } from '@/ui/Aviso';
import { Confirmar } from '@/ui/Confirmar';
import { SkeletonFilas } from '@/ui/Skeleton';

type Pendiente = { tipo: 'enviarStock' | 'desconectar'; plataforma: Plataforma } | null;
type Mensaje = { tono: 'ok' | 'warn' | 'error'; texto: string } | null;

/** Cómo llegan los pedidos de cada plataforma. */
const LLEGADA: Record<Plataforma, string> = {
  tiendanube: 'Los pedidos pagados entran al momento.',
  mercadolibre: 'Los pedidos pagados se leen cada minuto.',
  woocommerce: 'Los pedidos pagados se leen cada minuto.',
};

/** Lo que tiene que hacer el dueño en la plataforma para cortar el acceso del todo. */
const AL_DESCONECTAR: Record<Plataforma, string> = {
  tiendanube: 'desinstalá también la aplicación en Tienda Nube',
  mercadolibre: 'quitale también el permiso a la aplicación desde tu cuenta de Mercado Libre',
  woocommerce: 'borrá también las claves en WooCommerce → Ajustes → Avanzado → API REST',
};

function resultado(a: AccionTienda, estados: TiendaEstado[]): Mensaje {
  const e = estados.find((x) => x.plataforma === a.plataforma)!;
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

/** Tiendas online (HU-20): una tarjeta por plataforma, con vínculos, stock y pedidos para revisar. */
export function IntegracionesPage() {
  const [params, setParams] = useSearchParams();
  const estados = useTiendas();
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

  // Vuelta de la autorización. El código sirve una sola vez: se usa y se saca de la dirección.
  // Tienda Nube y Mercado Libre traen `code` y `state`, que empieza con la plataforma.
  // WooCommerce ya quedó conectado con sus claves: falta sincronizar.
  const usado = useRef(false);
  useEffect(() => {
    const code = params.get('code');
    const woo = params.get('plataforma') === 'woocommerce';
    if ((!code && !woo) || usado.current) return;
    usado.current = true;
    setParams({}, { replace: true });
    if (woo) {
      ejecutar({ plataforma: 'woocommerce', tipo: 'sincronizar' });
      return;
    }
    const state = params.get('state') ?? '';
    const plataforma = PLATAFORMAS.find((p) => state.startsWith(`${p}:`));
    if (code && plataforma) ejecutar({ plataforma, tipo: 'volver', datos: { code, state } });
    else setAviso({ tono: 'warn', texto: 'Para terminar, conectá la tienda desde esta página.' });
  });

  const ocupado = accion.isPending || conectar.isPending || desconectar.isPending;
  const irA = (plataforma: Plataforma, woo?: DatosWoo) => {
    setAviso(null);
    conectar.mutate(
      { plataforma, woo },
      { onError: (err) => setAviso({ tono: 'error', texto: mensajeDe(err) }) },
    );
  };
  const nombre = confirmar ? ETIQUETA_PLATAFORMA[confirmar.plataforma] : '';
  const pendientes =
    confirmar &&
    estados.data?.find((e) => e.plataforma === confirmar.plataforma)?.porRevisar.length;

  return (
    <div className="space-y-6 max-w-3xl">
      <header>
        <h1 className="text-2xl font-extrabold tracking-tight">Integraciones</h1>
        <p className="text-t2 text-sm mt-1">
          Conectá tus tiendas online: lo que vendés en Tienda Nube, Mercado Libre o WooCommerce se
          descuenta solo del stock.
        </p>
        {/* Reglas comunes a las tres: van una vez acá y no repetidas en cada tarjeta. */}
        <ul className="mt-3 text-sm text-t2 list-disc pl-5 space-y-1">
          <li>Cada pedido pagado se registra como venta, al precio que se cobró.</li>
          <li>Los productos se unen por código: el SKU de la tienda tiene que ser igual.</li>
          <li>
            El stock de la tienda no cambia hasta que lo actives, después de ver las diferencias.
          </li>
          <li>No guardamos datos de tus compradores.</li>
        </ul>
      </header>

      {aviso && <Aviso tono={aviso.tono}>{aviso.texto}</Aviso>}
      {accion.isPending && <Aviso>Hablando con la tienda. Puede tardar unos segundos…</Aviso>}
      {estados.isPending && <SkeletonFilas />}
      {estados.isError && (
        <Aviso
          tono={
            estados.error instanceof ErrorApi && estados.error.es('PLAN_REQUERIDO')
              ? 'plan'
              : 'error'
          }
        >
          {mensajeDe(estados.error)}
        </Aviso>
      )}

      {estados.data?.map((e) => (
        <Tienda
          key={e.plataforma}
          e={e}
          ocupado={ocupado}
          ejecutar={ejecutar}
          conectar={(woo) => irA(e.plataforma, woo)}
          confirmar={(tipo) => setConfirmar({ tipo, plataforma: e.plataforma })}
        />
      ))}

      <Confirmar
        abierto={confirmar?.tipo === 'enviarStock'}
        titulo="¿Activar el envío de stock?"
        textoConfirmar="Activar"
        onConfirmar={() => {
          if (confirmar) ejecutar({ plataforma: confirmar.plataforma, tipo: 'enviarStock' });
          setConfirmar(null);
        }}
        onCancelar={() => setConfirmar(null)}
      >
        El stock de los productos vinculados en {nombre} se reemplaza por el de InventarioSmart.
      </Confirmar>
      <Confirmar
        abierto={confirmar?.tipo === 'desconectar'}
        titulo={`¿Desconectar ${nombre}?`}
        textoConfirmar="Desconectar"
        peligroso
        onConfirmar={() => {
          const plataforma = confirmar?.plataforma;
          setConfirmar(null);
          setAviso(null);
          if (!plataforma) return;
          desconectar.mutate(plataforma, {
            onSuccess: () => setAviso({ tono: 'ok', texto: 'Tienda desconectada.' }),
            onError: (err) => setAviso({ tono: 'error', texto: mensajeDe(err) }),
          });
        }}
        onCancelar={() => setConfirmar(null)}
      >
        Las ventas ya registradas se conservan. Las nuevas ventas online dejan de descontar stock
        {pendientes ? ', y los pedidos para revisar se descartan' : ''}. Si no la vas a usar más,{' '}
        {confirmar && AL_DESCONECTAR[confirmar.plataforma]}.
      </Confirmar>
    </div>
  );
}

function Tienda({
  e,
  ocupado,
  ejecutar,
  conectar,
  confirmar,
}: {
  e: TiendaEstado;
  ocupado: boolean;
  ejecutar: (a: AccionTienda) => void;
  conectar: (woo?: DatosWoo) => void;
  confirmar: (tipo: 'enviarStock' | 'desconectar') => void;
}) {
  const p = e.plataforma;
  const nombre = ETIQUETA_PLATAFORMA[p];
  const t = e.tienda;
  const [woo, setWoo] = useState<DatosWoo>({ url: '', clave: '', secreto: '' });

  if (!t) {
    const enviar = (ev: FormEvent) => {
      ev.preventDefault();
      conectar({ url: woo.url.trim(), clave: woo.clave.trim(), secreto: woo.secreto.trim() });
    };
    const campo = (nombre: keyof DatosWoo) => ({
      id: `woo-${nombre}`,
      required: true,
      className: 'campo mt-1.5',
      autoComplete: 'off',
      value: woo[nombre],
      onChange: (ev: ChangeEvent<HTMLInputElement>) =>
        setWoo({ ...woo, [nombre]: ev.target.value }),
    });
    return (
      <section className="card p-5 space-y-4" aria-label={nombre}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold">{nombre}</h2>
            <p className="text-sm text-t2">{LLEGADA[p]}</p>
          </div>
          {!e.configurada ? (
            <span className="etiqueta" title="Falta configurar la conexión en el servidor.">
              Todavía no disponible
            </span>
          ) : (
            p !== 'woocommerce' && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => conectar()}
                disabled={ocupado}
              >
                <Plug className="w-4 h-4" aria-hidden />
                Conectar {nombre}
              </button>
            )
          )}
        </div>
        {e.configurada && p === 'woocommerce' && (
          <form className="space-y-4 text-sm border-t border-line pt-4" onSubmit={enviar}>
            <p className="text-t2">
              En tu WordPress, abrí WooCommerce → Ajustes → Avanzado → API REST y agregá una clave
              con permiso de lectura y escritura. Copiá acá las dos que te muestra.
            </p>
            <label className="block" htmlFor="woo-url">
              <span className="text-xs font-semibold text-t2">Dirección de tu tienda</span>
              <input {...campo('url')} type="url" placeholder="https://mitienda.com.ar" />
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block" htmlFor="woo-clave">
                <span className="text-xs font-semibold text-t2">Clave del cliente</span>
                <input {...campo('clave')} placeholder="ck_…" />
              </label>
              <label className="block" htmlFor="woo-secreto">
                <span className="text-xs font-semibold text-t2">Clave secreta del cliente</span>
                <input {...campo('secreto')} type="password" placeholder="cs_…" />
              </label>
            </div>
            <button type="submit" className="btn btn-primary" disabled={ocupado}>
              <Plug className="w-4 h-4" aria-hidden />
              Conectar
            </button>
          </form>
        )}
      </section>
    );
  }

  return (
    <section className="space-y-4" aria-label={nombre}>
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-t3">{nombre}</p>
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
              onClick={() => ejecutar({ plataforma: p, tipo: 'sincronizar' })}
              disabled={ocupado}
            >
              <RefreshCw className="w-4 h-4" aria-hidden />
              Sincronizar ahora
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => confirmar('desconectar')}
              disabled={ocupado}
            >
              Desconectar
            </button>
          </div>
        </div>
        {t.sinAcceso && (
          <div className="space-y-3">
            <Aviso tono="error">
              {nombre} ya no acepta la conexión. Volvé a conectar para no perder ventas.
            </Aviso>
            {p === 'woocommerce' ? (
              <p className="text-sm text-t2">
                Desconectala y conectala de nuevo con claves nuevas.
              </p>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => conectar()}
                disabled={ocupado}
              >
                Volver a conectar
              </button>
            )}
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
      </div>

      {e.porRevisar.length > 0 && (
        <div className="card p-5 space-y-3">
          <h3 className="font-bold">Pedidos para revisar</h3>
          <p className="text-sm text-t2">
            Están pagados, pero no se pudieron registrar. Corregí lo que falta y probá de nuevo, o
            cancelalos en la tienda.
          </p>
          <ul className="divide-y divide-line">
            {e.porRevisar.map((x) => (
              <li key={x.id} className="py-3 flex flex-wrap items-start justify-between gap-3">
                <div className="text-sm min-w-0">
                  <p className="font-semibold">Pedido #{x.numero}</p>
                  <p className="text-crit">{x.motivo}</p>
                  <ul className="text-xs text-t2 mt-1">
                    {x.lineas.map((l) => (
                      <li key={l.id}>
                        {l.cantidad} × {l.nombre} a {formatearPesos(l.precio)}
                      </li>
                    ))}
                  </ul>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => ejecutar({ plataforma: p, tipo: 'registrar', pedidoId: x.id })}
                  disabled={ocupado}
                >
                  Registrar
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="card p-5 space-y-3">
        <h3 className="font-bold">Stock en {nombre}</h3>
        {t.variosDepositos ? (
          <Aviso tono="warn">
            {p === 'mercadolibre'
              ? 'Tenés publicaciones en Full o con stock en varios depósitos.'
              : 'Tu tienda tiene varios depósitos.'}{' '}
            Las ventas se registran igual, pero el stock lo tenés que cargar en {nombre}.
          </Aviso>
        ) : t.enviaStock ? (
          <p className="text-sm text-t2">
            Activado. Cada cambio de stock llega a la tienda en menos de un minuto. No lo cargues a
            mano en {nombre}: se reemplaza por el de acá.
          </p>
        ) : (
          <>
            <p className="text-sm text-t2">
              Cuando lo actives, el stock de InventarioSmart reemplaza al de la tienda.
              {e.diferencias.length > 0 ? ' Esto es lo que cambiaría:' : ' Hoy los dos coinciden.'}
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
                          {d.nombre} <span className="text-xs text-t3 font-mono">{d.codigo}</span>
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
              onClick={() => confirmar('enviarStock')}
              disabled={ocupado || t.sinAcceso}
            >
              Activar el envío de stock
            </button>
          </>
        )}
      </div>
    </section>
  );
}
