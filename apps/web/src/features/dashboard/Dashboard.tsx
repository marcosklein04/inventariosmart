import { ETIQUETA_MOTIVO_RESUMEN, mesActual, type Mes } from '@inventariosmart/shared';
import { useState } from 'react';
import { Link } from 'react-router';
import { formatearCobertura } from '@/lib/alertas';
import { mensajeDe } from '@/lib/api';
import { useDashboard } from '@/lib/dashboard';
import { formatearMes } from '@/lib/gastos';
import { formatearPesos } from '@/lib/productos';
import { RUTA_QUIEBRES, detallePanel, formatearPerdida } from '@/lib/quiebres-formato';
import {
  RUTA_STOCK_PARADO,
  detallePanel as detallePanelParado,
  formatearCapital,
} from '@/lib/stock-parado-formato';
import { formatearPct } from '@/lib/rentabilidad';
import { Aviso } from '@/ui/Aviso';
import { SelectorMes } from '@/ui/SelectorMes';
import { Skeleton } from '@/ui/Skeleton';

const entero = new Intl.NumberFormat('es-AR');

/** Frase de cabecera en lenguaje claro (HU-04 criterio 4). */
function fraseDelMes(d: {
  ventas: { unidadesVendidas: number; ventasNetas: string };
  mesAnterior: { variacionVentasPct: string | null };
}): string {
  const { unidadesVendidas, ventasNetas } = d.ventas;
  if (unidadesVendidas === 0) return 'Este mes todavía no registraste ventas.';
  const base = `Este mes vendiste ${entero.format(unidadesVendidas)} ${
    unidadesVendidas === 1 ? 'unidad' : 'unidades'
  } por ${formatearPesos(ventasNetas)} netos`;
  const v = d.mesAnterior.variacionVentasPct;
  if (v === null) return `${base}.`;
  const n = Number(v);
  if (n === 0) return `${base}, igual que el mes pasado.`;
  return `${base}, un ${formatearPct(String(Math.abs(n)))} ${n > 0 ? 'más' : 'menos'} que el mes pasado.`;
}

/** Sólo lo negativo se marca: un panel con todo en verde no destaca nada. */
const negativo = (monto: string | null) => (monto !== null && Number(monto) < 0 ? 'text-crit' : '');

function Kpi({
  titulo,
  cargando,
  valor,
  detalle,
}: {
  titulo: string;
  cargando: boolean;
  valor: string | null;
  detalle: React.ReactNode;
}) {
  return (
    <div className="bg-card p-4 sm:p-5 min-w-0">
      <dt className="text-sm text-t2">{titulo}</dt>
      {cargando ? (
        <>
          <Skeleton variante="numero" className="mt-2" />
          <Skeleton variante="linea" className="mt-2" />
        </>
      ) : (
        <>
          <dd
            className={`mt-1 text-lg sm:text-2xl font-bold tabular-nums tracking-tight ${negativo(valor)}`}
          >
            {valor === null ? '—' : formatearPesos(valor)}
          </dd>
          <dd className="mt-1 text-xs text-t3">{detalle}</dd>
        </>
      )}
    </div>
  );
}

/** Encabezado de un bloque del panel: título y, a la derecha, el enlace a la página completa. */
function Cabecera({ titulo, to, enlace }: { titulo: string; to?: string; enlace?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 px-5 pt-4 pb-3">
      <h3 className="font-semibold">{titulo}</h3>
      {to && (
        <Link to={to} className="text-sm text-t2 hover:text-t1 hover:underline">
          {enlace}
        </Link>
      )}
    </div>
  );
}

interface FilaReponer {
  id: string;
  nombre: string;
  situacion: string;
  critica: boolean;
  pedir: number | null;
}

/**
 * Une las alertas de stock (sin stock, bajo el mínimo) y las de reposición en una sola lista por
 * producto: antes el mismo producto aparecía en dos tarjetas.
 */
function filasReponer(
  a: NonNullable<ReturnType<typeof useDashboard>['data']>['alertas'],
): FilaReponer[] {
  const filas = new Map<string, FilaReponer>();
  for (const p of a.sinStock.items)
    filas.set(p.id, {
      id: p.id,
      nombre: p.nombre,
      situacion: 'Sin stock',
      critica: true,
      pedir: null,
    });
  for (const p of a.stockBajo.items)
    filas.set(p.id, {
      id: p.id,
      nombre: p.nombre,
      situacion: `Quedan ${p.stockActual} (mínimo ${p.stockSeguridad})`,
      critica: false,
      pedir: null,
    });
  for (const r of a.reposicion?.items ?? []) {
    const previa = filas.get(r.producto.id);
    filas.set(r.producto.id, {
      id: r.producto.id,
      nombre: r.producto.nombre,
      situacion:
        previa?.situacion === 'Sin stock'
          ? 'Sin stock'
          : `${formatearCobertura(r.diasCobertura)} de stock`.replace(/^./, (c) => c.toUpperCase()),
      critica: previa?.critica || r.severidad === 'CRITICA',
      pedir: r.cantidadSugerida,
    });
  }
  return [...filas.values()].sort((x, y) => Number(y.critica) - Number(x.critica));
}

