#!/usr/bin/env bash
# tarea.sh <comando de manage.py> <hora de Buenos Aires> [día de la semana, 1 a 7]
set -euo pipefail
export TZ=America/Argentina/Buenos_Aires
[ "$(date +%H)" = "$2" ] || exit 0
[ -z "${3:-}" ] || [ "$(date +%u)" = "$3" ] || exit 0
cd "$(dirname "$0")/../apps/backend"
exec ../../.venv/bin/python manage.py "$1"
