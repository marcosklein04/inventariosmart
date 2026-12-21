# Runbook · Despliegue

Todo corre en el VPS, en `inventario.softstudio.com.ar`.

nginx sirve la web y pasa `/api/` a la API en Django, que corre con gunicorn como servicio de systemd y sólo escucha
en `127.0.0.1`.
PostgreSQL está en el mismo servidor y no se publica a internet. Sin Docker. Los comandos son para Ubuntu o Debian.

## Antes de empezar

1. En el DNS (Cloudflare): registro **A** `inventario` con la IP del VPS, en **DNS only** (nube gris). Con la nube
   naranja la API ve la IP de Cloudflare en lugar de la del cliente.
2. En Firebase: **Authentication → Settings → Dominios autorizados**, agregar `inventario.softstudio.com.ar`. Sin esto
   el login con Google falla con `auth/unauthorized-domain`.
3. En el VPS: 2 GB de memoria libres o más para compilar, y:
   - Python 3.11 o más nuevo (Ubuntu 24.04 y Debian 12 lo traen), nginx y certbot:
     `sudo apt install python3 python3-venv nginx certbot python3-certbot-nginx git curl`.
   - Para compilar la web, Node 22.12 o más nuevo (repositorio de NodeSource) y `sudo npm install -g pnpm@12.3.4`.
   - PostgreSQL 18 (repositorio oficial, `apt.postgresql.org`). Es la versión con la que se prueba.

## Primera vez

```bash
sudo useradd --system --create-home --shell /bin/bash inventario
sudo install -d -o inventario -g inventario /opt/inventariosmart
sudo install -d -o inventario -g inventario -m 700 /var/backups/inventariosmart
sudo -H -u inventario git clone https://github.com/marcosklein04/inventariosmart.git /opt/inventariosmart
cd /opt/inventariosmart
sudo bash deploy/crear-base.sh        # imprime SECRET_KEY, DATABASE_URL y DIRECT_URL, con claves nuevas
sudo -u inventario install -m 600 /dev/null apps/backend/.env
sudo -u inventario install -m 600 /dev/null apps/web/.env.production
```

Completar los dos archivos (`sudo -u inventario nano …`). La lista completa está en el `.env.example` de cada carpeta.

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
sudo cp deploy/inventariosmart.cron /etc/cron.d/inventariosmart
sudo cp deploy/nginx.conf /etc/nginx/sites-available/inventariosmart
sudo ln -s /etc/nginx/sites-available/inventariosmart /etc/nginx/sites-enabled/
sudo systemctl daemon-reload && sudo systemctl enable inventariosmart inventariosmart-tiendanube
sudo bash deploy/actualizar.sh
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d inventario.softstudio.com.ar
```

Verificar que `https://inventario.softstudio.com.ar/api/v1/health` responda `"db":"ok"`, entrar a la web, recargar una
pantalla interna y probar el respaldo: `sudo -u inventario bash deploy/respaldo.sh`.

Sin `EMAIL_URL` los correos sólo se escriben en el registro, y sin `ANTHROPIC_API_KEY` el asistente contesta que no está
disponible. El resto funciona igual.

Las alertas (07:00), los reportes (lunes 08:00) y los indicadores (09:00) salen de `/etc/cron.d/inventariosmart`, en hora
de Buenos Aires. Para correr una a mano: `cd apps/backend && sudo -u inventario ../../.venv/bin/python manage.py alertas`.
Su resultado: `journalctl -t inventariosmart-tareas`.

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
sudo -u inventario pg_restore -d inventariosmart --no-owner --no-privileges --exit-on-error < ~/neon.dump
```

La primera publicación reconoce esa base, no toca los datos y le devuelve los permisos a `app_api`. Si avisa que está
incompleta, a la base de Neon le faltan migraciones de la versión anterior: hay que aplicarlas ahí, con el código viejo
(`git checkout 11ebef3`, `pnpm --filter @inventariosmart/api prisma:deploy`), y repetir el volcado.

## Conectar Tienda Nube (opcional)

1. Crear una cuenta en el portal de socios de Tienda Nube y, ahí, una aplicación con los permisos **read_orders** y
   **write_products**. No pedir ninguno más.
2. En la aplicación, cargar estas direcciones:

   | Campo                            | Dirección                                                                                  |
   | -------------------------------- | ------------------------------------------------------------------------------------------ |
   | Redirección después de instalar  | `https://inventario.softstudio.com.ar/configuracion/integraciones`                         |
   | Webhook _store redact_           | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/store-redact` |
   | Webhook _customer redact_        | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/customers`    |
   | Webhook _customers data request_ | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/customers`    |

3. En `apps/backend/.env` del servidor, completar `TIENDANUBE_APP_ID`, `TIENDANUBE_CLIENT_SECRET` y `TIENDANUBE_TOKEN_KEY`
   (`openssl rand -hex 32`), y correr `systemctl restart inventariosmart inventariosmart-tiendanube`.
4. Probar primero con una tienda de demostración: conectar desde **Integraciones**, comprar, cancelar y vender en el
   local, y ver que los dos stocks coincidan después de cada paso.

La aplicación se puede usar sin publicarla en la tienda de aplicaciones de Tienda Nube. Si se rota el
`client_secret`, hay que cambiarlo en `apps/backend/.env` en el mismo momento: hasta entonces los avisos se rechazan, y los
pedidos entran con la sincronización de cada 10 minutos.

## Actualizar

```bash
sudo bash /opt/inventariosmart/deploy/actualizar.sh
```

Baja la última versión, compila, aplica las migraciones, reinicia la API y espera a que responda. Los registros se ven
con `journalctl -u inventariosmart -f`.

## Respaldo y recuperación

Queda un volcado por día en `/var/backups/inventariosmart`, de los últimos 14 días, **en el mismo disco y sin cifrar**:
tiene datos de los comercios. Si se pierde el VPS, se pierde también; copiarlo seguido a otro lugar, por ejemplo desde
una computadora con `scp`. El resultado de cada noche: `journalctl -t inventariosmart-respaldo`. Para volver a uno:
[restore.md](restore.md).

## Cambiar el plan de un comercio

Desde HU-14 el dueño cambia el plan en la web, en **Plan** (`POST /api/v1/plan/change`), y cada cambio queda en
`cambio_plan`. Ya no hace falta escribir en la base: un `UPDATE` directo sobre `comercio.plan` saltea las reglas de
límites y no deja registro en el historial.

La API lee el plan en cada pedido: el cambio aplica sin reiniciar la API.

## Volver atrás

- **Código:** en `/opt/inventariosmart`, `sudo -H -u inventario git revert <commit>` (o publicar el arreglo en `main`) y
  `sudo bash deploy/actualizar.sh`.
- **Datos:** desde el respaldo diario: [restore.md](restore.md).

## Rotación de credenciales

Se cambian en `apps/backend/.env` y se reinicia con `systemctl restart inventariosmart inventariosmart-tiendanube`.

- **Clave de la base:** `ALTER ROLE app_api PASSWORD '…'` como `postgres`, y la misma en `DATABASE_URL`.
- **`SECRET_KEY`:** se puede cambiar en cualquier momento; sólo invalida una conexión con Tienda Nube a medio hacer.
- **`TIENDANUBE_TOKEN_KEY`:** si cambia, cada comercio tiene que volver a conectar su tienda.
- **Firebase:** la API sólo usa el identificador del proyecto, que es público. La cuenta de servicio de la versión anterior
  ya no hace falta: borrarla en Google Cloud IAM.
