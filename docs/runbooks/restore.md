# Runbook · Recuperar la base desde un respaldo

RNF-09. `deploy/respaldo.sh` deja un volcado por día en `/var/backups/inventariosmart`, de los últimos 14 días. Tiene datos
de los comercios: no va al repositorio ni a un lugar público.

Restaurar **reemplaza la base entera**: lo cargado después del volcado se pierde. Por eso primero se guarda la actual.

```bash
cd /opt/inventariosmart
sudo systemctl stop inventariosmart inventariosmart-tiendanube
sudo -u inventario pg_dump --format=custom -f /var/backups/inventariosmart/antes-de-restaurar.dump inventariosmart
sudo -u postgres dropdb --force inventariosmart
sudo -u postgres createdb -O inventario inventariosmart
sudo -u inventario pg_restore -d inventariosmart --no-owner --exit-on-error /var/backups/inventariosmart/inventario-AAAA-MM-DD.dump
sudo -H -u inventario .venv/bin/python apps/backend/manage.py migrate
sudo systemctl start inventariosmart inventariosmart-tiendanube
```

Verificar que `/api/v1/health` responda `"db":"ok"`, entrar con un usuario y revisar productos, stock y movimientos.

En un servidor nuevo, antes hay que crear los roles con `deploy/crear-base.sh`: el volcado lleva los permisos de
`app_api`, pero no el rol.

Un respaldo que nunca se restauró no es un respaldo: conviene ensayarlo cada tanto en otra base
(`createdb -O inventario ensayo` y `pg_restore -d ensayo`), y borrarla al terminar.
