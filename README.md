# InventarioSmart

Plataforma SaaS de gestión de inventario e inteligencia financiera para PyMEs.
Trabajo final de carrera — Analista de Sistemas, Escuela Da Vinci. Franco Gaggero.

| Componente | Tecnología                                            | Carpeta               |
| ---------- | ----------------------------------------------------- | --------------------- |
| API        | NestJS 11 · Prisma 7 · PostgreSQL 18 · Firebase Admin | `apps/api`            |
| Web        | React 19 · Vite · Tailwind v4 · TanStack Query        | `apps/web`            |
| Mobile     | Flutter 3.47 (Android) · Riverpod · dio · go_router   | `apps/mobile`         |
| Compartido | Esquemas zod, roles, planes, errores                  | `packages/shared`     |
| Cliente    | Tipos y cliente generados desde `docs/openapi.json`   | `packages/api-client` |

## Arranque local en cinco comandos

Requisitos: Node 22, pnpm 12 (`npm i -g pnpm`), acceso a la rama `dev` de Neon (no hace falta PostgreSQL local), Flutter 3.47 (sólo para mobile).

```bash
pnpm install
cp apps/api/.env.example apps/api/.env && cp apps/web/.env.example apps/web/.env   # completar valores
pnpm --filter @inventariosmart/shared build && pnpm openapi
pnpm --filter @inventariosmart/api prisma:deploy
pnpm dev
```

