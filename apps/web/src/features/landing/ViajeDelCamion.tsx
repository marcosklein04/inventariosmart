import { BellRing, type LucideIcon, MessageCircle } from 'lucide-react';
import {
  type MotionValue,
  m,
  useMotionValueEvent,
  useReducedMotion,
  useScroll,
  useSpring,
  useTransform,
} from 'motion/react';
import { type ReactNode, useEffect, useRef } from 'react';

export interface Paso {
  Icono: LucideIcon;
  titulo: string;
  texto: string;
}

// Toma aérea real (generada para la portada): el camión cruza el barrio y estaciona en el depósito.
const VIDEO = '/video/camion.mp4';
const POSTER = '/video/camion.jpg';

const TRAMOS: [number, number][] = [
  [0.05, 0.3],
  [0.3, 0.53],
  [0.53, 0.76],
  [0.76, 1.01],
];

function Leyenda({ paso, i, p }: { paso: Paso; i: number; p: MotionValue<number> }) {
  const [a, d] = TRAMOS[i]!;
  const opacity = useTransform(p, [a, a + 0.03, d - 0.04, d], [0, 1, 1, i === 3 ? 1 : 0]);
  const y = useTransform(p, [a, a + 0.03], [16, 0]);
  return (
    <m.li style={{ opacity, y }} className="absolute inset-x-0 top-0">
      <Texto paso={paso} i={i} claro />
    </m.li>
  );
}

function Texto({ paso, i, claro = false }: { paso: Paso; i: number; claro?: boolean }) {
  return (
    <div className="flex gap-5 items-start">
      <span
        className={`font-serif text-6xl sm:text-7xl leading-[0.8] tabular-nums ${claro ? 'text-[#e0a54a]' : 'text-brand-3'}`}
      >
        {i + 1}
      </span>
      <div>
        <h3 className="text-xl sm:text-2xl font-extrabold tracking-tight">{paso.titulo}</h3>
        <p
          className={`mt-1.5 max-w-md text-sm sm:text-base ${claro ? 'text-white/75' : 'text-t2'}`}
        >
          {paso.texto}
        </p>
      </div>
    </div>
  );
}

/** Cuatro rayitas que se llenan con el avance, como los capítulos de un video. */
function Capitulo({ i, p }: { i: number; p: MotionValue<number> }) {
  const [a, d] = TRAMOS[i]!;
  const scaleX = useTransform(p, [a, d - 0.01], [0, 1]);
  return (
    <span className="h-[3px] flex-1 rounded-full bg-white/25 overflow-hidden">
      <m.span style={{ scaleX }} className="block h-full bg-[#e0a54a] origin-left" />
    </span>
  );
}

function Globo({
  p,
  desde,
  hasta,
  Icono,
  texto,
}: {
  p: MotionValue<number>;
  desde: number;
  hasta: number;
  Icono: LucideIcon;
  texto: string;
}) {
  const opacity = useTransform(p, [desde, desde + 0.03, hasta - 0.03, hasta], [0, 1, 1, 0]);
  const y = useTransform(p, [desde, desde + 0.03], [12, 0]);
  return (
    <m.div
      style={{ opacity, y }}
      className="absolute left-1/2 top-[30%] md:left-[62%] -translate-x-1/2 whitespace-nowrap rounded-full bg-[#1f1a14]/90 text-[#f3ece1] px-4 py-2 text-sm font-bold shadow-3 flex items-center gap-2"
    >
      <Icono className="w-4 h-4 text-[#e0a54a]" aria-hidden />
      {texto}
    </m.div>
  );
}

/**
 * Portada con una toma aérea real que avanza con el scroll: bajás y el camión cruza el barrio y
 * estaciona en el andén del depósito; subís y vuelve. Con "reducir movimiento" queda la foto quieta
 * y los pasos en lista.
 */
