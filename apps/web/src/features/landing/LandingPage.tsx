import { tarjetasDePlanes } from '@/lib/plan-formato';
import { LIMITES_PLAN, type Plan } from '@inventariosmart/shared';
import {
  ArrowRight,
  BellRing,
  Check,
  FileSpreadsheet,
  type LucideIcon,
  MessageCircle,
  Package,
  ShoppingCart,
  Smartphone,
  TrendingUp,
  Truck,
} from 'lucide-react';
import { useMotionValueEvent, useScroll } from 'motion/react';
import { useState } from 'react';
import { Link } from 'react-router';
import { Animado } from '@/features/publico/Animado';
import { Escalonado, Item, Revelar } from '@/features/publico/Revelar';
import { TextoQueSeArma } from '@/features/publico/TextoQueSeArma';
import { Logo } from '@/ui/Logo';
import { FrenteAFrente } from './FrenteAFrente';
import { MarquesinaRubros } from './MarquesinaRubros';
import { NavSecciones, SECCIONES } from './NavSecciones';
import { ViajeDelCamion } from './ViajeDelCamion';
import { HechoParaArgentina } from './HechoParaArgentina';

interface Servicio {
  Icono: LucideIcon;
  titulo: string;
  texto: string;
}

const SERVICIOS: Servicio[] = [
  {
    Icono: Package,
    titulo: 'Inventario y movimientos',
    texto:
      'Catálogo con precios, costos y stock. Cada venta, ingreso o ajuste queda en un historial que no se borra.',
  },
  {
    Icono: TrendingUp,
    titulo: 'Rentabilidad real',
    texto:
      'Margen bruto y neto por producto, netos de IVA y con tus gastos prorrateados. Sabés qué te deja plata.',
  },
  {
    Icono: BellRing,
    titulo: 'Alertas predictivas',
    texto:
      'Con tu velocidad de venta y el plazo de cada proveedor, te avisa antes de que un producto se agote.',
  },
  {
    Icono: ShoppingCart,
    titulo: 'Órdenes en modo copiloto',
    texto:
      'El sistema arma el pedido al proveedor más conveniente y redacta el correo. Vos revisás y confirmás con un clic.',
  },
  {
    Icono: Truck,
    titulo: 'Proveedores y listas de precios',
    texto:
      'Importá las listas que te mandan y los costos se actualizan solos; el historial queda guardado.',
  },
  {
    Icono: Smartphone,
    titulo: 'App para el mostrador',
    texto:
      'Registrá la venta desde el celular con Android; el panel y las alertas se actualizan al instante.',
  },
];

const PASOS = [
  {
    Icono: FileSpreadsheet,
    titulo: 'Importá tu planilla',
    texto: 'Subí el Excel que ya usás: productos, precios y stock quedan cargados en minutos.',
  },
  {
    Icono: Smartphone,
    titulo: 'Registrá lo que vendés',
    texto: 'Desde la web o el celular. Sin tickets ni cuadernos: el stock baja solo.',
  },
  {
    Icono: BellRing,
    titulo: 'Te avisa antes de que falte',
    texto:
      'Con tu velocidad de venta y el plazo del proveedor, la alerta llega antes del faltante.',
  },
  {
    Icono: MessageCircle,
    titulo: 'Mandá la orden por WhatsApp',
    texto: 'La orden sale redactada al proveedor más conveniente; vos la confirmás y la enviás.',
  },
];

/** Lo propio de la portada; qué incluye cada plan sale del catálogo compartido (HU-14). */
const PORTADA: Record<Plan, { precio: string; boton: string; destacado: boolean }> = {
  FREE: { precio: 'Gratis', boton: 'Empezar con Free', destacado: false },
  PRO: { precio: 'Pago mensual', boton: 'Elegir Pro', destacado: true },
  PREMIUM: { precio: 'Pago mensual', boton: 'Elegir Premium', destacado: false },
};

const PLANES = tarjetasDePlanes().map((t) => ({
  nombre: t.nombre,
  clave: t.plan,
  detalle: t.detalle,
  incluye: t.incluye,
  ...PORTADA[t.plan],
}));

