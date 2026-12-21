#!/usr/bin/env bash
# Publica la última versión, y también la primera: sudo bash deploy/actualizar.sh
set -euo pipefail
cd "$(dirname "$0")/.."
como() { sudo -H -u inventario "$@"; }

# Dentro de una función: git puede cambiar este archivo mientras corre.
publicar() {
  como git pull --ff-only
  [ -d .venv ] || como python3 -m venv .venv
  como .venv/bin/pip install --quiet --requirement apps/backend/requirements.txt
  como pnpm install --frozen-lockfile
  como pnpm build
  como .venv/bin/python apps/backend/manage.py migrate

  # Los archivos viejos quedan: quien tiene la web abierta los sigue necesitando.
  mkdir -p /var/www/inventariosmart/assets
  cp -r apps/web/dist/assets/. /var/www/inventariosmart/assets/
  cp -r apps/web/dist/. /var/www/inventariosmart/
  systemctl restart inventariosmart inventariosmart-tiendanube

  for _ in $(seq 30); do
    if curl -fsS http://127.0.0.1:3000/api/v1/health 2>/dev/null; then
      echo
      echo 'Publicado.'
      return
    fi
    sleep 1
  done
  echo 'La API no responde: journalctl -u inventariosmart -n 50' >&2
  return 1
}
publicar
exit
