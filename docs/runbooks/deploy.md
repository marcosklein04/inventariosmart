# Runbook · Despliegue

Todo corre en el VPS, en `inventario.softstudio.com.ar`.

nginx sirve la web y pasa `/api/` a la API en Django, que corre con gunicorn como servicio de systemd y sólo escucha
en `127.0.0.1`.
PostgreSQL está en el mismo servidor y no se publica a internet. Sin Docker. Los comandos son para Ubuntu o Debian.

## Antes de empezar

1. En Cloudflare: registro **A** `inventario` con la IP del VPS, en **Proxied** (nube naranja). nginx toma la IP real del
   cliente de la cabecera de Cloudflare; si algún día cambian sus rangos (cloudflare.com/ips), actualizarlos en
   `deploy/nginx.conf`.
2. En Firebase: **Authentication → Settings → Dominios autorizados**, agregar `inventario.softstudio.com.ar`. Sin esto
   el login con Google falla con `auth/unauthorized-domain`.
3. En el VPS: 2 GB de memoria libres o más para compilar, y:
   - Python 3.11 o más nuevo (Ubuntu 24.04 y Debian 12 lo traen), nginx y certbot:
     `sudo apt install python3 python3-venv nginx certbot python3-certbot-nginx git curl`.
   - Para compilar la web, Node 22.12 o más nuevo (repositorio de NodeSource) y `sudo npm install -g pnpm@12.3.4`.
   - PostgreSQL 18 (repositorio oficial, `apt.postgresql.org`). Es la versión con la que se prueba.

## Primera vez

```bash
sudo useradd --create-home --shell /bin/bash devs  # el usuario de todas las webs del servidor
sudo install -d -o devs -g devs /srv/inventario
sudo install -d -o devs -g devs -m 700 /var/backups/inventariosmart
sudo -H -u devs git clone https://github.com/marcosklein04/inventariosmart.git /srv/inventario
cd /srv/inventario
sudo bash deploy/crear-base.sh        # imprime SECRET_KEY, DATABASE_URL y DIRECT_URL, con claves nuevas
sudo -u devs install -m 600 /dev/null apps/backend/.env
sudo -u devs install -m 600 /dev/null apps/web/.env.production
```

Completar los dos archivos (`sudo -u devs nano …`). La lista completa está en el `.env.example` de cada carpeta.

```bash
# apps/backend/.env
SECRET_KEY=…                           # las tres que imprimió crear-base.sh
DATABASE_URL=…
DIRECT_URL=…
ALLOWED_HOSTS=inventario.softstudio.com.ar,127.0.0.1
FIREBASE_PROJECT_ID=…                  # el mismo que VITE_FIREBASE_PROJECT_ID
EMAIL_URL=smtp+tls://resend:CLAVE@smtp.resend.com:587
MAIL_FROM=InventarioSmart <avisos@DOMINIO-VERIFICADO>
CORS_ORIGINS=https://inventario.softstudio.com.ar
WEB_URL=https://inventario.softstudio.com.ar

# apps/web/.env.production             # se fijan al compilar y son públicas
VITE_API_URL=https://inventario.softstudio.com.ar
VITE_FIREBASE_API_KEY=…                # y las demás VITE_FIREBASE_*
```

Después, los servicios y la publicación:

```bash
sudo cp deploy/*.service /etc/systemd/system/
sudo cp deploy/inventario.cron /etc/cron.d/inventario
sudo cp deploy/nginx.conf /etc/nginx/sites-available/inventario
sudo ln -s /etc/nginx/sites-available/inventario /etc/nginx/sites-enabled/
sudo systemctl daemon-reload && sudo systemctl enable inventario inventario-tiendas
sudo bash deploy/actualizar.sh
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx --no-redirect -d inventario.softstudio.com.ar
```

El dominio está en Cloudflare en **SSL/TLS Full (strict)**: todo sitio en Proxied necesita su certificado en el servidor, o
da error 526.

Verificar que `https://inventario.softstudio.com.ar/api/v1/health` responda `"db":"ok"`, entrar a la web, recargar una
pantalla interna y probar el respaldo: `sudo -u devs bash deploy/respaldo.sh`.

Sin `EMAIL_URL` los correos sólo se escriben en el registro, y sin `ANTHROPIC_API_KEY` el asistente contesta que no está
disponible. El resto funciona igual.

Las alertas (07:00), los reportes (lunes 08:00) y los indicadores (09:00) salen de `/etc/cron.d/inventario`, en hora
de Buenos Aires. Para correr una a mano: `cd apps/backend && sudo -u devs ../../.venv/bin/python manage.py alertas`.
Su resultado: `journalctl -t inventario-tareas`.

## Traer los datos de Neon

Sólo si se quieren conservar los comercios actuales, y **antes** de la primera publicación: la base tiene que estar
vacía. Hay que usar el mismo proyecto de Firebase; si no, los usuarios no coinciden. Desde que se hace el volcado, lo
que se cargue en la versión vieja no pasa a la nueva.

```bash
read -rsp 'Cadena directa de Neon: ' NEON
```

Pegar la cadena y Enter (no se ve). Después:

```bash
(umask 077; pg_dump "$NEON" --format=custom --no-owner --no-privileges > ~/neon.dump); unset NEON
sudo -u postgres pg_restore -d inventariosmart --role=inventario --no-owner --no-privileges --exit-on-error < ~/neon.dump
```

La primera publicación reconoce esa base, no toca los datos y le devuelve los permisos a `app_api`. Si avisa que está
incompleta, a la base de Neon le faltan migraciones de la versión anterior: hay que aplicarlas ahí, con el código viejo
(`git checkout 11ebef3`, `pnpm --filter @inventariosmart/api prisma:deploy`), y repetir el volcado.