- API: http://localhost:3000/api/v1 · Swagger: http://localhost:3000/docs
  Rutas de HU-11: `GET /me`, `POST /me/onboarding`, `GET/PATCH /comercio`, `GET/POST /users`, `PATCH /users/:id`.
  Rutas de HU-01: `GET/POST /products`, `GET/PATCH/DELETE /products/:id` (búsqueda `q`, filtro `estado`, `activo`).
  Rutas de HU-10: `GET/POST /movements`, `GET /movements/:id`, `POST /movements/:id/anular` (filtros `productoId`, `tipo`, `desde`, `hasta`).
  `POST /movements` acepta la cabecera `Idempotency-Key`: repetir la clave devuelve 200 con el movimiento ya registrado.
  Rutas de HU-05: `POST /import/preview` (multipart `archivo`: `.xlsx` o `.csv`; columnas `codigo`, `nombre`, `precio`
  obligatorias; `costo`, `stock`, `stock minimo`, `categoria`, `iva` opcionales) y `POST /import/commit`.
  Plantilla: `apps/web/public/plantillas/productos.csv`.
  Ruta de HU-04: `GET /dashboard?periodo` (panel del mes: stock, ventas y márgenes, mes anterior, top rentables y
  alertas; la web lo consulta cada 60 s).
  Rutas de HU-06 (plan PRO): `GET /alerts?estado&cursor&limit`, `GET /alerts/summary`, `POST /alerts/recalculate`,
  `PATCH /alerts/:id` (`{ accion: ATENDER | POSPONER }`); alertas predictivas de reposición (RN-04: velocidad de venta de
  30 días × lead time del proveedor principal + stock de seguridad, con `diasAnticipacionAlerta` por producto). Se
  recalculan a las 07:00 de Buenos Aires, al leer si el último cálculo tiene más de una hora, y a pedido; el panel suma
  `alertas.reposicion` (null en plan FREE). Correo de resumen a los dueños con Resend (`RESEND_API_KEY`); sin la key,
  el envío queda en el log. Cambiar el plan de un comercio: ver `docs/runbooks/deploy.md`.
  Rutas de HU-07 (plan PRO): `GET /purchase-orders/suggest?severidad` (CRITICA | TODAS; agrupa las alertas por el
  proveedor más conveniente: menor costo vigente, luego menor lead time y mayor confiabilidad, o el principal),
  `GET/POST /purchase-orders`, `GET/PATCH /purchase-orders/:id`, `POST /purchase-orders/:id/confirm` y
  `POST /purchase-orders/:id/cancel`. El borrador (`OC-0001`) trae el texto redactado automáticamente y se edita
  libre; nada se envía hasta confirmar (RN-06): con email del proveedor sale por Resend y queda `ENVIADA`, si no
  queda `CONFIRMADA` con `motivoNoEnvio` y el texto para copiar. Confirmar atiende las alertas de esos productos.
  Para que el correo llegue a proveedores reales hay que verificar un dominio en Resend y cambiar `MAIL_FROM`;
  sin dominio, Resend sólo entrega a la casilla del dueño de la cuenta.
  Rutas de HU-09 (plan PRO): `GET /reports/weekly?cursor&limit` (genera la última semana cerrada si falta),
  `GET /reports/weekly/:id`, `POST /reports/weekly/generate` (`{ semana?, enviar? }`), `POST /reports/weekly/:id/resend`,
  `GET/PATCH /reports/settings` (`activo`, `destinatariosExtra`). Reporte semanal de rentabilidad (semana ISO lunes a
  domingo en Buenos Aires) con productos estrella y oportunidades de ahorro; se genera los lunes a las 08:00 y se
  envía a los dueños activos más los correos extra; el contenido queda guardado tal como se envió.
  Rutas de HU-17 (plan PRO): `POST /repricing/preview` (vista previa de remarcación por criterio: `INFLACION`,
  `MARGEN`, `PORCENTAJE` o `MARGEN_OBJETIVO`, con redondeo hacia arriba; no modifica nada),
  `POST /repricing/apply` (aplica todo o nada: si un precio cambió desde la vista previa responde 409),
  `GET /repricing/batches`, `GET /repricing/batches/:id` y `POST /repricing/batches/:id/revert` (deshace una vez,
  sin tocar los productos que cambiaron después). El dueño aplica y deshace; el contador sólo consulta. Cada cambio
  queda en el historial de precios con origen `REMARCACION` (RN-12, ADR 0016). La API acepta cuerpos JSON de hasta 2 MB.
  Rutas de HU-14 (todos los planes): `GET /plan` (todos los roles: plan vigente, límites, uso de productos y usuarios
  activos, y funcionalidades con su plan mínimo), `POST /plan/change` (`{ plan }`, sólo el dueño) y
  `GET /plan/history?cursor&limit` (sólo el dueño). El cambio rige desde el pedido siguiente, no tiene cobro y no borra
  datos. Para bajar a FREE el comercio tiene que entrar en sus límites: si no, responde 409 con `details.excesos`
  (ADR 0019). El catálogo de funcionalidades vive en `packages/shared` y lo usan la API, la página Plan y la portada.
  Rutas de HU-08 (plan PREMIUM, sólo el dueño): `POST /assistant/messages` (`{ conversacionId?, mensaje }`, hasta 1.000
  caracteres; responde el mensaje del asistente con `fuentes`, las consultas que hizo, y `acciones`, lo que dejó
  preparado), `GET /assistant/conversations?cursor&limit` y `GET /assistant/conversations/:id`. El asistente consulta
  los datos del comercio con trece herramientas predefinidas, nunca con SQL libre, y no modifica nada: a lo sumo deja una
  orden de compra en borrador, que el dueño confirma desde Órdenes (RN-06). Límite de 50 mensajes por día por comercio
  (429 `LIMITE_ALCANZADO`). Usa la API de Anthropic: sin `ANTHROPIC_API_KEY`, o si el proveedor no responde, contesta 503
  `SERVICIO_NO_DISPONIBLE` y el resto funciona igual (RN-09, ADR 0018). Las pruebas con el modelo real se corren a mano
  con `pnpm --filter @inventariosmart/api test:asistente`.
  Rutas de HU-12 (plan PREMIUM, sólo el dueño): `GET /supplier-comparison?soloOportunidades&q&cursor&limit` (insumos
  con dos o más proveedores, ordenados por ahorro mensual estimado, con totales) y
  `GET /products/:id/supplier-comparison` (proveedores de un insumo de mayor a menor puntaje, con el recomendado, el
  más barato y el principal). El puntaje pondera precio (60 %), plazo (25 %) y confiabilidad (15 %) y se calcula al
  consultar con el último costo de cada proveedor activo; no se guarda nada (RN-13, ADR 0017). Para usar al
  recomendado como principal se edita el producto con `PATCH /products/:id`.
  Rutas de HU-18 (plan PRO, dueño y contador): `GET /stockouts?dias=30|60|90&cursor&limit` (productos que se
  quedaron sin stock en el período, ordenados por ganancia perdida, con totales). Los quiebres se reconstruyen al
  consultar con el stock que dejó cada movimiento de los últimos 90 días, y la pérdida se estima con lo que el producto
  vendía en los días con stock (RN-14, ADR 0020). `GET /dashboard` suma el bloque `quiebres` de los últimos 30 días.
  Rutas de HU-19 (plan PRO, dueño y contador): `GET /dead-stock?dias=30|60|90|180&cursor&limit` (productos con stock
  y sin ventas en el período, ordenados por capital parado = stock × costo vigente, con totales y el porcentaje sobre
  el stock valorizado). Se calcula al consultar por fecha de venta (RN-15, ADR 0021). `GET /dashboard` suma el bloque
  `stockParado` con el criterio de 90 días.
  Rutas de HU-20 (plan PRO, sólo el dueño), en `/integrations/tiendanube`: `GET` (conexión, vínculos, diferencias de
  stock y pedidos para revisar), `POST /connect`, `/callback`, `/sync`, `/stock` y `/orders/:id/register`, y `DELETE`
  (sin exigir plan). Los pedidos pagados entran como ventas con canal `TIENDANUBE` y el stock se manda en valor
  absoluto (ADR 0028). Sin `TIENDANUBE_APP_ID`, `TIENDANUBE_CLIENT_SECRET` y `TIENDANUBE_TOKEN_KEY` contesta 503.
  `POST /movements/sale` registra una venta de varios productos, entera o nada, y `POST /purchase-orders/:id/receive`
  lo que llegó de una orden.
  Rutas de HU-16 (plan PRO): `POST /purchase-orders/:id/confirm` acepta `{ canal? }` (`EMAIL` o `WHATSAPP`; sin
  indicarlo, el que corresponde al proveedor) y `POST /purchase-orders/:id/mark-sent` marca como enviada una orden
  confirmada. Por WhatsApp la orden queda `CONFIRMADA` con `whatsappUrl`, un enlace `wa.me` con el mensaje redactado
  que el dueño abre y envía desde su teléfono; el enlace no existe antes de confirmar (RN-06). Los proveedores suman
  `canalPreferido`, `whatsapp` (teléfono normalizado a `549` + área + número) y `canal` (ADR 0015).
  Rutas de HU-15: `GET /indicators` (todos los roles y planes: inflación mensual e interanual, dólar minorista e
  IPC, con fecha, fuente y `desactualizado`), `GET /insights/inflation?desde&hasta` (plan PRO, dueño y contador:
  mis precios y mis costos frente a la inflación en índice base 100, brechas en términos reales, estado por producto
  y precios sugeridos) y `GET /products/:id/price-history` (historial de precios de venta). Los indicadores salen de
  las APIs públicas del INDEC (datos.gob.ar) y del BCRA, sin credenciales; se actualizan una vez por día y, si la
  fuente falla, se sirve el último dato guardado. `INDEC_API_URL` y `BCRA_API_URL` son opcionales (ADR 0014).
  Rutas de HU-03: `GET /profitability/products?periodo&q` y `GET /profitability/summary?periodo` (márgenes bruto y
  neto sobre importes netos de IVA; nada se almacena).
  Rutas de HU-13: `GET/POST /expenses`, `GET/PATCH/DELETE /expenses/:id`, `GET /expenses/summary` (todas con
  `?periodo=YYYY-MM`, default mes actual en Buenos Aires); el resumen devuelve `gastoPorUnidad` o `null` con motivo.
  Rutas de HU-02: `GET/POST /suppliers`, `GET/PATCH/DELETE /suppliers/:id`, `GET/POST /suppliers/:id/prices`,
  `POST /suppliers/:id/price-list/preview` (multipart `archivo`: `.xlsx` o `.csv`, 2 MB, 5.000 filas) y
  `POST /suppliers/:id/price-list`; `GET /products/:id/prices` (historial de costos). Planilla de ejemplo:
  `apps/web/public/plantillas/lista-de-precios.csv` (columnas `codigo;costo`, costo neto sin IVA).
  Convención de listados: paginación por cursor, respuesta `{ items, siguienteCursor }`; `siguienteCursor` null en la última página.