/** Cabecera que se compacta al bajar (landing-motion D3). */
function Cabecera() {
  const { scrollY } = useScroll();
  const [compacta, setCompacta] = useState(false);
  useMotionValueEvent(scrollY, 'change', (y) => setCompacta(y > 24));
  return (
    <header
      className={`sticky top-0 z-20 border-b transition-[background-color,box-shadow,border-color] duration-300 ${
        compacta
          ? 'border-line bg-bg-2/90 backdrop-blur-md shadow-1'
          : 'border-transparent bg-bg-2/50 backdrop-blur'
      }`}
    >
      <div className="max-w-6xl mx-auto px-4 md:px-6 h-14 flex items-center gap-3">
        <Link to="/" className="rounded-lg shrink-0" aria-label="InventarioSmart">
          <span className="sm:hidden">
            <Logo conTexto={false} />
          </span>
          <span className="hidden sm:inline">
            <Logo />
          </span>
        </Link>
        <NavSecciones />
        <div className="ml-auto flex items-center gap-2">
          <Link
            to="/login"
            className="px-2 sm:px-3 py-2 rounded-lg text-sm font-semibold text-t2 hover:text-t1 transition-colors whitespace-nowrap"
          >
            Ingresar
          </Link>
          <Link
            to="/registro"
            className="btn btn-primary whitespace-nowrap !py-2 !px-3 sm:!px-4 !min-h-0 text-[13px] sm:text-sm"
          >
            Empezar gratis
          </Link>
        </div>
      </div>
    </header>
  );
}

function Encabezado({
  antetitulo,
  titulo,
  texto,
}: {
  antetitulo: string;
  titulo: string;
  texto: string;
}) {
  return (
    <Revelar className="max-w-2xl">
      <p className="text-xs font-semibold uppercase tracking-[0.25em] text-brand-3">{antetitulo}</p>
      <h2 className="mt-3 text-3xl sm:text-4xl font-extrabold tracking-tight leading-[1.1]">
        {titulo}
      </h2>
      <p className="text-t2 mt-3">{texto}</p>
    </Revelar>
  );
}

/** Foto real (cuadro de la toma aérea), decorativa. */
function Foto({ src, className = '' }: { src: string; className?: string }) {
  return (
    <img
      src={src}
      alt=""
      aria-hidden
      loading="lazy"
      decoding="async"
      className={`w-full h-full object-cover ${className}`}
    />
  );
}

