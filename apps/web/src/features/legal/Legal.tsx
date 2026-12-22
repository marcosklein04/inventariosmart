import { ArrowLeft } from 'lucide-react';
import { type ReactNode, useEffect } from 'react';
import { Link } from 'react-router';
import { PiePagina, WHATSAPP } from '@/features/publico/PiePagina';
import { Logo } from '@/ui/Logo';

// ponytail: textos escritos para el servicio tal como funciona hoy; conviene que los revise un
// abogado antes de cobrar los planes pagos.
const ACTUALIZADO = '22 de diciembre de 2026';

function Pagina({ titulo, children }: { titulo: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${titulo} · InventarioSmart`;
    window.scrollTo(0, 0);
  }, [titulo]);
  return (
    <div className="min-h-full flex flex-col">
      <header className="border-b border-line">
        <div className="max-w-3xl mx-auto px-4 md:px-6 h-14 flex items-center justify-between">
          <Link to="/" className="rounded-lg" aria-label="InventarioSmart, ir a la portada">
            <Logo />
          </Link>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-t2 hover:text-t1 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden />
            Volver
          </Link>
        </div>
      </header>
      <main className="flex-1 max-w-3xl w-full mx-auto px-4 md:px-6 py-12">
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">{titulo}</h1>
        <p className="mt-2 text-sm text-t3">Última actualización: {ACTUALIZADO}</p>
        <div className="mt-10 space-y-8 text-t2 leading-relaxed [&_h2]:text-lg [&_h2]:font-bold [&_h2]:text-t1 [&_h2]:mb-3 [&_p+p]:mt-3 [&_ul]:list-disc [&_ul]:pl-5 [&_ul]:space-y-1.5 [&_ul]:mt-3 [&_strong]:text-t1 [&_a]:text-brand-3 [&_a]:font-semibold hover:[&_a]:underline">
          {children}
        </div>
      </main>
      <PiePagina />
    </div>
  );
}

function Contacto() {
  return (
    <a href={WHATSAPP.url} target="_blank" rel="noopener noreferrer">
      WhatsApp {WHATSAPP.texto}
    </a>
  );
}

export function Terminos() {
  return (
    <Pagina titulo="Términos y condiciones">
      <section>
        <h2>1. Quiénes somos</h2>
        <p>
          InventarioSmart es un servicio de SoftStudio. Al crear una cuenta o usar el servicio
          aceptás estos términos. Si no estás de acuerdo, no lo uses. Por cualquier consulta,
          escribinos por <Contacto />.
        </p>
      </section>
      <section>
        <h2>2. Qué es el servicio</h2>
        <p>
          Una herramienta web y móvil para llevar el stock, las ventas, los costos y los proveedores
          de un comercio. Los cálculos que muestra (márgenes, alertas de reposición, inflación,
          sugerencias de órdenes y respuestas del asistente) son <strong>orientativos</strong>: se
          basan en los datos que cargás y no reemplazan el asesoramiento de un contador ni tu propio
          criterio. Las decisiones comerciales son tuyas.
        </p>
      </section>
      <section>
        <h2>3. Tu cuenta</h2>
        <ul>
          <li>La crea una persona mayor de edad con facultades para representar al comercio.</li>
          <li>Los datos que cargás tienen que ser verdaderos y estar al día.</li>
          <li>
            Cuidás el acceso a tu cuenta y sos responsable de lo que hagan los usuarios que invitás
            y de los permisos que les das.
          </li>
          <li>Si sospechás que alguien entró sin permiso, avisanos enseguida.</li>
        </ul>
      </section>
      <section>
        <h2>4. Planes</h2>
        <p>
          El plan Free es gratuito y tiene límites de productos y usuarios. Los planes Pro y Premium
          suman funciones y se pagan por mes con Mercado Pago, con débito automático, al precio
          publicado en la página Plan. La primera vez que contratás un plan pago tenés 14 días de
          prueba sin cargo. Podés cancelar cuando quieras desde la página Plan: no se cobra el mes
          siguiente y lo ya pagado lo seguís usando hasta el fin del período, sin devolución
          proporcional. Si cambiamos un precio, te avisamos con al menos 30 días de anticipación y
          podés dar de baja el plan antes de que rija.
        </p>
      </section>
      <section>
        <h2>5. Tus datos son tuyos</h2>
        <p>
          La información que cargás es de tu comercio. Sólo la usamos para prestarte el servicio,
          como explica la <Link to="/privacidad">política de privacidad</Link>. Podés exportarla a
          Excel cuando quieras.
        </p>
      </section>
      <section>
        <h2>6. Uso permitido</h2>
        <p>No está permitido:</p>
        <ul>
          <li>
            usar el servicio para actividades ilegales o para cargar datos de terceros sin derecho;
          </li>
          <li>intentar acceder a cuentas o datos de otros comercios;</li>
          <li>
            sobrecargar, copiar o descompilar el servicio, o usarlo de forma automatizada abusiva;
          </li>
          <li>revenderlo o cederlo sin nuestro acuerdo por escrito.</li>
        </ul>
      </section>
      <section>
        <h2>7. Integraciones</h2>
        <p>
          Si conectás otros servicios, como Tienda Nube, Mercado Libre o WooCommerce, también rigen
          sus condiciones. La sincronización puede demorar unos minutos o fallar si ese servicio no
          responde: revisá el stock antes de decisiones importantes.
        </p>
      </section>
      <section>
        <h2>8. Disponibilidad</h2>
        <p>
          Trabajamos para que el servicio funcione siempre y hacemos copias de seguridad diarias,
          pero puede haber interrupciones por mantenimiento o fallas. No garantizamos que funcione
          sin cortes ni errores.
        </p>
      </section>
      <section>
        <h2>9. Responsabilidad</h2>
        <p>
          En la medida que la ley lo permite, no respondemos por ganancias perdidas ni por
          decisiones tomadas a partir de los cálculos del servicio. Nada de estos términos limita
          los derechos que te reconoce la Ley 24.240 de Defensa del Consumidor cuando corresponda.
        </p>
      </section>
      <section>
        <h2>10. Baja</h2>
        <p>
          Podés darte de baja cuando quieras escribiéndonos por <Contacto />. Borramos los datos de
          tu comercio dentro de los 30 días siguientes; las copias de seguridad se eliminan solas a
          los 14 días. Podemos suspender una cuenta que no cumpla estos términos, avisándote antes
          salvo que haya un riesgo para el servicio o para otros comercios.
        </p>
      </section>
      <section>
        <h2>11. Cambios</h2>
        <p>
          Si modificamos estos términos, publicamos la versión nueva acá y, si el cambio es
          importante, te avisamos por correo o en la aplicación. Si seguís usando el servicio, la
          aceptás.
        </p>
      </section>
      <section>
        <h2>12. Ley aplicable</h2>
        <p>
          Rigen las leyes de la República Argentina. Ante cualquier conflicto son competentes los
          tribunales ordinarios de la Ciudad Autónoma de Buenos Aires, salvo que la ley de defensa
          del consumidor indique otros.
        </p>
      </section>
    </Pagina>
  );
}

export function Privacidad() {
  return (
    <Pagina titulo="Política de privacidad">
      <section>
        <h2>1. Responsable</h2>
        <p>
          SoftStudio es responsable de los datos personales que se tratan en InventarioSmart.
          Contacto: <Contacto />.
        </p>
      </section>
      <section>
        <h2>2. Qué datos guardamos</h2>
        <ul>
          <li>
            <strong>Tu cuenta:</strong> nombre, correo y el identificador de tu inicio de sesión
            (con correo o con Google).
          </li>
          <li>
            <strong>Tu comercio:</strong> nombre, CUIT y condición frente al IVA, si los cargás.
          </li>
          <li>
            <strong>Tu operación:</strong> productos, precios, costos, stock, ventas, gastos,
            proveedores y sus contactos, órdenes de compra y los correos de los usuarios que
            invitás.
          </li>
          <li>
            <strong>Integraciones:</strong> si conectás una tienda online, el permiso de acceso
            (guardado cifrado) y los pedidos que llegan de ella.
          </li>
          <li>
            <strong>Asistente:</strong> las preguntas que le hacés, en el plan Premium.
          </li>
          <li>
            <strong>Datos técnicos:</strong> dirección IP y registros de acceso, para la seguridad
            del servicio y para limitar el abuso.
          </li>
        </ul>
      </section>
      <section>
        <h2>3. Para qué los usamos</h2>
        <p>
          Para prestarte el servicio: calcular tu stock y tus márgenes, mandarte alertas y reportes
          por correo, enviar las órdenes a tus proveedores cuando lo pedís, darte soporte y proteger
          la plataforma. <strong>No vendemos tus datos, no los usamos para publicidad</strong> y no
          los compartimos con terceros para que te contacten.
        </p>
      </section>
      <section>
        <h2>4. Con quién los compartimos</h2>
        <p>Sólo con los proveedores que necesitamos para que el servicio funcione:</p>
        <ul>
          <li>Google Firebase, para el inicio de sesión.</li>
          <li>Google (Gmail), para enviar los correos.</li>
          <li>Cloudflare, que protege y acelera la conexión al sitio.</li>
          <li>
            Anthropic, sólo cuando usás el asistente: recibe tu pregunta y los datos del comercio
            que hacen falta para responderla.
          </li>
          <li>Tienda Nube, Mercado Libre o tu tienda WooCommerce, sólo si los conectás.</li>
        </ul>
        <p>
          Algunos de ellos procesan datos fuera de la Argentina. Los elegimos porque aplican medidas
          de seguridad adecuadas. También podemos entregar datos si una autoridad competente lo
          ordena.
        </p>
      </section>
      <section>
        <h2>5. Cómo los protegemos</h2>
        <p>
          La conexión va cifrada (HTTPS), los datos de cada comercio están separados en la base de
          datos para que ningún otro comercio pueda verlos, los permisos de integraciones se guardan
          cifrados y hacemos copias de seguridad diarias.
        </p>
      </section>
      <section>
        <h2>6. Cuánto tiempo los guardamos</h2>
        <p>
          Mientras tu cuenta esté activa. Si pedís la baja, los borramos dentro de los 30 días; las
          copias de seguridad se eliminan solas a los 14 días.
        </p>
      </section>
      <section>
        <h2>7. Datos de terceros que cargás</h2>
        <p>
          Si cargás datos de otras personas, como los contactos de tus proveedores, sos responsable
          de tener derecho a hacerlo. Nosotros los tratamos sólo por cuenta tuya, para prestarte el
          servicio.
        </p>
      </section>
      <section>
        <h2>8. Lo que se guarda en tu navegador</h2>
        <p>
          No usamos cookies de publicidad ni de seguimiento. El navegador guarda tu sesión de
          Firebase y algunas preferencias, como el tema claro u oscuro.
        </p>
      </section>
      <section>
        <h2>9. Tus derechos</h2>
        <p>
          Podés pedir acceso, rectificación, actualización o supresión de tus datos escribiéndonos
          por <Contacto />, sin costo. El acceso es gratuito cada seis meses, salvo que acredites un
          interés legítimo para pedirlo antes (Ley 25.326, art. 14).
        </p>
        <p>
          La AGENCIA DE ACCESO A LA INFORMACIÓN PÚBLICA, en su carácter de Órgano de Control de la
          Ley N° 25.326, tiene la atribución de atender las denuncias y reclamos que interpongan
          quienes resulten afectados en sus derechos por incumplimiento de las normas vigentes en
          materia de protección de datos personales.
        </p>
      </section>
      <section>
        <h2>10. Menores</h2>
        <p>El servicio está pensado para comercios y no está dirigido a menores de 18 años.</p>
      </section>
      <section>
        <h2>11. Cambios</h2>
        <p>
          Si cambiamos esta política, publicamos la versión nueva acá y, si el cambio es importante,
          te avisamos por correo o en la aplicación.
        </p>
      </section>
    </Pagina>
  );
}
