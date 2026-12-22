import { ArrowLeftRight, Check, X } from 'lucide-react';
import { Escalonado, Item, Revelar } from '@/features/publico/Revelar';

// Sección "Antes y después" de la portada (landing-comparison): la planilla contra
// InventarioSmart, con una animación propia en el centro. Sólo funcionalidades que existen.

export const CON_PLANILLA = [
  'Te enterás de que falta un producto cuando el cliente ya lo pidió.',
  'Calculás el margen a mano y nunca sabés si el costo está al día.',
  'Los precios quedan atrás de la inflación sin que lo notes.',
  'Pedís a ojo y el pedido sale por WhatsApp sin registro.',
  'Cada lista de precios del proveedor es otra planilla.',
];

export const CON_INVENTARIOSMART = [
  'Alertas que avisan antes del quiebre, según lo que vendés y lo que tarda cada proveedor.',
  'Margen bruto y neto de cada producto con el último costo del proveedor, sin IVA.',
  'Tus precios frente al IPC del INDEC, con el precio sugerido para no atrasarte.',
  'Órdenes armadas con lo que hace falta, listas para mandar por correo o WhatsApp.',
  'Listas importadas desde Excel y el proveedor que más conviene para cada insumo.',
];

/** Alturas de las barras de stock (de 150 hacia arriba en el viewBox). */
const BARRAS = [70, 60, 52, 44];

/**
 * El ciclo del producto en un vistazo (design D3): el stock baja, la alerta avisa, sale la orden
 * y el stock se repone. Decorativa: el contenido está en las listas. Con "reducir movimiento"
 * queda quieta en un cuadro que igual se entiende.
 */
function AnimacionReposicion() {
  return (
    <svg viewBox="0 0 200 200" className="w-[78%] h-auto" aria-hidden="true" fill="none">
      {/* Base y umbral de reposición */}
      <line
        x1="26"
        y1="150"
        x2="130"
        y2="150"
        stroke="currentColor"
        strokeOpacity="0.3"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <line
        x1="26"
        y1="122"
        x2="130"
        y2="122"
        stroke="var(--color-acento-inverso)"
        strokeWidth="2"
        strokeDasharray="4 5"
        strokeLinecap="round"
      />
      {BARRAS.map((h, i) => (
        <rect
          key={h}
          className="anim-stock"
          style={{ animationDelay: `${i * 0.15}s` }}
          x={34 + i * 24}
          y={150 - h}
          width="16"
          height={h}
          rx="4"
          fill="currentColor"
          fillOpacity={0.9 - i * 0.15}
        />
      ))}

      {/* La alerta */}
      <g className="anim-campana">
        <path
          d="M150 44a14 14 0 0 1 14 14v10l5 7h-38l5-7V58a14 14 0 0 1 14-14Z"
          fill="var(--color-acento-inverso)"
        />
        <path
          d="M144 79a6 6 0 0 0 12 0"
          stroke="var(--color-acento-inverso)"
          strokeWidth="3"
          strokeLinecap="round"
        />
      </g>

      {/* La orden de compra */}
      <g className="anim-orden">
        <rect
          x="128"
          y="100"
          width="46"
          height="56"
          rx="7"
          fill="var(--color-acento-inverso)"
          fillOpacity="0.16"
          stroke="var(--color-acento-inverso)"
          strokeWidth="2.5"
        />
        <line
          x1="137"
          y1="116"
          x2="165"
          y2="116"
          stroke="currentColor"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <line
          x1="137"
          y1="128"
          x2="158"
          y2="128"
          stroke="currentColor"
          strokeOpacity="0.6"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <line
          x1="137"
          y1="140"
          x2="161"
          y2="140"
          stroke="currentColor"
          strokeOpacity="0.6"
          strokeWidth="3"
          strokeLinecap="round"
        />
      </g>
    </svg>
  );
}

function Lista({
  titulo,
  items,
  positiva,
}: {
  titulo: string;
  items: string[];
  positiva: boolean;
}) {
  const Icono = positiva ? Check : X;
  return (
    <div>
      <h3
        className={`text-xs font-semibold uppercase tracking-[0.25em] pb-3 border-b ${
          positiva ? 'text-brand-3 border-brand/40' : 'text-t3 border-line-2'
        }`}
      >
        {titulo}
      </h3>
      <Escalonado como="ul" className="flex flex-col">
        {items.map((texto) => (
          <Item
            como="li"
            desde={positiva ? 'derecha' : 'izquierda'}
            key={texto}
            className="py-4 border-b border-line flex gap-3 items-start"
          >
            <Icono
              className={`w-[18px] h-[18px] shrink-0 mt-0.5 ${positiva ? 'text-ok' : 'text-crit/70'}`}
              aria-hidden
            />
            <span className={`text-sm leading-snug ${positiva ? 'text-t1' : 'text-t3'}`}>
              {texto}
            </span>
          </Item>
        ))}
      </Escalonado>
    </div>
  );
}

/** "Antes y después" (landing-comparison, design D2): la planilla contra InventarioSmart. */
export function FrenteAFrente() {
  return (
    <section
      id="diferencia"
      aria-labelledby="diferencia-titulo"
      className="max-w-6xl mx-auto px-4 md:px-6 py-20 sm:py-28 flex flex-col gap-14 scroll-mt-14"
    >
      <Revelar className="max-w-2xl">
        <p className="text-xs font-semibold uppercase tracking-[0.25em] text-brand-3 flex items-center gap-2">
          <ArrowLeftRight className="w-4 h-4" aria-hidden />
          Antes y después
        </p>
        <h2
          id="diferencia-titulo"
          className="mt-3 font-extrabold tracking-tight text-[clamp(30px,4.2vw,52px)] leading-[1.08] m-0"
        >
          Dejá de apagar incendios.
          <br />
          <span className="text-t3">Manejá tu comercio con datos.</span>
        </h2>
      </Revelar>

      <div className="w-full flex flex-col gap-10 lg:grid lg:grid-cols-[1fr_auto_1fr] lg:gap-12 lg:items-center">
        <Lista titulo="Con la planilla" items={CON_PLANILLA} positiva={false} />
        <Revelar
          desde="escala"
          className="order-first lg:order-none self-center flex justify-center"
        >
          <div className="rounded-3xl card-inversa shadow-3 size-[clamp(200px,20vw,280px)] grid place-items-center">
            <AnimacionReposicion />
          </div>
        </Revelar>
        <Lista titulo="Con InventarioSmart" items={CON_INVENTARIOSMART} positiva />
      </div>
    </section>
  );
}
