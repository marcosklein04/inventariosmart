# Runbook · Despliegue

## API en Render (plan Free)

1. En Render: **New → Blueprint**, elegir el repositorio `FrancoGaggero/inventariosmart`. Render lee `render.yaml` y crea el servicio `inventariosmart-api` (Docker, región Ohio).
2. En el servicio, pestaña **Environment**, cargar las variables marcadas `sync: false`:
   - `DATABASE_URL`: cadena _pooled_ de la rama `production` de Neon.
   - `DIRECT_URL`: cadena directa de la misma rama (la usa `prisma migrate deploy` al arrancar).
   - `FIREBASE_SERVICE_ACCOUNT_JSON`: service account en base64 (`firebase-admin.env` de la carpeta de secretos).
   - `CORS_ORIGINS`: `https://<dominio-web>,http://localhost:5173`.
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

## Web en el VPS

La web son archivos estáticos: el servidor sólo tiene que entregarlos por HTTPS.

1. Completar `apps/web/.env` según `.env.example`. Los valores se fijan al compilar; si cambian, hay que recompilar.
2. `pnpm install --frozen-lockfile && pnpm --filter "@inventariosmart/web..." build`, y copiar `apps/web/dist` al VPS.
3. En nginx, toda ruta que no sea un archivo tiene que devolver `index.html`; si no, recargar `/productos` da 404:

   ```nginx
   root /var/www/inventariosmart;
   location / { try_files $uri $uri/ /index.html; }
   ```

4. HTTPS con certificado válido (por ejemplo, certbot).
5. En Firebase: **Authentication → Settings → Dominios autorizados**, agregar el dominio. Sin esto el login con Google falla con `auth/unauthorized-domain`.
6. En la API: `CORS_ORIGINS` y `WEB_URL` con `https://<dominio-web>`, y reiniciarla.
7. Verificar: abrir la web, iniciar sesión con Google y recargar una pantalla interna.

## Cambiar el plan de un comercio

Desde HU-14 el dueño cambia el plan en la web, en **Plan** (`POST /api/v1/plan/change`), y cada cambio queda en
`cambio_plan`. Ya no hace falta escribir en la base: un `UPDATE` directo sobre `comercio.plan` saltea las reglas de
límites y no deja registro en el historial.

El `PlanGuard` lee el plan en cada request: el cambio aplica sin reiniciar la API.

## Rollback

- **Render:** Deployments → elegir el anterior → **Rollback**. Las migraciones son aditivas; no hace falta revertirlas.
- **Web:** volver a copiar el `dist` anterior al VPS; conviene guardar el último antes de reemplazarlo.
- **Datos:** si se pierden o se corrompen datos, la recuperación es desde el respaldo diario cifrado (RNF-09):
  [restore.md](restore.md).

## Rotación de credenciales

- **Firebase service account:** Configuración del proyecto → Cuentas de servicio → Generar nueva clave; actualizar `FIREBASE_SERVICE_ACCOUNT_JSON` en Render y en la carpeta de secretos; borrar la clave vieja en Google Cloud IAM. Pendiente antes del hito H4 (la clave del sprint 0 pasó por un chat).
- **Neon:** Roles → Reset password; actualizar `DATABASE_URL` y `DIRECT_URL` en Render y en los `.env` locales, y el
  secreto `BACKUP_DATABASE_URL` de GitHub si cambia la clave de `neondb_owner` (si no, el respaldo diario falla).
