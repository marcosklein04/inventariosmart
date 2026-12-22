import { Globe, MessageCircle, Music2 } from 'lucide-react';
import { Link } from 'react-router';
import { SECCIONES } from '@/features/landing/NavSecciones';
import { Logo } from '@/ui/Logo';

export const WHATSAPP = { texto: '11 4185-0207', url: 'https://wa.me/5491141850207' };
const INSTAGRAM = 'https://www.instagram.com/softstudioo_/';
const TIKTOK = 'https://www.tiktok.com/@soft_studioo';
const SOFTSTUDIO = 'https://softstudio.com.ar';

const ENLACE = 'text-t2 hover:text-t1 transition-colors';
const EXTERNO = { target: '_blank', rel: 'noopener noreferrer' } as const;

/** lucide ya no trae logos de marcas: el de Instagram, dibujado con formas simples. */
function IconoInstagram({ className }: { className: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden
    >
      <rect x="3" y="3" width="18" height="18" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="17.5" cy="6.5" r="0.6" fill="currentColor" />
    </svg>
  );
}

function Columna({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <nav aria-label={titulo}>
      <h2 className="text-xs font-semibold uppercase tracking-wider text-t3">{titulo}</h2>
      <ul className="mt-4 space-y-2.5 text-sm">{children}</ul>
    </nav>
  );
}

/** Pie de la portada y de las páginas legales. */
export function PiePagina() {
  const redes = [
    { nombre: 'Instagram', url: INSTAGRAM, Icono: IconoInstagram },
    { nombre: 'TikTok', url: TIKTOK, Icono: Music2 },
    { nombre: 'WhatsApp', url: WHATSAPP.url, Icono: MessageCircle },
    { nombre: 'SoftStudio', url: SOFTSTUDIO, Icono: Globe },
  ];
  return (
    <footer className="border-t border-line">
      <div className="max-w-6xl mx-auto px-4 md:px-6 pt-14 pb-8">
        <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-[1.6fr_1fr_1fr_1fr_1.2fr]">
          <div className="max-w-xs">
            <Logo />
            <p className="mt-4 text-sm text-t2">
              Stock, márgenes y reposición para comercios argentinos, en un solo lugar.
            </p>
            <ul className="mt-5 flex gap-2">
              {redes.map(({ nombre, url, Icono }) => (
                <li key={nombre}>
                  <a
                    href={url}
                    {...EXTERNO}
                    aria-label={nombre}
                    className="grid place-items-center w-9 h-9 rounded-lg border border-line text-t2 hover:text-t1 hover:bg-fill transition-colors"
                  >
                    <Icono className="w-4 h-4" />
                  </a>
                </li>
              ))}
            </ul>
          </div>
          <Columna titulo="Producto">
            {SECCIONES.map((s) => (
              <li key={s.id}>
                <a href={`/#${s.id}`} className={ENLACE}>
                  {s.texto}
                </a>
              </li>
            ))}
          </Columna>
          <Columna titulo="Cuenta">
            <li>
              <Link to="/registro" className={ENLACE}>
                Crear cuenta gratis
              </Link>
            </li>
            <li>
              <Link to="/login" className={ENLACE}>
                Ingresar
              </Link>
            </li>
          </Columna>
          <Columna titulo="Legal">
            <li>
              <Link to="/terminos" className={ENLACE}>
                Términos y condiciones
              </Link>
            </li>
            <li>
              <Link to="/privacidad" className={ENLACE}>
                Política de privacidad
              </Link>
            </li>
          </Columna>
          <Columna titulo="Contacto">
            <li>
              <a href={WHATSAPP.url} {...EXTERNO} className={ENLACE}>
                WhatsApp {WHATSAPP.texto}
              </a>
            </li>
            <li>
              <a href={INSTAGRAM} {...EXTERNO} className={ENLACE}>
                Instagram @softstudioo_
              </a>
            </li>
            <li>
              <a href={TIKTOK} {...EXTERNO} className={ENLACE}>
                TikTok @soft_studioo
              </a>
            </li>
            <li>
              <a href={SOFTSTUDIO} {...EXTERNO} className={ENLACE}>
                softstudio.com.ar
              </a>
            </li>
          </Columna>
        </div>
        <div className="mt-12 pt-6 border-t border-line flex flex-wrap items-center justify-between gap-3 text-xs text-t3">
          <span>© {new Date().getFullYear()} InventarioSmart. Hecho en Argentina.</span>
          <span>
            Un producto de{' '}
            <a href={SOFTSTUDIO} {...EXTERNO} className={ENLACE}>
              SoftStudio
            </a>
          </span>
        </div>
      </div>
    </footer>
  );
}