/** Panel financiero del mes para DUENIO y CONTADOR (HU-04). */
export function Dashboard({ puedeOperar }: { puedeOperar: boolean }) {
  const [periodo, setPeriodo] = useState<Mes>(mesActual());
  const panel = useDashboard(periodo);
  const d = panel.data;
  const conQuiebres = !!d?.quiebres && Number(d.quiebres.gananciaPerdida) > 0;
  const conParado = !!d?.stockParado && Number(d.stockParado.capitalParado) > 0;
  const cargando = panel.isPending;
  const reponer = d ? filasReponer(d.alertas) : [];
  const variacion = d?.mesAnterior.variacionVentasPct ?? null;

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight first-letter:uppercase">
            {formatearMes(periodo)}
          </h1>
          <p className="text-t2 text-sm">
            {d ? fraseDelMes(d) : panel.isError ? mensajeDe(panel.error) : 'Cargando el panel…'}
          </p>
        </div>
        <SelectorMes valor={periodo} onChange={setPeriodo} />
      </div>

      {/* gap-px sobre el color del borde: líneas de 1 px entre celdas en cualquier cantidad de columnas. */}
      <dl className="card overflow-hidden grid grid-cols-2 xl:grid-cols-4 gap-px !bg-line">
        <Kpi
          titulo="Ventas netas del mes"
          cargando={cargando}
          valor={d?.ventas.ventasNetas ?? null}
          detalle={
            d &&
            (variacion === null ? (
              `Mes anterior: ${formatearPesos(d.mesAnterior.ventasNetas)}`
            ) : (
              <>
                <span className={Number(variacion) < 0 ? 'text-crit' : 'text-ok'}>
                  {Number(variacion) >= 0 ? '+' : '−'}
                  {formatearPct(String(Math.abs(Number(variacion))))}
                </span>{' '}
                respecto del mes anterior
              </>
            ))
          }
        />
        <Kpi
          titulo="Margen bruto"
          cargando={cargando}
          valor={d?.ventas.margenBruto ?? null}
          detalle={d && `${formatearPct(d.ventas.margenBrutoPct)} de las ventas`}
        />
        <Kpi
          titulo="Margen neto"
          cargando={cargando}
          valor={d?.ventas.margenNeto ?? null}
          detalle={
            d &&
            (d.ventas.margenNeto === null
              ? 'Falta cargar los gastos del mes'
              : `${formatearPct(d.ventas.margenNetoPct)} de las ventas, con ${formatearPesos(d.ventas.gastos)} de gastos`)
          }
        />
        <Kpi
          titulo="Stock valorizado"
          cargando={cargando}
          valor={d?.stock.valorizacion ?? null}
          detalle={
            d &&
            `${entero.format(d.stock.unidades)} unidades en ${d.stock.productosActivos} productos`
          }
        />
      </dl>

      {d?.ventas.motivo && (
        <Aviso tono="warn">
          {ETIQUETA_MOTIVO_RESUMEN[d.ventas.motivo]}{' '}
          {d.ventas.motivo === 'SIN_GASTOS' && puedeOperar && (
            <Link to={`/gastos/nuevo?periodo=${periodo}`} className="font-semibold underline">
              Cargar gastos
            </Link>
          )}
          {d.ventas.motivo === 'SIN_VENTAS' && puedeOperar && (
            <Link to="/movimientos/nuevo" className="font-semibold underline">
              Registrar una venta
            </Link>
          )}
        </Aviso>
      )}

      {(conQuiebres || conParado) && (
        <div className="grid gap-4 md:grid-cols-2">
          {conQuiebres && (
            <Link to={RUTA_QUIEBRES} className="card card-hover p-5 block">
              <p className="text-sm text-t2">Ganancia perdida por falta de stock</p>
              <p className="mt-1 text-xl font-bold tabular-nums text-crit">
                {formatearPerdida(d.quiebres!.gananciaPerdida)}
              </p>
              <p className="mt-1 text-xs text-t3">{detallePanel(d.quiebres!.productosAfectados)}</p>
            </Link>
          )}
          {conParado && (
            <Link to={RUTA_STOCK_PARADO} className="card card-hover p-5 block">
              <p className="text-sm text-t2">Plata parada en stock sin rotación</p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {formatearCapital(d.stockParado!.capitalParado)}
              </p>
              <p className="mt-1 text-xs text-t3">{detallePanelParado(d.stockParado!.productos)}</p>
            </Link>
          )}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2 items-start">
        <article className="card overflow-hidden">
          <Cabecera
            titulo="Para reponer"
            to={d?.alertas.reposicion ? '/alertas' : puedeOperar ? '/productos' : undefined}
            enlace={d?.alertas.reposicion ? 'Ver alertas' : 'Ver inventario'}
          />
          {cargando ? (
            <div className="space-y-2 px-5 pb-5">
              <Skeleton variante="fila" />
              <Skeleton variante="fila" />
            </div>
          ) : !d ? null : reponer.length === 0 ? (
            <p className="px-5 pb-5 text-sm text-t2">
              No hay productos sin stock, bajo el mínimo ni por agotarse.
            </p>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-xs text-t3 text-left border-y border-line">
                <tr>
                  <th className="font-medium px-5 py-2">Producto</th>
                  <th className="font-medium py-2">Situación</th>
                  <th className="font-medium py-2 text-right hidden sm:table-cell">Pedir</th>
                  {puedeOperar && (
                    <th className="pr-5">
                      <span className="sr-only">Acción</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {reponer.map((f) => (
                  <tr key={f.id}>
                    <td className="px-5 py-2.5 font-medium">{f.nombre}</td>
                    <td className={`py-2.5 ${f.critica ? 'text-crit' : 'text-t2'}`}>
                      {f.situacion}
                    </td>
                    <td className="py-2.5 text-right tabular-nums text-t2 hidden sm:table-cell">
                      {f.pedir ?? '—'}
                    </td>
                    {puedeOperar && (
                      <td className="py-2.5 pl-4 pr-5 text-right">
                        <Link
                          to={`/movimientos/nuevo?productoId=${f.id}&tipo=INGRESO`}
                          className="text-sm text-brand-3 hover:underline"
                        >
                          Ingresar
                        </Link>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {d && (
            <p className="px-5 py-3 text-xs text-t3 border-t border-line empty:hidden">
              {(d.alertas.sinStock.total > d.alertas.sinStock.items.length ||
                d.alertas.stockBajo.total > d.alertas.stockBajo.items.length) &&
                `En total: ${d.alertas.sinStock.total} sin stock y ${d.alertas.stockBajo.total} bajo el mínimo. `}
              {d.alertas.reposicion === null &&
                'Con el plan Pro, la app calcula cuándo reponer según tus ventas y la demora de cada proveedor.'}
            </p>
          )}
        </article>

        <article className="card overflow-hidden">
          <Cabecera
            titulo="Productos que más ganancia dejaron"
            to="/rentabilidad"
            enlace="Ver todos"
          />
          {cargando ? (
            <div className="space-y-2 px-5 pb-5">
              <Skeleton variante="fila" />
              <Skeleton variante="fila" />
              <Skeleton variante="fila" />
            </div>
          ) : d && d.topRentables.length === 0 ? (
            <p className="px-5 pb-5 text-sm text-t2">
              Sin ventas en el mes.{' '}
              {puedeOperar && (
                <Link to="/movimientos/nuevo" className="text-brand-3 hover:underline">
                  Registrar una venta
                </Link>
              )}
            </p>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-xs text-t3 text-left border-y border-line">
                <tr>
                  <th className="font-medium px-5 py-2">Producto</th>
                  <th className="font-medium py-2 text-right hidden sm:table-cell">Vendidas</th>
                  <th className="font-medium py-2 pl-3 text-right">Margen</th>
                  <th className="font-medium py-2 pl-3 pr-5 text-right">Ganancia</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {(d?.topRentables ?? []).map((p) => (
                  <tr key={p.producto.id}>
                    <td className="px-5 py-2.5 font-medium">{p.producto.nombre}</td>
                    <td className="py-2.5 text-right tabular-nums text-t2 hidden sm:table-cell">
                      {entero.format(p.unidadesVendidas)}
                    </td>
                    <td className="py-2.5 pl-3 text-right tabular-nums text-t2">
                      {formatearPct(p.margenBrutoPct)}
                    </td>
                    <td
                      className={`py-2.5 pl-3 pr-5 text-right tabular-nums font-medium ${negativo(p.margenBrutoMes)}`}
                    >
                      {formatearPesos(p.margenBrutoMes)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </article>
      </div>
    </section>
  );
}
