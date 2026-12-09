#!/usr/bin/env bash
# Instala y prepara en Ubuntu (WSL) lo que el módulo necesita para correr en
# desarrollo: PostgreSQL 16, Redis y nginx (solo sus programas), uv y
# Python 3.12 con las dependencias del backend, y la base de datos propia del
# módulo con su usuario.
#
# Quién lo usa: `make bootstrap` (o directamente:
#   wsl bash scripts/dev/instalar_wsl.sh
# desde la carpeta del proyecto en PowerShell).
#
# Es idempotente: se puede correr varias veces; lo que ya está instalado o
# creado se deja como está. Si los paquetes ya están instalados (la PC de
# Benji los tiene por el monitor), no pide sudo.
#
# Diferencia con el monitor: no usa el clúster de PostgreSQL del sistema ni
# los servicios de Redis y nginx. Crea un directorio de datos propio
# (PG_DATA_DIR, puerto 5433) que se maneja con pg_ctl (como `postgres` si se
# corre como root, como en la WSL de Benji; si no, con el propio usuario),
# para que el `make down` del monitor no lo apague (ver servicios.sh).
#
# Qué NO hace: no instala las dependencias del frontend (`make bootstrap` las
# instala aparte, con el npm de Windows en WSL), no arranca la API (eso es
# `make up`) y no borra datos existentes.

set -euo pipefail

# --- Constantes ----------------------------------------------------------------

# Versión de uv fijada, la misma del monitor de noticias.
readonly UV_VERSION=0.12.24
# Versión de Python que exige CLAUDE.md §6.1.
readonly PYTHON_VERSION=3.12
# Paquetes de Ubuntu que se necesitan. postgresql-16 trae initdb y pg_ctl en
# PG_BIN_DIR; no se instala PostGIS porque el módulo no hace consultas
# espaciales (especificación, sección 5.4). Pango y HarfBuzz: WeasyPrint 70
# dibuja con ellos el texto del reporte PDF (ADR-0005; Pango >= 1.44), los
# mismos paquetes que instala el monitor. La VM (F5) los necesita igual.
readonly PAQUETES=(curl ca-certificates make "postgresql-16" redis-server nginx
  libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0)

# Mensajes, como_root, esperar_listo, cargar_env, ROOT_DIR, UV_BIN y carpetas.
# shellcheck source=scripts/dev/comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/comun.sh"

# --- Pasos ---------------------------------------------------------------------

verificar_sistema() {
  paso "Verificando el sistema"
  [[ -r /etc/os-release ]] || fallo "No se encontró /etc/os-release; ¿esto es Ubuntu?"
  # shellcheck disable=SC1091
  . /etc/os-release
  [[ "${ID}" == "ubuntu" ]] || fallo "Este script es para Ubuntu; se detectó: ${ID}"
  ok "${PRETTY_NAME} (${VERSION_CODENAME})"
}