- Web: http://localhost:5173
  Portada pública con escenas 3D en three.js (ADR 0026): el depósito del hero, "Cómo funciona" y "Hecho para Argentina",
  en un chunk diferido con imagen fija de respaldo. El contorno del mapa se regenera con `herramientas/mapas` y las
  imágenes fijas con `node herramientas/visuales/exportar.mjs escena-deposito escena-como escena-argentina`.
  Paleta ámbar cálida, en tema claro u oscuro, con el conmutador al pie de la barra lateral (se guarda en el
  navegador; por defecto sigue al sistema). Navegación en una barra lateral desde 768 px, que se colapsa a un riel de
  íconos, y en el celular una barra inferior con "Más" (ADR 0022). Tests de la web:
  `pnpm --filter @inventariosmart/web test` (Vitest + jsdom; `pnpm test` en la raíz los incluye), incluido el de
  contraste WCAG AA de la paleta. Convención de estilos: tokens (`border-line`, `bg-fill`, `bg-field`, `.campo`,
  `.chip`, `.card-inversa`, `.etiqueta`) y nunca colores fijos, para que los dos temas queden completos
  (ADR 0012 y 0022).
- Mobile (con el emulador abierto): `cd apps/mobile && flutter run --dart-define=API_URL=http://10.0.2.2:3000`

  App Android (ADR 0024: el celular para el mostrador, la web para la gestión): login (email/contraseña y Google),
  onboarding, inicio con el panel del mes y análisis, inventario de mostrador con alta rápida, registro de movimientos y
  "Más" con alertas, falta de stock, stock parado, órdenes de compra con WhatsApp y asistente según rol y plan; tema
  Sistema, Claro u Oscuro. Pestañas según rol (DUENIO: Inicio · Inventario · Movimiento · Más; EMPLEADO: Inventario ·
  Movimiento · Más; CONTADOR: Inicio · Más). Contra la API publicada: `flutter run --dart-define=API_URL=https://inventariosmart-api.onrender.com`.
  APK de demo: `flutter build apk --release --dart-define=API_URL=https://inventario.softstudio.com.ar`
  (queda en `apps/mobile/build/app/outputs/flutter-apk/app-release.apk`, ignorado por git).
  Google en Android exige registrar la huella SHA-1 en Firebase → Configuración del proyecto → app Android
  (`cd apps/mobile/android && ./gradlew signingReport` muestra la de depuración) y volver a descargar `google-services.json`;
  hasta entonces el botón de Google avisa que no está disponible y el acceso con email y contraseña funciona igual.
  Tests: `cd apps/mobile && flutter analyze --fatal-infos && flutter test` (sin red ni Firebase: auth falsa y servidor en memoria).

