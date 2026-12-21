#!/usr/bin/env bash
# Una sola vez, en el servidor: sudo bash deploy/crear-base.sh
# Crea la base y sus dos roles, e imprime las líneas para apps/api/.env.
# `inventario` es dueño de las tablas (migraciones y respaldo); la API entra con `app_api`, sujeto
# a RLS (docs/runbooks/rls.md).
set -euo pipefail
clave_duenio=$(openssl rand -hex 24)
clave_api=$(openssl rand -hex 24)

sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE inventario LOGIN PASSWORD '$clave_duenio' BYPASSRLS;
CREATE ROLE app_api LOGIN PASSWORD '$clave_api' NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE inventariosmart OWNER inventario;
\connect inventariosmart
GRANT USAGE ON SCHEMA public TO app_api;
ALTER DEFAULT PRIVILEGES FOR ROLE inventario IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_api;
ALTER DEFAULT PRIVILEGES FOR ROLE inventario IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO app_api;
SQL

echo "DATABASE_URL=postgresql://app_api:$clave_api@127.0.0.1:5432/inventariosmart"
echo "DIRECT_URL=postgresql://inventario:$clave_duenio@127.0.0.1:5432/inventariosmart"
