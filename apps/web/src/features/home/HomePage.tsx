import { ETIQUETA_PLATAFORMA, planCumple } from '@inventariosmart/shared';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { Dashboard } from '@/features/dashboard/Dashboard';
import { Contexto } from '@/features/inflacion/Contexto';
import { api, desenvolver, mensajeDe } from '@/lib/api';
import { useMe } from '@/lib/me';
import { useProductos } from '@/lib/productos';
import { RUTA_INTEGRACIONES, useTiendas } from '@/lib/tiendas';
import { Aviso } from '@/ui/Aviso';

/**
 * Inicio: saludo con el comercio y el panel financiero (HU-04) para DUENIO y CONTADOR; el
 * EMPLEADO ve su inicio operativo porque no accede al panel (Propuesta §2.4). Los accesos a cada
 * sección están en la navegación (web-redesign, design D5).
 */
export function HomePage() {
  const me = useMe();
  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => desenvolver(await api.GET('/api/v1/health')),
    refetchInterval: 60_000,
  });

  const rol = me.data?.rol;
  const esEmpleado = rol === 'EMPLEADO';
  const vePanel = rol === 'DUENIO' || rol === 'CONTADOR';
  const conAlertas = vePanel && planCumple(me.data?.plan ?? 'FREE', 'PRO');
  const tiendas = useTiendas(conAlertas && rol === 'DUENIO').data ?? [];
  const porRevisar = tiendas.reduce((n, t) => n + t.porRevisar.length, 0);
  const cortada = tiendas.find((t) => t.tienda?.sinAcceso);
  // El EMPLEADO no ve el panel: su inicio resume el stock con dos consultas al listado.
  const bajos = useProductos({ estado: 'BAJO', activo: true }, 100, esEmpleado);
  const sinStock = useProductos({ estado: 'SIN_STOCK', activo: true }, 100, esEmpleado);
  const conteo = (r: typeof bajos): string | null => {
    const pagina = r.data?.pages[0];
    if (!pagina) return null;
    return pagina.siguienteCursor ? 'más de 100' : String(pagina.items.length);
  };

  if (!me.data) return null;
  const { comercio } = me.data;
  const caido = health.isError || (health.data && health.data.db !== 'ok');

  return (
    <div className="space-y-8">
      {!vePanel && <h1 className="text-2xl font-bold tracking-tight">{comercio.nombre}</h1>}

      {caido && (
        <Aviso tono="error">
          {health.isError
            ? mensajeDe(health.error)
            : 'La base de datos no responde: los datos pueden no estar al día.'}
        </Aviso>
      )}

      {(porRevisar > 0 || cortada) && (
        <Aviso tono="warn">
          {cortada
            ? `Se cortó la conexión con ${ETIQUETA_PLATAFORMA[cortada.plataforma]}. `
            : `${porRevisar} ${porRevisar === 1 ? 'pedido online no se pudo registrar' : 'pedidos online no se pudieron registrar'}. `}
          <Link to={RUTA_INTEGRACIONES} className="font-semibold underline">
            Revisar
          </Link>
        </Aviso>
      )}

      {vePanel && <Dashboard puedeOperar={rol === 'DUENIO'} />}

      <Contexto conStock={vePanel} />

      {esEmpleado && (
        <section className="grid gap-3 sm:grid-cols-2" aria-label="Accesos">
          <Link to="/productos" className="card card-hover p-5">
            <h2 className="font-semibold">Inventario</h2>
            <p className="text-t2 text-sm">Productos, precios y stock con su estado.</p>
            {bajos.isSuccess && sinStock.isSuccess && (
              <p className="text-sm mt-2">
                <span className="text-warn">{conteo(bajos)} con stock bajo</span>
                <span className="text-t3">, </span>
                <span className="text-crit">{conteo(sinStock)} sin stock</span>
              </p>
            )}
          </Link>
          <Link to="/movimientos/nuevo" className="card card-hover p-5">
            <h2 className="font-semibold">Registrar un movimiento</h2>
            <p className="text-t2 text-sm">
              Ventas, ingresos y ajustes; el stock se actualiza solo.
            </p>
          </Link>
        </section>
      )}
    </div>
  );
}
