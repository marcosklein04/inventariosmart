#!/usr/bin/env bash
# Una sola vez, en el servidor: sudo bash deploy/crear-base.sh
# Crea la base y sus dos roles, e imprime las líneas para apps/backend/.env.
# `inventario` es dueño de las tablas (migraciones y respaldo); la API entra con `app_api`, sujeto
# a RLS (docs/runbooks/rls.md). Los permisos de app_api los da `manage.py migrate`.
set -euo pipefail
clave_duenio=$(openssl rand -hex 24)
clave_api=$(openssl rand -hex 24)

sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE inventario LOGIN PASSWORD '$clave_duenio' BYPASSRLS;
CREATE ROLE app_api LOGIN PASSWORD '$clave_api' NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE inventariosmart OWNER inventario;
SQL

echo "SECRET_KEY=$(openssl rand -hex 32)"
echo "DATABASE_URL=postgresql://app_api:$clave_api@127.0.0.1:5432/inventariosmart"
echo "DIRECT_URL=postgresql://inventario:$clave_duenio@127.0.0.1:5432/inventariosmart"
