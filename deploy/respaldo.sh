#!/usr/bin/env bash
# Respaldo diario (deploy/inventariosmart.cron), como el usuario `inventario`. Conserva 14 días y sólo
# borra los viejos si el nuevo salió bien.
# ponytail: queda en el mismo disco que la base; copiarlo afuera es un paso manual del runbook.
set -euo pipefail
umask 077
carpeta=/var/backups/inventariosmart
archivo="$carpeta/inventario-$(date +%F).dump"
pg_dump --format=custom --no-owner --no-privileges --file "$archivo.tmp" inventariosmart
mv "$archivo.tmp" "$archivo"
find "$carpeta" -name '*.dump' -mtime +14 -delete
echo "respaldo listo: $archivo"