`pnpm dev` levanta API y web en paralelo. La base de desarrollo es la rama `dev` de Neon (decisión D2 del sprint 0); las migraciones nuevas se crean con `pnpm --filter @inventariosmart/api prisma:migrate`.

## Variables de entorno

| Archivo         | Variables                                                                                                                                                                                                                                                            | Origen                                                                                      |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `apps/api/.env` | `DATABASE_URL`, `DIRECT_URL`, `FIREBASE_SERVICE_ACCOUNT_JSON` (base64), `CORS_ORIGINS`, `PORT`, `LOG_LEVEL`; opcionales `RESEND_API_KEY`, `MAIL_FROM`, `WEB_URL` (correo de alertas) y `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ASISTENTE_LIMITE_DIARIO` (asistente) | Neon / Firebase → Cuentas de servicio / Resend → API keys / Consola de Anthropic → API keys |
| `apps/web/.env` | `VITE_API_URL`, `VITE_FIREBASE_*`                                                                                                                                                                                                                                    | Firebase → Configuración del proyecto → app web                                             |
| `apps/mobile`   | `android/app/google-services.json` (ignorado por git); `--dart-define=API_URL` y `WEB_HOST`                                                                                                                                                                          | Firebase → app Android                                                                      |

Los valores reales viven fuera del repositorio (carpeta de secretos del desarrollador, panel de Render y servidor de la web). Ningún `.env` se commitea.