## Tiendas online (opcional)

Las tres comparten una clave que cifra los permisos guardados. En `apps/backend/.env` del servidor, completar
`TOKENS_KEY` (`openssl rand -hex 32`) y correr `systemctl restart inventario`. Si se cambia, cada comercio tiene que
volver a conectar sus tiendas.

Probar cada una primero con una tienda o cuenta de prueba: conectar desde **Integraciones**, comprar, cancelar y vender
en el local, y ver que los dos stocks coincidan después de cada paso.

### Tienda Nube

1. Crear una cuenta en el portal de socios de Tienda Nube y, ahí, una aplicación con los permisos **read_orders** y
   **write_products**. No pedir ninguno más.
2. En la aplicación, cargar estas direcciones:

   | Campo                            | Dirección                                                                                  |
   | -------------------------------- | ------------------------------------------------------------------------------------------ |
   | Redirección después de instalar  | `https://inventario.softstudio.com.ar/configuracion/integraciones`                         |
   | Webhook _store redact_           | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/store-redact` |
   | Webhook _customer redact_        | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/customers`    |
   | Webhook _customers data request_ | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/customers`    |

3. En `apps/backend/.env`, completar `TIENDANUBE_APP_ID` y `TIENDANUBE_CLIENT_SECRET`, y reiniciar.

La aplicación se puede usar sin publicarla en la tienda de aplicaciones de Tienda Nube. Si se rota el
`client_secret`, hay que cambiarlo en `apps/backend/.env` en el mismo momento: hasta entonces los avisos se rechazan, y los
pedidos entran con la sincronización de cada 10 minutos.

### Mercado Libre

1. En [developers.mercadolibre.com.ar](https://developers.mercadolibre.com.ar), con la cuenta de Mercado Libre, crear una
   aplicación:
   - **URI de redirect:** `https://inventario.softstudio.com.ar/configuracion/integraciones`, exacta.
   - **Permisos:** lectura, escritura y acceso sin conexión (`offline_access`, para renovar el permiso solo).
   - **Notificaciones:** no hacen falta; los pedidos se leen cada minuto.
2. En `apps/backend/.env`, completar `MERCADOLIBRE_APP_ID` (el _App ID_) y `MERCADOLIBRE_CLIENT_SECRET` (la _Secret Key_), y
   reiniciar.

El stock no se envía a las publicaciones de Full ni a las que tienen stock en varios depósitos: Mercado Libre no lo permite.
Las ventas de esas publicaciones se registran igual.

### WooCommerce

No hay que crear nada. Cada dueño crea unas claves en su WordPress (WooCommerce → Ajustes → Avanzado → API REST, con permiso de
lectura y escritura) y las pega en **Integraciones** con la dirección de su tienda. La tienda tiene que tener HTTPS y la API REST de WooCommerce activa.

## Actualizar

```bash
sudo bash /srv/inventario/deploy/actualizar.sh
```

Baja la última versión, compila, aplica las migraciones, reinicia la API y espera a que responda. Los registros se ven
con `journalctl -u inventario -f`.

## Respaldo y recuperación

Queda un volcado por día en `/var/backups/inventariosmart`, de los últimos 14 días, **en el mismo disco y sin cifrar**:
tiene datos de los comercios. Si se pierde el VPS, se pierde también; copiarlo seguido a otro lugar, por ejemplo desde
una computadora con `scp`. El resultado de cada noche: `journalctl -t inventario-respaldo`. Para volver a uno:
[restore.md](restore.md).

## Cobro de los planes (Mercado Pago)

Pro y Premium se pagan con una suscripción de Mercado Pago (precios en `inventario/planes.py` y
`packages/shared/src/planes.ts`). El dueño toca **Pagar** en **Plan**, paga en Mercado Pago y el plan cambia cuando
llega el aviso a `POST /api/v1/billing/mercadopago/webhook`. Si cancela, el plan sigue hasta el fin de lo pagado y
después pasa a Free.

1. En Mercado Pago Developers, en tu aplicación: **Credenciales de producción** → copiá el *Access token*.
2. **Webhooks** → URL de producción `https://<tu-dominio>/api/v1/billing/mercadopago/webhook`, evento **Planes y
   suscripciones**. Guardá y copiá la **clave secreta**.
3. En el servidor, cargá los dos en `apps/backend/.env` (`MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_WEBHOOK_SECRET`) y
   reiniciá la API.

## Cambiar el plan de un comercio

El dueño cambia el plan en la web, en **Plan**, y cada cambio queda en `cambio_plan`. Para regalar un plan (una
cuenta de prueba, por ejemplo), cambialo desde el admin de Django: no pasa por Mercado Pago.

La API lee el plan en cada pedido: el cambio aplica sin reiniciar la API.

## Volver atrás

- **Código:** en `/srv/inventario`, `sudo -H -u devs git revert <commit>` (o publicar el arreglo en `main`) y
  `sudo bash deploy/actualizar.sh`.
- **Datos:** desde el respaldo diario: [restore.md](restore.md).

## Rotación de credenciales

Se cambian en `apps/backend/.env` y se reinicia con `systemctl restart inventario`.

- **Clave de la base:** `ALTER ROLE app_api PASSWORD '…'` como `postgres`, y la misma en `DATABASE_URL`.
- **`SECRET_KEY`:** se puede cambiar en cualquier momento; sólo invalida una conexión con una tienda a medio hacer.
- **`TOKENS_KEY`:** si cambia, cada comercio tiene que volver a conectar sus tiendas.
- **Firebase:** la API sólo usa el identificador del proyecto, que es público. La cuenta de servicio de la versión anterior
  ya no hace falta: borrarla en Google Cloud IAM.
