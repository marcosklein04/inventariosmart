# Runbook · Row Level Security por comercio

Toda tabla de negocio lleva `comercio_id` y una política de PostgreSQL que sólo deja ver y escribir
filas del comercio fijado en la variable de sesión `app.comercio_id`. La API la fija con
`set_config('app.comercio_id', <uuid>, true)` al inicio de cada transacción (el tercer parámetro
`true` la limita a esa transacción: no pasa al pedido siguiente).

Lo hace `inventario/tenant.py`. Dos funciones auxiliares viven en la base (`inventario/sql/inicial.sql`):

- `app_comercio_actual()` → uuid del comercio de la transacción, o NULL.
- `app_es_sistema()` → true cuando `app.rol_sistema = 'provisioning'`; lo usa sólo el alta de
  comercio y las tareas programadas (`tenant.como_sistema()`).

## Dos roles de base

| Rol          | Quién lo usa                         | Por qué                                                                      |
| ------------ | ------------------------------------ | ---------------------------------------------------------------------------- |
| `inventario` | `manage.py migrate` (`DIRECT_URL`)   | Dueño de las tablas, con `BYPASSRLS`: **ignora RLS**.                        |
| `app_api`    | la API en ejecución (`DATABASE_URL`) | `NOBYPASSRLS`: las políticas se aplican. Sólo los permisos que da `migrate`. |

Los crea `deploy/crear-base.sh`. `FORCE ROW LEVEL SECURITY` queda igual, como defensa adicional.

## Checklist para una tabla nueva

1. El modelo tiene `comercio = ForeignKey(Comercio, …)`, un índice que empieza por `comercio` y los dos managers:
   `objects = DelComercioManager()` y `todos = models.Manager()`.
2. `manage.py makemigrations` crea la tabla; en la misma migración se agrega un `RunSQL` con lo de abajo.
3. El `RunSQL` (reemplazar `TABLA`):

```sql
ALTER TABLE "TABLA" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "TABLA" FORCE ROW LEVEL SECURITY;
CREATE POLICY tabla_tenant ON "TABLA"
  USING (comercio_id = app_comercio_actual())
  WITH CHECK (comercio_id = app_comercio_actual());
CREATE POLICY tabla_sistema ON "TABLA"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
```

4. `pruebas/test_rls.py` recorre los modelos con comercio y falla si alguna tabla no tiene la RLS forzada.
5. No hace falta `GRANT` a `app_api`: los privilegios por defecto que fija la migración inicial cubren las tablas nuevas.
6. **Tablas de sólo inserción** (historial inmutable, RN-07): los privilegios por defecto dan
   `UPDATE` y `DELETE`, así que la migración los recorta explícitamente. Ejemplo de `movimiento`
   (ADR 0006):

```sql
GRANT SELECT, INSERT ON "movimiento" TO app_api;
REVOKE UPDATE, DELETE ON "movimiento" FROM app_api;
GRANT UPDATE ("anulado_por_id") ON "movimiento" TO app_api;  -- única columna que la API escribe
```

Variante de `alerta` (HU-06): el historial de alertas no se borra pero sí cambia de estado, así que
conserva `UPDATE` y sólo se revoca `DELETE`:

```sql
GRANT SELECT, INSERT, UPDATE ON "alerta" TO app_api;
REVOKE DELETE ON "alerta" FROM app_api;
```

`orden_compra` (HU-07, ADR 0011) usa la variante de `alerta` (las órdenes se cancelan, no se borran) y
`orden_compra_item` conserva los cuatro privilegios porque los ítems de un borrador se reemplazan:

```sql
GRANT SELECT, INSERT, UPDATE ON "orden_compra" TO app_api;
REVOKE DELETE ON "orden_compra" FROM app_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON "orden_compra_item" TO app_api;
```

`reporte_semanal` (HU-09, ADR 0013) usa la variante de `alerta`: se regenera con UPDATE y no se borra.

`remarcacion` y `remarcacion_item` (HU-17, ADR 0016) usan la variante de `alerta`: el lote se
actualiza al deshacerlo y no se borra (CP-17.5c).

`precio_venta_historial` (HU-15, ADR 0014) es de sólo inserción, igual que `precio_proveedor`
(CP-15.2d).

`precio_proveedor` (HU-02, ADR 0007) sigue el mismo esquema, sin columna actualizable. `pruebas/test_rls.py`
(CP-10.7c, CP-02.4c) verifica esos privilegios.

## Tablas de referencia sin comercio

`indicador_economico` e `indicador_actualizacion` (HU-15, ADR 0014) son la única excepción a la
regla: guardan datos públicos del INDEC y del BCRA, iguales para todos los comercios, así que no
llevan `comercio_id`. Igual tienen RLS activa y forzada, con una
política de lectura abierta y otra de escritura sólo para el contexto de sistema:

```sql
ALTER TABLE "indicador_economico" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "indicador_economico" FORCE ROW LEVEL SECURITY;
CREATE POLICY indicador_economico_lectura ON "indicador_economico" FOR SELECT USING (true);
CREATE POLICY indicador_economico_sistema ON "indicador_economico"
  USING (app_es_sistema())
  WITH CHECK (app_es_sistema());
GRANT SELECT, INSERT, UPDATE ON "indicador_economico" TO app_api;
REVOKE DELETE ON "indicador_economico" FROM app_api;
```

Una tabla nueva sólo puede seguir este esquema si no guarda ningún dato de un comercio. El test
`pruebas/test_rls.py` verifica que un request de un comercio puede leerla y no puede escribirla.

## Verificación manual

```sql
-- Sin contexto: 0 filas aunque haya datos.
SELECT count(*) FROM usuario;
-- Con contexto: sólo el comercio indicado.
SELECT set_config('app.comercio_id', '<uuid>', false); SELECT email FROM usuario;
-- Como sistema: todo.
SELECT set_config('app.rol_sistema', 'provisioning', false); SELECT count(*) FROM usuario;
```

## Rollback de una política

```sql
DROP POLICY IF EXISTS tabla_tenant ON "TABLA";
DROP POLICY IF EXISTS tabla_sistema ON "TABLA";
ALTER TABLE "TABLA" NO FORCE ROW LEVEL SECURITY;
ALTER TABLE "TABLA" DISABLE ROW LEVEL SECURITY;
```