export function ViajeDelCamion({ intro, pasos }: { intro: ReactNode; pasos: Paso[] }) {
  const reducido = useReducedMotion() ?? false;
  const ref = useRef<HTMLElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end end'] });
  // Un resorte suave: el video no salta de golpe con la ruedita del mouse.
  const p = useSpring(scrollYProgress, { stiffness: 140, damping: 30, restDelta: 0.0005 });
  useMotionValueEvent(p, 'change', (v) => {
    const el = video.current;
    if (el && el.duration) el.currentTime = Math.min(v, 0.999) * el.duration;
  });
  useEffect(() => {
    const el = video.current;
    if (!el) return;
    // Safari en iPhone no muestra cuadros de un video que nunca arrancó: lo arranca y lo frena.
    // En jsdom (tests) play() no devuelve una promesa.
    void Promise.resolve(el.play())
      .then(() => {
        el.pause();
        el.currentTime = Math.min(p.get(), 0.999) * (el.duration || 0);
      })
      .catch(() => {});
  }, [p]);
  const introOpacity = useTransform(p, [0, 0.05], [1, 0]);
  const introClics = useTransform(p, (v) => (v < 0.05 ? 'auto' : 'none'));
  const pasosOpacity = useTransform(p, [0.04, 0.07], [0, 1]);

  const titulo = (claro: boolean) => (
    <div className="mb-5">
      <h2
        className={`text-xs font-semibold uppercase tracking-[0.25em] ${claro ? 'text-white/70' : 'text-t3'}`}
      >
        Cómo funciona
      </h2>
      <p className={`text-sm ${claro ? 'text-white/60' : 'text-t2'}`}>
        Cuatro pasos y el primer día ya tenés el panel.
      </p>
    </div>
  );

  if (reducido) {
    // Sin movimiento: la foto quieta con el título encima (el texto es claro, va sobre la foto).
    return (
      <section id="como" className="scroll-mt-14">
        <div className="relative isolate overflow-hidden">
          <img
            src={POSTER}
            alt=""
            aria-hidden
            className="absolute inset-0 -z-10 w-full h-full object-cover"
          />
          <div
            aria-hidden
            className="absolute inset-0 -z-10 bg-[linear-gradient(90deg,rgba(12,10,8,0.82),rgba(12,10,8,0.4))]"
          />
          <div className="max-w-6xl mx-auto px-4 md:px-6 py-24 sm:py-32 max-w-2xl text-white">
            {intro}
          </div>
        </div>
        <div className="max-w-6xl mx-auto px-4 md:px-6 py-16 space-y-8">
          {titulo(false)}
          <ol className="grid gap-8 md:grid-cols-2">
            {pasos.map((paso, i) => (
              <li key={paso.titulo}>
                <Texto paso={paso} i={i} />
              </li>
            ))}
          </ol>
        </div>
      </section>
    );
  }

  return (
    <section id="como" ref={ref} className="h-[380vh] scroll-mt-14">
      <div className="sticky top-14 h-[calc(100svh-3.5rem)] overflow-hidden bg-[#2b2a26]">
        <video
          ref={video}
          src={VIDEO}
          poster={POSTER}
          muted
          playsInline
          preload="auto"
          aria-hidden
          className="absolute inset-0 w-full h-full object-cover"
        />
        <div
          aria-hidden
          className="absolute inset-0 pointer-events-none"
          style={{
            background:
              'linear-gradient(90deg, rgba(12,10,8,0.82) 0%, rgba(12,10,8,0.45) 42%, transparent 68%), linear-gradient(0deg, rgba(12,10,8,0.6) 0%, transparent 35%)',
          }}
        />
        <Globo p={p} desde={0.55} hasta={0.76} Icono={BellRing} texto="Quedan 9 días de stock" />
        <Globo p={p} desde={0.88} hasta={1.01} Icono={MessageCircle} texto="Orden enviada" />
        <div className="relative h-full max-w-6xl mx-auto px-4 md:px-6 text-white">
          <m.div
            style={{ opacity: introOpacity, pointerEvents: introClics }}
            className="absolute inset-x-4 md:inset-x-6 top-1/2 -translate-y-1/2 max-w-2xl"
          >
            {intro}
            <p className="mt-10 text-xs uppercase tracking-[0.25em] text-white/60">
              Bajá y seguí el envío ↓
            </p>
          </m.div>
          <m.div
            style={{ opacity: pasosOpacity }}
            className="pointer-events-none absolute inset-x-4 md:inset-x-6 bottom-8 sm:bottom-14 max-w-xl"
          >
            {titulo(true)}
            <ol className="relative h-32 sm:h-28">
              {pasos.map((paso, i) => (
                <Leyenda key={paso.titulo} paso={paso} i={i} p={p} />
              ))}
            </ol>
            <div className="mt-6 flex gap-2" aria-hidden>
              {pasos.map((paso, i) => (
                <Capitulo key={paso.titulo} i={i} p={p} />
              ))}
            </div>
          </m.div>
        </div>
      </div>
    </section>
  );
}
