#!/usr/bin/env bash
# Respaldo diario (deploy/inventario.cron), como el usuario `devs`. Conserva 14 días y sólo borra
# los viejos si el nuevo salió bien. Entra a la base con DIRECT_URL, la dueña de las tablas.
# ponytail: queda en el mismo disco que la base; copiarlo afuera es un paso manual del runbook.
set -euo pipefail
umask 077
url=$(grep -m1 '^DIRECT_URL=' "$(dirname "$0")/../apps/backend/.env" | cut -d= -f2-)
patron='^postgres(ql)?://([^:]+):([^@]+)@([^:/]+)(:([0-9]+))?/([^?]+)$'
[[ $url =~ $patron ]] || { echo 'DIRECT_URL falta o no se entiende' >&2; exit 1; }
# Por variables y no en la línea de comandos: así la clave no se ve en la lista de procesos.
export PGUSER=${BASH_REMATCH[2]} PGPASSWORD=${BASH_REMATCH[3]} PGHOST=${BASH_REMATCH[4]}
export PGPORT=${BASH_REMATCH[6]:-5432}
base=${BASH_REMATCH[7]}
carpeta=/var/backups/inventariosmart
archivo="$carpeta/inventario-$(date +%F).dump"
pg_dump --format=custom --file "$archivo.tmp" "$base"
mv "$archivo.tmp" "$archivo"
find "$carpeta" -name '*.dump' -mtime +14 -delete
echo "respaldo listo: $archivo"
