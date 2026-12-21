# Runbook · Despliegue

El despliegue vigente es el del [VPS](#todo-en-el-vps-inventariosoftstudiocomar). Render y Neon quedan descriptos hasta terminar la mudanza.

## API en Render (plan Free)

1. En Render: **New → Blueprint**, elegir el repositorio `FrancoGaggero/inventariosmart`. Render lee `render.yaml` y crea el servicio `inventariosmart-api` (Docker, región Ohio).
2. En el servicio, pestaña **Environment**, cargar las variables marcadas `sync: false`:
   - `DATABASE_URL`: cadena _pooled_ de la rama `production` de Neon.
   - `DIRECT_URL`: cadena directa de la misma rama (la usa `prisma migrate deploy` al arrancar).
   - `FIREBASE_SERVICE_ACCOUNT_JSON`: service account en base64 (`firebase-admin.env` de la carpeta de secretos).
   - `CORS_ORIGINS`: `https://inventario.softstudio.com.ar,http://localhost:5173`.
   - `RESEND_API_KEY` (opcional, HU-06): API key de Resend para el correo de alertas de reposición; sin ella los envíos
     quedan en el log. `MAIL_FROM` (default `InventarioSmart <onboarding@resend.dev>`: sin dominio verificado sólo
     entrega a la casilla del dueño de la cuenta Resend) y `WEB_URL` (enlace de los correos; sin definirla apuntan a `localhost`).
   - `ANTHROPIC_API_KEY` (opcional, HU-08): clave de la API de Anthropic para el asistente; es paga por uso. Sin ella
     el asistente responde 503 y el resto de la API funciona igual. `ANTHROPIC_MODEL` (default `claude-sonnet-5`) y
     `ASISTENTE_LIMITE_DIARIO` (default 50 mensajes por día por comercio).
3. **Manual Deploy → Deploy latest commit**. El primer build tarda unos minutos.
4. Verificar: `https://inventariosmart-api.onrender.com/api/v1/health` responde `{"status":"ok","db":"ok",…}` y `/docs` muestra Swagger.
5. Desde entonces cada push a `main` redespliega solo.

Limitación del plan Free: el servicio se suspende tras 15 minutos sin tráfico y la primera respuesta tarda entre 30 y 50 segundos. Para una demo, abrir `/api/v1/health` un minuto antes.

## Todo en el VPS (`inventario.softstudio.com.ar`)

nginx sirve la web y pasa `/api/` a la API, que corre como servicio de systemd y sólo escucha en `127.0.0.1`.
PostgreSQL está en el mismo servidor y no se publica a internet. Sin Docker. Los comandos son para Ubuntu o Debian.

### Antes de empezar

1. En el DNS (Cloudflare): registro **A** `inventario` con la IP del VPS, en **DNS only** (nube gris). Con la nube
   naranja la API ve la IP de Cloudflare en lugar de la del cliente.
2. En Firebase: **Authentication → Settings → Dominios autorizados**, agregar `inventario.softstudio.com.ar`. Sin esto
   el login con Google falla con `auth/unauthorized-domain`.
3. En el VPS: 2 GB de memoria libres o más para compilar, y:
   - nginx y certbot: `sudo apt install nginx certbot python3-certbot-nginx git curl`.
   - Node 22.12 o más nuevo en `/usr/bin/node` (repositorio de NodeSource) y `sudo npm install -g pnpm@12.3.4`.
   - PostgreSQL 18 (repositorio oficial, `apt.postgresql.org`). Es la versión con la que se prueba.

### Primera vez

```bash
sudo useradd --system --create-home --shell /bin/bash inventario
sudo install -d -o inventario -g inventario /opt/inventariosmart
sudo install -d -o inventario -g inventario -m 700 /var/backups/inventariosmart
sudo -H -u inventario git clone https://github.com/marcosklein04/inventariosmart.git /opt/inventariosmart
cd /opt/inventariosmart
sudo bash deploy/crear-base.sh        # imprime DATABASE_URL y DIRECT_URL, con claves nuevas
sudo -u inventario install -m 600 /dev/null apps/api/.env
sudo -u inventario install -m 600 /dev/null apps/web/.env.production
```

Completar los dos archivos (`sudo -u inventario nano …`). La lista completa está en el `.env.example` de cada carpeta.

```bash
# apps/api/.env
DATABASE_URL=…                         # las dos que imprimió crear-base.sh
DIRECT_URL=…
FIREBASE_SERVICE_ACCOUNT_JSON=…        # en base64, en una sola línea
CORS_ORIGINS=https://inventario.softstudio.com.ar
WEB_URL=https://inventario.softstudio.com.ar

# apps/web/.env.production             # se fijan al compilar y son públicas
VITE_API_URL=https://inventario.softstudio.com.ar
VITE_FIREBASE_API_KEY=…                # y las demás VITE_FIREBASE_*
```

Después, los servicios y la publicación:

```bash
sudo cp deploy/inventariosmart.service /etc/systemd/system/
sudo cp deploy/inventariosmart.cron /etc/cron.d/inventariosmart
sudo cp deploy/nginx.conf /etc/nginx/sites-available/inventariosmart
sudo ln -s /etc/nginx/sites-available/inventariosmart /etc/nginx/sites-enabled/
sudo systemctl daemon-reload && sudo systemctl enable inventariosmart
sudo bash deploy/actualizar.sh
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d inventario.softstudio.com.ar
```

Verificar que `https://inventario.softstudio.com.ar/api/v1/health` responda `"db":"ok"`, entrar a la web, recargar una
pantalla interna y probar el respaldo: `sudo -u inventario bash deploy/respaldo.sh`.

### Traer los datos de Neon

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
bash .github/scripts/permisos-app-api.sh apps/api/prisma/migrations inventario \
  | sudo -u inventario psql -d inventariosmart -v ON_ERROR_STOP=1
```

`permisos-app-api.sh` nombra todas las tablas del repositorio: si producción está atrasada y una tabla no existe
todavía, corta con error. En ese caso, correr `deploy/actualizar.sh`, que migra, y volver a ejecutarlo.

### Conectar Tienda Nube (opcional)

1. Crear una cuenta en el portal de socios de Tienda Nube y, ahí, una aplicación con los permisos **read_orders** y
   **write_products**. No pedir ninguno más.
2. En la aplicación, cargar estas direcciones:

   | Campo                            | Dirección                                                                                  |
   | -------------------------------- | ------------------------------------------------------------------------------------------ |
   | Redirección después de instalar  | `https://inventario.softstudio.com.ar/configuracion/integraciones`                         |
   | Webhook _store redact_           | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/store-redact` |
   | Webhook _customer redact_        | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/customers`    |
   | Webhook _customers data request_ | `https://inventario.softstudio.com.ar/api/v1/integrations/tiendanube/webhook/customers`    |

3. En `apps/api/.env` del servidor, completar `TIENDANUBE_APP_ID`, `TIENDANUBE_CLIENT_SECRET` y `TIENDANUBE_TOKEN_KEY`
   (`openssl rand -hex 32`), y correr `systemctl restart inventariosmart`.
4. Probar primero con una tienda de demostración: conectar desde **Integraciones**, comprar, cancelar y vender en el
   local, y ver que los dos stocks coincidan después de cada paso.

La aplicación se puede usar sin publicarla en la tienda de aplicaciones de Tienda Nube. Si se rota el
`client_secret`, hay que cambiarlo en `apps/api/.env` en el mismo momento: hasta entonces los avisos se rechazan, y los
pedidos entran con la sincronización de cada 10 minutos.

### Actualizar

```bash
sudo bash /opt/inventariosmart/deploy/actualizar.sh
```

Baja la última versión, compila, aplica las migraciones, reinicia la API y espera a que responda. Los registros se ven
con `journalctl -u inventariosmart -f`.

### Respaldo y recuperación

Queda un volcado por día en `/var/backups/inventariosmart`, de los últimos 14 días, **en el mismo disco y sin cifrar**:
tiene datos de los comercios. Si se pierde el VPS, se pierde también; copiarlo seguido a otro lugar, por ejemplo desde
una computadora con `scp`. El resultado de cada noche: `journalctl -t inventariosmart-respaldo`. Para restaurar uno,
se reemplaza la base entera:

```bash
cd /opt/inventariosmart && sudo systemctl stop inventariosmart
sudo -u inventario pg_dump --format=custom -f /var/backups/inventariosmart/antes-de-restaurar.dump inventariosmart
sudo -u postgres dropdb --force inventariosmart
sudo -u postgres createdb -O inventario inventariosmart
sudo -u inventario pg_restore -d inventariosmart --no-owner --no-privileges --exit-on-error /var/backups/inventariosmart/inventario-AAAA-MM-DD.dump
bash .github/scripts/permisos-app-api.sh apps/api/prisma/migrations inventario \
  | sudo -u inventario psql -d inventariosmart -v ON_ERROR_STOP=1
sudo systemctl start inventariosmart
```

## Cambiar el plan de un comercio

Desde HU-14 el dueño cambia el plan en la web, en **Plan** (`POST /api/v1/plan/change`), y cada cambio queda en
`cambio_plan`. Ya no hace falta escribir en la base: un `UPDATE` directo sobre `comercio.plan` saltea las reglas de
límites y no deja registro en el historial.

El `PlanGuard` lee el plan en cada request: el cambio aplica sin reiniciar la API.

## Rollback

- **Render:** Deployments → elegir el anterior → **Rollback**. Las migraciones son aditivas; no hace falta revertirlas.
- **VPS:** en `/opt/inventariosmart`, `sudo -H -u inventario git revert <commit>` (o publicar el arreglo en `main`) y
  `sudo bash deploy/actualizar.sh`.
- **Datos:** si se pierden o se corrompen datos, la recuperación es desde el respaldo diario cifrado (RNF-09):
  [restore.md](restore.md).

## Rotación de credenciales

- **Firebase service account:** Configuración del proyecto → Cuentas de servicio → Generar nueva clave; actualizar `FIREBASE_SERVICE_ACCOUNT_JSON` en Render y en la carpeta de secretos; borrar la clave vieja en Google Cloud IAM. Pendiente antes del hito H4 (la clave del sprint 0 pasó por un chat).
- **Neon:** Roles → Reset password; actualizar `DATABASE_URL` y `DIRECT_URL` en Render y en los `.env` locales, y el
  secreto `BACKUP_DATABASE_URL` de GitHub si cambia la clave de `neondb_owner` (si no, el respaldo diario falla).
