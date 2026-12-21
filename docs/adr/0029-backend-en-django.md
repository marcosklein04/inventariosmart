# ADR 0029 · Backend en Django

**Estado:** aceptada · 21/12/2026. Reemplaza a NestJS y Prisma en la API (ADR 0001, 0002 y 0004) y a Render, Neon y GitHub Actions en la operación (ADR 0027).

## Contexto

Quien mantiene el sistema trabaja con Django. La API estaba en NestJS y corría en Render con Docker; ahora corre en un VPS propio con nginx.

## Decisión

1. **Django 5.2 y Django REST Framework** en `apps/backend`, una carpeta por módulo: las vistas validan y `services.py` decide. La web y la app no cambian: mismas rutas, respuestas y tablas.
2. **Comercio por pedido.** Cada pedido es una transacción (`ATOMIC_REQUESTS`) que fija `app.comercio_id`. El manager `objects` filtra por comercio y PostgreSQL lo vuelve a hacer con RLS. Los roles de base siguen siendo dos: `app_api` y la dueña, sólo para `migrate`.
3. **Una migración inicial** crea la base completa desde `inventario/sql/inicial.sql`. Si encuentra la base de la versión anterior con todas sus migraciones, la adopta sin tocar los datos.
4. **Contrato a mano.** `docs/openapi.json` deja de generarse desde el código. Una prueba falla si sus rutas o métodos no coinciden con los de la API.
5. **Tareas periódicas** como comandos de `manage.py`: tres por cron y la de Tienda Nube como servicio.
6. **Las pruebas pasaron a Python** y entran con `app_api`, así que también ejercitan la RLS. Antes de reescribirlas, las 369 originales pasaron completas contra Django.

## Alternativas consideradas

- **Seguir con NestJS:** nada que reescribir, pero quien lo mantiene no lo domina.
- **Generar el contrato con drf-spectacular:** hay que anotar cada vista para igualar lo que ya está escrito. Conviene si las respuestas empiezan a cambiar seguido.

## Consecuencias

- Las reglas compartidas viven dos veces: en Python, que es la que manda, y en `packages/shared` para los formularios de la web.
- La forma de cada respuesta en el contrato no se comprueba sola; las rutas y los métodos, sí.
- El límite de pedidos se cuenta en memoria: gunicorn corre con un solo proceso y varios hilos.
