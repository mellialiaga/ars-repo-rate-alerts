#!/usr/bin/env bash
# Prueba la migración freemium en un Postgres local con un stub de Supabase.
# Uso: PGHOST=... PGUSER=postgres PGPASSWORD=... bash freemium/tests/rls.sh
set -euo pipefail
cd "$(dirname "$0")"
DB="freemium_prueba_$$"
createdb "$DB"
trap 'dropdb --if-exists "$DB"' EXIT
PSQL=(psql -X -q -v ON_ERROR_STOP=1 -d "$DB")
"${PSQL[@]}" -f supabase_stub.sql
# Dos veces: la migración tiene que poder correrse de nuevo sin romper.
"${PSQL[@]}" -f ../supabase/migrations/20261222000000_freemium.sql
"${PSQL[@]}" -f ../supabase/migrations/20261222000000_freemium.sql
"${PSQL[@]}" -f rls_test.sql