instalar_paquetes() {
  paso "Revisando PostgreSQL ${PG_MAJOR}, Redis y nginx"
  local faltan=() paquete
  for paquete in "${PAQUETES[@]}"; do
    dpkg-query -W -f='${Status}' "${paquete}" 2>/dev/null | grep -q "install ok installed" \
      || faltan+=("${paquete}")
  done
  if ((${#faltan[@]} > 0)); then
    # postgresql-16 viene del repositorio oficial de PostgreSQL (PGDG). Si no
    # está configurado, `make bootstrap` del monitor lo configura; este
    # módulo no lo duplica.
    aviso "Faltan: ${faltan[*]}. Se instalan con apt (pide sudo)."
    export DEBIAN_FRONTEND=noninteractive
    como_root apt-get update -qq
    como_root apt-get install -y -qq "${faltan[@]}" >/dev/null
  fi
  [[ -x "${PG_BIN_DIR}/initdb" ]] || fallo "No se encontró ${PG_BIN_DIR}/initdb."
  ok "postgresql-${PG_MAJOR} $(dpkg-query -W -f='${Version}' "postgresql-${PG_MAJOR}")"
  ok "redis-server $(dpkg-query -W -f='${Version}' redis-server)"
  ok "nginx $(dpkg-query -W -f='${Version}' nginx)"
}

instalar_uv_y_python() {
  paso "Instalando uv ${UV_VERSION} y Python ${PYTHON_VERSION}"
  if [[ -x "${UV_BIN}" ]] && "${UV_BIN}" --version | grep -q " ${UV_VERSION}"; then
    ok "uv ${UV_VERSION} ya instalado"
  else
    # Instalador oficial con versión fijada en la URL, según
    # https://docs.astral.sh/uv/getting-started/installation/
    # UV_NO_MODIFY_PATH evita que toque los archivos de perfil de la shell.
    curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" | env UV_NO_MODIFY_PATH=1 sh >/dev/null
    ok "$("${UV_BIN}" --version)"
  fi
  "${UV_BIN}" python install "${PYTHON_VERSION}" >/dev/null 2>&1
  ok "$("$("${UV_BIN}" python find "${PYTHON_VERSION}")" --version)"
}

instalar_dependencias_python() {
  paso "Instalando dependencias de Python (versiones exactas de backend/uv.lock)"
  (cd "${ROOT_DIR}/backend" && "${UV_BIN}" sync --frozen --python "${PYTHON_VERSION}" --quiet)
  ok "Entorno virtual en ${UV_PROJECT_ENVIRONMENT}"
}

crear_directorio_de_datos() {
  paso "Directorio de datos propio de PostgreSQL"
  if [[ -f "${PG_DATA_DIR}/PG_VERSION" ]]; then
    ok "Ya existía ${PG_DATA_DIR}"
    return
  fi
  preparar_carpetas
  # El superusuario del directorio es su dueño de Linux (`postgres` si se
  # corre como root): entra por el socket de PG_RUN_DIR sin contraseña
  # (`peer`). La aplicación entra por TCP con su propio usuario y contraseña
  # (scram-sha-256).
  como_dueno_pg "${PG_BIN_DIR}/initdb" -D "${PG_DATA_DIR}" \
    --auth-local=peer --auth-host=scram-sha-256 --encoding=UTF8 --locale=C.UTF-8 >/dev/null
  ok "Creado ${PG_DATA_DIR}"
}

arrancar_postgres_temporal() {
  # Se arranca solo para crear el usuario y las bases; servicios.sh lo
  # arranca de verdad con los mismos parámetros.
  if como_dueno_pg "${PG_BIN_DIR}/pg_ctl" -D "${PG_DATA_DIR}" status >/dev/null 2>&1; then
    return
  fi
  como_dueno_pg "${PG_BIN_DIR}/pg_ctl" -D "${PG_DATA_DIR}" -l "${PG_RUN_DIR}/postgres.log" -w \
    -o "-p ${POSTGRES_PORT} -c listen_addresses=127.0.0.1 -k ${PG_RUN_DIR}" start >/dev/null
  PG_ARRANCADO_AQUI=si
}

crear_usuario_y_bases() {
  paso "Creando usuario y bases de datos del módulo"
  arrancar_postgres_temporal
  # El usuario de la aplicación NO es superusuario: un superusuario se salta la
  # seguridad por filas que usan las tablas de acceso copiadas del monitor.
  # Variables de psql (:'nombre') para citar los valores de forma segura.
  como_dueno_pg psql -X -q -v ON_ERROR_STOP=1 -h "${PG_RUN_DIR}" -p "${POSTGRES_PORT}" -d postgres \
    -v db_user="${POSTGRES_USER}" -v db_password="${POSTGRES_PASSWORD}" \
    -v db_name="${POSTGRES_DB}" -v db_test_name="${POSTGRES_TEST_DB}" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER PASSWORD %L', :'db_user', :'db_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'db_user') \gexec
-- Se reasigna siempre para que la contraseña coincida con la de .env.
SELECT format('ALTER ROLE %I PASSWORD %L', :'db_user', :'db_password') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'db_name', :'db_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'db_test_name', :'db_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_test_name') \gexec
SQL
  ok "Usuario ${POSTGRES_USER}; bases ${POSTGRES_DB} y ${POSTGRES_TEST_DB} (puerto ${POSTGRES_PORT})"
  if [[ "${PG_ARRANCADO_AQUI:-no}" == si ]]; then
    como_dueno_pg "${PG_BIN_DIR}/pg_ctl" -D "${PG_DATA_DIR}" -w stop >/dev/null
  fi
}

resumen() {
  paso "Listo"
  ok "$("${PG_BIN_DIR}/postgres" --version)"
  ok "$(redis-server --version | cut -d' ' -f1-3)"
  ok "$(nginx -v 2>&1)"
  ok "$("${UV_BIN}" --version)"
  ok "Siguiente paso: wsl make up"
}

main() {
  verificar_sistema
  cargar_env
  ok ".env cargado"
  instalar_paquetes
  instalar_uv_y_python
  instalar_dependencias_python
  crear_directorio_de_datos
  crear_usuario_y_bases
  resumen
}

main "$@"
