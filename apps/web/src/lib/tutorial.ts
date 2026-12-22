import { planCumple, type Plan, type Rol } from '@inventariosmart/shared';

// Pasos del recorrido guiado, en el orden del menú. Puro, para probarlo sin React.

export interface PasoTutorial {
  titulo: string;
  texto: string;
  /** Ruta del ítem del menú que se resalta; sin ancla, el paso va centrado. */
  ancla?: string;
  roles: Rol[];
  plan: Plan;
}

const TODOS: Rol[] = ['DUENIO', 'EMPLEADO', 'CONTADOR'];
const DUENIO: Rol[] = ['DUENIO'];
const MOSTRADOR: Rol[] = ['DUENIO', 'EMPLEADO'];
const ANALISIS: Rol[] = ['DUENIO', 'CONTADOR'];

const PASOS: PasoTutorial[] = [
  {
    titulo: 'Te mostramos cómo funciona',
    texto:
      'Vamos a recorrer cada parte del menú en un minuto. Tocá Siguiente para avanzar, o la X si preferís verlo en otro momento: el botón Tutorial queda siempre arriba.',
    roles: TODOS,
    plan: 'FREE',
  },
  {
    titulo: 'Inicio',
    texto:
      'El resumen del mes: ventas sin IVA, margen bruto (lo que queda después de pagar la mercadería), margen neto (después de los gastos) y cuánto vale tu stock. También muestra qué conviene reponer.',
    ancla: '/',
    roles: ANALISIS,
    plan: 'FREE',
  },
  {
    titulo: 'Movimientos',
    texto:
      'Cada venta descuenta del stock y cada compra que entra lo suma. Cargalos con el botón Registrar movimiento de arriba. Si algo quedó mal cargado, se anula desde acá y el stock vuelve a como estaba.',
    ancla: '/movimientos',
    roles: TODOS,
    plan: 'FREE',
  },
  {
    titulo: 'Inventario',
    texto:
      'Tus productos con su stock. Cada uno lleva precio de venta, costo de reposición y stock de seguridad: la cantidad mínima que querés tener siempre. Si los tenés en Excel, los importás de una vez.',
    ancla: '/productos',
    roles: MOSTRADOR,
    plan: 'FREE',
  },
  {
    titulo: 'Rentabilidad',
    texto:
      'Tus productos ordenados por la ganancia que dejaron. El que más se vende no siempre es el que más te conviene.',
    ancla: '/rentabilidad',
    roles: ANALISIS,
    plan: 'FREE',
  },
  {
    titulo: 'Gastos',
    texto:
      'Alquiler, sueldos, luz, internet. Los que se repiten se cargan una vez como mensuales. Sin gastos, el margen neto no muestra lo que de verdad te queda.',
    ancla: '/gastos',
    roles: ANALISIS,
    plan: 'FREE',
  },
  {
    titulo: 'Alertas',
    texto:
      'La app calcula cuántos días de stock te quedan según lo que vendés y la demora del proveedor, y te avisa antes de quedarte sin nada. Desde una alerta armás la orden de compra.',
    ancla: '/alertas',
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Falta de stock y stock parado',
    texto:
      'Cuánto dejaste de vender por no tener un producto, y qué mercadería no se mueve y tiene plata inmovilizada.',
    ancla: '/quiebres',
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Inflación',
    texto:
      'Compara tus precios con la inflación del INDEC y el dólar del BCRA. Desde ahí remarcás varios productos juntos.',
    ancla: '/inflacion',
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Reportes',
    texto:
      'El resumen de cada semana: ventas, márgenes y lo que hay que reponer. Además te llega por correo todos los lunes.',
    ancla: '/reportes',
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Proveedores',
    texto:
      'A quién le comprás y cuántos días tarda en entregarte. Con esa demora la app te avisa a tiempo.',
    ancla: '/proveedores',
    roles: DUENIO,
    plan: 'FREE',
  },
  {
    titulo: 'Asistente',
    texto:
      'Preguntale como a un empleado: "¿qué me conviene reponer esta semana?". Te responde con los datos de tu comercio.',
    ancla: '/asistente',
    roles: DUENIO,
    plan: 'PREMIUM',
  },
  {
    titulo: 'Usuarios',
    texto:
      'Invitá a tu equipo por correo. Un empleado registra ventas pero no ve costos; un contador ve los números pero no toca el stock.',
    ancla: '/configuracion/usuarios',
    roles: DUENIO,
    plan: 'FREE',
  },
  {
    titulo: 'Integraciones',
    texto:
      'Conectá Tienda Nube, Mercado Libre o WooCommerce y cada venta online se descuenta sola del stock. El código de cada producto tiene que ser igual a su SKU en la tienda.',
    ancla: '/configuracion/integraciones',
    roles: DUENIO,
    plan: 'PRO',
  },
];

/** Los pasos que el rol puede usar con su plan (lo que no está en su menú no se muestra). */
export function pasosDelTutorial({ rol, plan }: { rol: Rol; plan: Plan }) {
  return PASOS.filter((p) => p.roles.includes(rol) && planCumple(plan, p.plan));
}