## Scripts

| Comando                                       | Qué hace                                                          |
| --------------------------------------------- | ----------------------------------------------------------------- |
| `pnpm dev`                                    | API (`nest start --watch`) y web (`vite`) en paralelo             |
| `pnpm lint`                                   | ESLint en todo el monorepo                                        |
| `pnpm typecheck`                              | `tsc --noEmit` en cada paquete (regenera el cliente Prisma antes) |
| `pnpm test`                                   | Vitest (shared) y Jest (API, unitarios)                           |
| `pnpm --filter @inventariosmart/api test:e2e` | Tests e2e de la API contra la base de `DATABASE_URL`              |
| `pnpm build`                                  | Compila todos los paquetes                                        |
| `pnpm openapi`                                | Exporta `docs/openapi.json` y regenera `packages/api-client`      |
| `pnpm format`                                 | Prettier                                                          |

## Cómo se trabaja

Desarrollo guiado por especificación con [OpenSpec](https://github.com/Fission-AI/OpenSpec). Cada historia de usuario es una _change_:

1. `/opsx:propose <nombre>: <qué, HU, RF>` genera proposal, specs, design y tasks en `openspec/changes/<nombre>/`.
2. Revisar los cuatro artefactos.
3. `/opsx:apply` implementa las tareas.
4. `openspec archive <nombre> --yes` fusiona los specs en `openspec/specs/`.

Orden de las changes y nombres de capacidad: `openspec/CAPACIDADES.md`. Guía de arranque: `docs/ARRANQUE.md`. Arquitectura: `docs/arquitectura.html`. Decisiones: `docs/adr/`. Despliegue: `docs/runbooks/deploy.md`.

Documentos de la cátedra (fuente de lo que se sube a la carpeta de Drive del proyecto): `docs/entrega/`. Diagramas en `docs/diagramas/`, con su SVG y PNG: el DER, las clases y los componentes en Mermaid, y los casos de uso dibujados por script. Se regeneran con `python herramientas/diagramas/der.py` (DER desde `schema.prisma`), `node herramientas/diagramas/renderizar.mjs` (Mermaid a SVG y PNG; requiere Google Chrome) y `python herramientas/diagramas/casos_de_uso.py` seguido de `node herramientas/diagramas/renderizar.mjs casos-de-uso.svg`. La planilla de casos de prueba sale de los specs con `python herramientas/diagramas/casos_de_prueba.py`.

## Despliegue

- **API anterior:** Render (plan Free, Docker) desde `render.yaml`. Cada push a `main` redespliega y corre `prisma migrate deploy`.
- **VPS:** nginx, la API como servicio de systemd, PostgreSQL y respaldo diario, sin Docker (`deploy/`), en `https://inventario.softstudio.com.ar`. Pasos en `docs/runbooks/deploy.md`.
- **Base anterior:** Neon (rama `production` para la API, rama `dev` para previews y CI).
- **Verificación:** no hay CI; antes de publicar, correr a mano `pnpm lint`, `pnpm typecheck`, `pnpm test`, los e2e y `pnpm build`, y en `apps/mobile`, `flutter analyze` y `flutter test`.
