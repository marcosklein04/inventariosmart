import { planCumple, type Plan, type Rol } from '@inventariosmart/shared';

// Pasos del tutorial como datos: cada rol ve sólo lo que puede usar; lo que pide otro plan queda
// marcado. Puro, para probarlo sin React.

interface Accion {
  etiqueta: string;
  to: string;
  roles?: Rol[];
}

export interface PasoTutorial {
  titulo: string;
  texto: string[];
  acciones: Accion[];
  roles: Rol[];
  plan: Plan;
}

const TODOS: Rol[] = ['DUENIO', 'EMPLEADO', 'CONTADOR'];
const DUENIO: Rol[] = ['DUENIO'];
const MOSTRADOR: Rol[] = ['DUENIO', 'EMPLEADO'];
const ANALISIS: Rol[] = ['DUENIO', 'CONTADOR'];

const PASOS: PasoTutorial[] = [
  {
    titulo: 'Revisá los datos de tu comercio',
    texto: [
      'Confirmá el nombre del comercio y la alícuota de IVA que se usa por defecto. Esa alícuota se aplica a cada producto nuevo, y después la podés cambiar en cada uno.',
    ],
    acciones: [{ etiqueta: 'Ir a Comercio', to: '/configuracion/comercio' }],
    roles: DUENIO,
    plan: 'FREE',
  },
  {
    titulo: 'Cargá tus productos',
    texto: [
      'Cada producto lleva código, nombre, precio de venta y costo de reposición, que es lo que te cuesta comprarlo hoy. Con esos dos números la app calcula cuánto ganás con cada venta.',
      'El stock de seguridad es la cantidad mínima que querés tener siempre. Cuando el stock baja de ahí, el producto aparece para reponer.',
      'Si ya tenés tus productos en una planilla de Excel, importalos todos de una vez.',
    ],
    acciones: [
      { etiqueta: 'Nuevo producto', to: '/productos/nuevo', roles: DUENIO },
      { etiqueta: 'Importar desde Excel', to: '/importar', roles: DUENIO },
      { etiqueta: 'Ver inventario', to: '/productos' },
    ],
    roles: MOSTRADOR,
    plan: 'FREE',
  },
  {
    titulo: 'Sumá a tus proveedores',
    texto: [
      'Cargá a quién le comprás y cuántos días tarda en entregarte. La app usa esa demora para avisarte a tiempo, antes de que te quedes sin mercadería.',
      'Asigná a cada producto su proveedor principal desde la ficha del producto.',
    ],
    acciones: [{ etiqueta: 'Nuevo proveedor', to: '/proveedores/nuevo' }],
    roles: DUENIO,
    plan: 'FREE',
  },
  {
    titulo: 'Registrá cada venta y cada compra',
    texto: [
      'Cada venta descuenta del stock. Desde Nueva venta podés cargar varios productos juntos, como en un ticket.',
      'Cuando entra mercadería, registrala como ingreso. Si contás el stock y no coincide con la app, cargá un ajuste con el motivo.',
      'Un movimiento mal cargado no se borra: se anula desde Movimientos y el stock vuelve a como estaba.',
    ],
    acciones: [
      { etiqueta: 'Nueva venta', to: '/movimientos/venta' },
      { etiqueta: 'Registrar ingreso o ajuste', to: '/movimientos/nuevo' },
    ],
    roles: MOSTRADOR,
    plan: 'FREE',
  },
  {
    titulo: 'Anotá los gastos del local',
    texto: [
      'Alquiler, sueldos, luz, internet. Si un gasto se repite todos los meses, cargalo como mensual y no hace falta volver a anotarlo.',
      'Sin gastos cargados, el margen neto es igual al bruto y no muestra lo que de verdad te queda.',
    ],
    acciones: [
      { etiqueta: 'Nuevo gasto', to: '/gastos/nuevo', roles: DUENIO },
      { etiqueta: 'Ver gastos', to: '/gastos' },
    ],
    roles: ANALISIS,
    plan: 'FREE',
  },
  {
    titulo: 'Leé el inicio',
    texto: [
      'Ventas netas: lo que vendiste en el mes, sin IVA. Margen bruto: lo que te queda después de pagar la mercadería. Margen neto: lo que queda después de los gastos. Stock valorizado: cuánto vale lo que tenés en el depósito.',
      'Con las flechas de arriba cambiás de mes. En "Para reponer" ves lo que se está por terminar y cuánto conviene pedir.',
    ],
    acciones: [{ etiqueta: 'Ir al inicio', to: '/' }],
    roles: ANALISIS,
    plan: 'FREE',
  },
  {
    titulo: 'Mirá qué te deja más plata',
    texto: [
      'Rentabilidad ordena tus productos por la ganancia que dejaron. Un producto que se vende mucho no siempre es el que más te conviene.',
    ],
    acciones: [{ etiqueta: 'Ir a Rentabilidad', to: '/rentabilidad' }],
    roles: ANALISIS,
    plan: 'FREE',
  },
  {
    titulo: 'Reponé antes de quedarte sin stock',
    texto: [
      'La app calcula cuántos días de stock te quedan según lo que vendés de cada producto y la demora del proveedor. Te avisa en Alertas y por correo, todas las mañanas.',
      'Desde las alertas armás una orden de compra con las cantidades sugeridas y se la mandás al proveedor por correo o WhatsApp.',
    ],
    acciones: [
      { etiqueta: 'Ver alertas', to: '/alertas' },
      { etiqueta: 'Nueva orden de compra', to: '/ordenes/nueva' },
    ],
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Encontrá la plata que se pierde',
    texto: [
      'Falta de stock estima cuánto dejaste de vender por no tener un producto. Stock parado muestra la mercadería que no se mueve y la plata que tenés inmovilizada ahí.',
    ],
    acciones: [
      { etiqueta: 'Falta de stock', to: '/quiebres' },
      { etiqueta: 'Stock parado', to: '/stock-parado' },
    ],
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Seguile el ritmo a la inflación',
    texto: [
      'Inflación compara tus precios con la inflación del INDEC y el dólar del BCRA, para ver qué quedó atrasado.',
      'Desde ahí remarcás en tanda: elegís los productos y el porcentaje, revisás cómo quedan y lo aplicás de una vez.',
    ],
    acciones: [
      { etiqueta: 'Ir a Inflación', to: '/inflacion' },
      { etiqueta: 'Remarcar precios', to: '/remarcar' },
    ],
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Recibí el resumen de la semana',
    texto: [
      'Todos los lunes te llega por correo un reporte con las ventas, los márgenes y lo que hay que reponer. También lo ves en Reportes y lo podés descargar en Excel.',
    ],
    acciones: [{ etiqueta: 'Ver reportes', to: '/reportes' }],
    roles: ANALISIS,
    plan: 'PRO',
  },
  {
    titulo: 'Conectá tu tienda online',
    texto: [
      'Si vendés en Tienda Nube, Mercado Libre o WooCommerce, conectala y cada venta online se descuenta sola del stock. Los productos se reconocen por el código, que tiene que ser igual al SKU de la tienda.',
    ],
    acciones: [{ etiqueta: 'Ir a Integraciones', to: '/configuracion/integraciones' }],
    roles: DUENIO,
    plan: 'PRO',
  },
  {
    titulo: 'Preguntale al asistente',
    texto: [
      'Escribile como le hablarías a un empleado: "¿qué me conviene reponer esta semana?" o "¿qué producto me dejó más ganancia en noviembre?". Responde con los datos de tu comercio.',
    ],
    acciones: [{ etiqueta: 'Abrir el asistente', to: '/asistente' }],
    roles: DUENIO,
    plan: 'PREMIUM',
  },
  {
    titulo: 'Sumá a tu equipo',
    texto: [
      'Invitá a quien trabaja con vos por su correo. Un empleado registra ventas y movimientos pero no ve costos ni márgenes. Un contador ve los números pero no toca el stock.',
    ],
    acciones: [{ etiqueta: 'Ir a Usuarios', to: '/configuracion/usuarios' }],
    roles: DUENIO,
    plan: 'FREE',
  },
];

/** Los pasos que corresponden al rol, con las acciones que puede abrir y si su plan alcanza. */
export function pasosDelTutorial({ rol, plan }: { rol: Rol; plan: Plan }) {
  return PASOS.filter((p) => p.roles.includes(rol)).map((p) => ({
    ...p,
    acciones: p.acciones.filter((a) => (a.roles ?? TODOS).includes(rol)),
    bloqueado: !planCumple(plan, p.plan),
  }));
}
