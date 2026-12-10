#!/usr/bin/env bash
# Acceso a la base de datos de desarrollo: consola SQL y respaldos.
#
# Quién lo usa: `make db-shell` y `make db-dump`.
# Uso directo: bash scripts/dev/base_datos.sh {shell|dump}
#
# La consola se conecta con el usuario de la aplicación (el de .env), igual
# que lo haría DBeaver o pgAdmin desde Windows (puerto POSTGRES_PORT, 5434 en
# desarrollo). El respaldo entra como superusuario del PostgreSQL propio, por
# su socket local (ver cmd_dump); por eso corre en la misma máquina que la
# base, sea la WSL o la VM.
#
# Qué NO hace: no restaura respaldos sobre la base de desarrollo (eso borra
# datos y se hace a mano).

set -euo pipefail

# shellcheck source=scripts/dev/comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/comun.sh"

readonly BACKUP_DIR="${ROOT_DIR}/backups"

cmd_shell() {
  cargar_env
  # PGPASSWORD por variable de entorno: no aparece en la línea de comandos.
  PGPASSWORD="${POSTGRES_PASSWORD}" exec psql \
    -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"
}

cmd_dump() {
  cargar_env
  mkdir -p "${BACKUP_DIR}"
  local stamp file
  stamp="$(date -u +%Y%m%dT%H%MZ)"
  file="${BACKUP_DIR}/${POSTGRES_DB}_${stamp}.dump"
  paso "Respaldando ${POSTGRES_DB} (formato personalizado de pg_dump, comprimido)"
  # Formato -Fc: comprimido y restaurable por partes con pg_restore. Incluye
  # tablas, índices y el esquema de Alembic. --no-owner: en el servidor
  # de la VM el dueño puede ser otro usuario (docs/despliegue-vm.md).
  #
  # Como superusuario del clúster (el dueño del PostgreSQL propio, por el
  # socket de PG_RUN_DIR y sin contraseña) y no con el usuario de la
  # aplicación: con ese usuario pg_dump choca con FORCE ROW LEVEL SECURITY
  # (access_keys), y con --enable-row-security las políticas que llaman a
  # app_user_id() fallan porque pg_dump vacía el search_path. El
  # superusuario se salta RLS y respalda las filas de todos los usuarios.
  #
  # El archivo lo escribe este shell y no `postgres`, que no puede escribir
  # en la carpeta del proyecto. Si pg_dump falla se borra el archivo a
  # medias y el comando falla, para no dejar un respaldo que parezca bueno.
  if ! como_dueno_pg "${PG_BIN_DIR}/pg_dump" -Fc --no-owner \
    -h "${PG_RUN_DIR}" -p "${POSTGRES_PORT}" -d "${POSTGRES_DB}" > "${file}"; then
    rm -f "${file}"
    fallo "pg_dump falló; no se guardó el respaldo."
  fi
  ok "Archivo: ${file} ($(du -h "${file}" | cut -f1))"
  local tables
  tables="$("${PG_BIN_DIR}/pg_restore" --list "${file}" | grep -c ' TABLE DATA ' || true)"
  ok "Tablas con datos en el respaldo: ${tables}"
}

case "${1:-}" in
  shell) cmd_shell ;;
  dump) cmd_dump ;;
  *) echo "Uso: $0 {shell|dump}" >&2; exit 2 ;;
esac