/** Portada pública en `/` para visitantes sin sesión (design D8), animada (landing-motion D3). */
export function LandingPage() {
  return (
    <Animado>
      <div className="min-h-full flex flex-col">
        <Cabecera />

        <main className="flex-1">
          <ViajeDelCamion
            pasos={PASOS}
            intro={
              <div className="space-y-6">
                <TextoQueSeArma
                  subrayado={1}
                  className="text-5xl sm:text-6xl font-extrabold tracking-tight leading-[1.02] text-white"
                  partes={[
                    { texto: 'Tu stock y tus' },
                    {
                      texto: 'números reales',
                      className: 'acento-serif text-[1.1em] text-[#e0a54a]',
                    },
                    { texto: ', en un solo lugar.' },
                  ]}
                />
                <Escalonado alMontar inicio={0.55} paso={0.12} className="space-y-7">
                  <Item>
                    <p className="text-white/80 text-lg max-w-xl">
                      Inventario, rentabilidad y reposición para el comercio que hoy lleva todo en
                      una planilla. Sabé qué te deja plata y qué se te va a acabar, antes de que
                      pase.
                    </p>
                  </Item>
                  <Item className="flex flex-wrap items-center gap-3">
                    <Link to="/registro" className="btn btn-primary">
                      Empezar gratis
                      <ArrowRight className="w-4 h-4" aria-hidden />
                    </Link>
                    <span className="text-xs text-white/60">
                      Sin tarjeta · Free hasta {LIMITES_PLAN.FREE.productos} productos
                    </span>
                  </Item>
                </Escalonado>
              </div>
            }
          />

          <MarquesinaRubros />

          <FrenteAFrente />

          <section
            id="servicios"
            className="max-w-6xl mx-auto px-4 md:px-6 py-20 sm:py-28 scroll-mt-14"
          >
            <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-end">
              <Encabezado
                antetitulo="Qué hace por tu comercio"
                titulo="Todo lo que pasa entre el depósito y el mostrador."
                texto="Seis piezas que trabajan juntas: lo que cargás en una, lo aprovechan las demás."
              />
              <Revelar className="aspect-[16/10] rounded-2xl overflow-hidden shadow-2">
                <Foto src="/fotos/deposito.jpg" />
              </Revelar>
            </div>
            <Escalonado className="mt-14 grid sm:grid-cols-2 lg:grid-cols-3 border-t border-line">
              {SERVICIOS.map((s, i) => (
                <Item
                  como="article"
                  key={s.titulo}
                  className="py-7 sm:pr-8 border-b border-line flex gap-4"
                >
                  <span className="font-serif text-2xl text-t3 leading-none tabular-nums w-6 shrink-0">
                    {i + 1}
                  </span>
                  <div>
                    <h3 className="font-bold flex items-center gap-2">
                      <s.Icono className="w-4 h-4 text-brand-3" aria-hidden />
                      {s.titulo}
                    </h3>
                    <p className="text-sm text-t2 mt-1.5 leading-relaxed">{s.texto}</p>
                  </div>
                </Item>
              ))}
            </Escalonado>
          </section>

          <HechoParaArgentina />

          <section
            id="planes"
            className="max-w-6xl mx-auto px-4 md:px-6 py-20 sm:py-28 scroll-mt-14"
          >
            <Encabezado
              antetitulo="Planes"
              titulo="Empezá gratis. Crecé cuando lo necesites."
              texto="Pasá a Pro cuando quieras alertas y órdenes. Cambiás de plan desde la app, sin llamar a nadie."
            />
            <Escalonado className="mt-12 grid gap-4 md:grid-cols-3 md:items-stretch">
              {PLANES.map((p) => (
                <Item
                  como="article"
                  key={p.nombre}
                  className={`relative rounded-2xl p-7 flex flex-col ${
                    p.destacado ? 'card-inversa shadow-3' : 'border border-line-2'
                  }`}
                >
                  {p.destacado && (
                    <span className="absolute -top-3 left-7 rounded-full bg-brand text-on-brand px-3 py-1 text-[11px] font-bold uppercase tracking-[0.15em]">
                      Recomendado
                    </span>
                  )}
                  <div className="flex items-baseline justify-between gap-3">
                    <h3 className="font-extrabold text-xl">{p.nombre}</h3>
                    <span
                      className={`text-xs font-semibold ${p.destacado ? 'opacity-70' : 'text-t3'}`}
                    >
                      {p.precio}
                    </span>
                  </div>
                  <p className={`text-sm mt-1 ${p.destacado ? 'opacity-75' : 'text-t2'}`}>
                    {p.detalle}
                  </p>
                  <ul className="mt-6 space-y-2.5 text-sm flex-1">
                    {p.incluye.map((x) => (
                      <li key={x} className="flex items-start gap-2">
                        <Check
                          className={`w-4 h-4 shrink-0 mt-0.5 ${p.destacado ? 'text-acento-inverso' : 'text-ok'}`}
                          aria-hidden
                        />
                        {x}
                      </li>
                    ))}
                  </ul>
                  <Link
                    to={`/registro?plan=${p.clave}`}
                    className={`btn mt-7 ${p.destacado ? 'btn-primary' : 'btn-ghost'}`}
                  >
                    {p.boton}
                  </Link>
                </Item>
              ))}
            </Escalonado>
          </section>

          <section className="relative isolate overflow-hidden">
            <Foto src="/fotos/estacionado.jpg" className="absolute inset-0 -z-10" />
            <div
              aria-hidden
              className="absolute inset-0 -z-10 bg-[linear-gradient(90deg,rgba(12,10,8,0.85),rgba(12,10,8,0.35))]"
            />
            <Revelar className="max-w-6xl mx-auto px-4 md:px-6 py-24 sm:py-32 text-white">
              <h2 className="text-4xl sm:text-5xl font-extrabold tracking-tight leading-[1.05] max-w-2xl">
                Que el próximo pedido llegue{' '}
                <span className="acento-serif text-[1.1em] text-[#e0a54a]">antes</span> de que
                falte.
              </h2>
              <p className="mt-4 text-white/75 max-w-lg">
                Cargá tu planilla hoy y mañana ya sabés qué reponer, a quién pedírselo y cuánto te
                deja.
              </p>
              <Link to="/registro" className="btn btn-primary mt-8">
                Empezar gratis
                <ArrowRight className="w-4 h-4" aria-hidden />
              </Link>
            </Revelar>
          </section>
        </main>

        <footer className="border-t border-line">
          <div className="max-w-6xl mx-auto px-4 md:px-6 pt-14 pb-8">
            <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr]">
              <div className="max-w-xs">
                <Logo />
                <p className="mt-4 text-sm text-t2">
                  Stock, márgenes y reposición para comercios argentinos, en un solo lugar.
                </p>
              </div>
              <nav aria-label="Producto">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-t3">Producto</h2>
                <ul className="mt-4 space-y-2.5 text-sm">
                  {SECCIONES.map((s) => (
                    <li key={s.id}>
                      <a href={`#${s.id}`} className="text-t2 hover:text-t1 transition-colors">
                        {s.texto}
                      </a>
                    </li>
                  ))}
                </ul>
              </nav>
              <nav aria-label="Cuenta">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-t3">Cuenta</h2>
                <ul className="mt-4 space-y-2.5 text-sm">
                  <li>
                    <Link to="/registro" className="text-t2 hover:text-t1 transition-colors">
                      Crear cuenta gratis
                    </Link>
                  </li>
                  <li>
                    <Link to="/login" className="text-t2 hover:text-t1 transition-colors">
                      Ingresar
                    </Link>
                  </li>
                </ul>
              </nav>
            </div>
            <div className="mt-12 pt-6 border-t border-line flex flex-wrap items-center justify-between gap-3 text-xs text-t3">
              <span>© {new Date().getFullYear()} InventarioSmart. Hecho en Argentina.</span>
              <span>Un producto de SoftStudio</span>
            </div>
          </div>
        </footer>
      </div>
    </Animado>
  );
}
