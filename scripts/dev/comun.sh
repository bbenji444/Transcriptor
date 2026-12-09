#!/usr/bin/env bash
# Utilidades compartidas por los scripts de desarrollo en WSL y del servidor
# (la futura VM de Proxmox, F5): mensajes, ejecución como root,
# espera de servicios, el npm que toca, carga de .env y las carpetas de los
# procesos propios del módulo (PostgreSQL, Redis y nginx, ver servicios.sh).
#
# Quién lo usa: instalar_wsl.sh, servicios.sh y base_datos.sh, con
#   source "$(dirname "${BASH_SOURCE[0]}")/comun.sh"
#
# Qué NO hace: no ejecuta nada por sí solo; solo define funciones y
# constantes.

# `service ... start` regresa antes de que el servicio acepte conexiones
# (medido: Redis tardó ~0.3 s). Se espera hasta este límite antes de fallar.
readonly READY_TIMEOUT_SECONDS=15

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT_DIR
readonly UV_BIN="${HOME}/.local/bin/uv"
# El entorno virtual vive en el disco de Linux y no en /mnt/d: leer miles de
# archivos pequeños a través de /mnt/d es lento (ADR-0006).
export UV_PROJECT_ENVIRONMENT="${HOME}/.venvs/transcriptor"

# Procesos propios (no los servicios del sistema): el `make down` del monitor
# de noticias hace `service postgresql|redis-server|nginx stop` y apagaría
# también a este módulo si compartieran servicio. Los datos viven en el disco
# de Linux; los PID, sockets, logs y configuraciones generadas, aparte.
#
# En la WSL de Benji el usuario por defecto es root, y PostgreSQL se niega a
# correr como root. Entonces el PostgreSQL propio corre con el usuario
# `postgres` del sistema (igual que el del monitor), pero con su propio
# directorio de datos y su propio puerto: `service postgresql stop` solo
# apaga los clústeres registrados en /etc/postgresql, y este no lo está.
# Las carpetas van en /var/lib/transcriptor porque `postgres` y los
# trabajadores de nginx no pueden entrar a /root. Con un usuario normal (la
# VM), todo corre con ese usuario y vive en su carpeta personal.
if [[ ${EUID} -eq 0 ]]; then
  readonly DATA_DIR="/var/lib/transcriptor"
  readonly RUN_DIR="${DATA_DIR}/run"
else
  readonly DATA_DIR="${XDG_DATA_HOME:-${HOME}/.local/share}/transcriptor"
  # PIDs y logs van en el disco de Linux y no en /mnt/d: leer un archivo de
  # /mnt/d justo después de escribirlo llegó a devolver basura binaria
  # (medido por el monitor con el kernel 5.10 de WSL).
  readonly RUN_DIR="${XDG_STATE_HOME:-${HOME}/.local/state}/transcriptor"
fi
readonly PG_DATA_DIR="${DATA_DIR}/pg"
# Socket y log de PostgreSQL: en una carpeta que su dueño pueda escribir.
readonly PG_RUN_DIR="${RUN_DIR}/postgres"
readonly REDIS_DATA_DIR="${DATA_DIR}/redis"
# Versión mayor de PostgreSQL de la especificación (sección 5.4); sus binarios
# de servidor (initdb, pg_ctl) no están en el PATH de Ubuntu.
readonly PG_MAJOR=16
readonly PG_BIN_DIR="/usr/lib/postgresql/${PG_MAJOR}/bin"

# Corre un comando como el dueño del PostgreSQL propio: `postgres` si somos
# root, nosotros mismos si no.
como_dueno_pg() {
  if [[ ${EUID} -eq 0 ]]; then runuser -u postgres -- "$@"; else "$@"; fi
}

# Crea las carpetas del módulo con los permisos que necesitan sus procesos.
preparar_carpetas() {
  # 755: `postgres` y los trabajadores de nginx necesitan atravesarlas.
  install -d -m 0755 "${DATA_DIR}" "${RUN_DIR}"
  if [[ ${EUID} -eq 0 ]]; then
    install -d -m 0700 -o postgres -g postgres "${PG_DATA_DIR}"
    install -d -m 0755 -o postgres -g postgres "${PG_RUN_DIR}"
  else
    install -d -m 0700 "${PG_DATA_DIR}"
    install -d -m 0755 "${PG_RUN_DIR}"
  fi
}

# En WSL el frontend usa el npm de Windows (sus dependencias se instalaron
# para Windows); en un Linux sin Windows, como la VM, el npm de Linux.
npm_cmd() {
  if command -v cmd.exe >/dev/null 2>&1; then cmd.exe /c npm "$@"; else npm "$@"; fi
}

paso() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
ok() { printf '    \033[32m✔\033[0m %s\n' "$*"; }
aviso() { printf '    \033[33m!\033[0m %s\n' "$*"; }
fallo() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

# Corre un comando como root: directo si ya somos root, con sudo si no.
como_root() {
  if [[ ${EUID} -eq 0 ]]; then "$@"; else sudo "$@"; fi
}

# Repite un comando cada medio segundo hasta que tenga éxito o se acabe el
# tiempo. Uso: esperar_listo "descripción" comando args...
# El límite se puede ampliar para un caso puntual con
#   LIMITE_ESPERA=<segundos> esperar_listo ...
esperar_listo() {
  local descripcion="$1"; shift
  local limite="${LIMITE_ESPERA:-${READY_TIMEOUT_SECONDS}}"
  local intentos=$((limite * 2))
  local i
  for ((i = 0; i < intentos; i++)); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 0.5
  done
  fallo "${descripcion} no estuvo listo en ${limite} s."
}

# Carga .env (o lo crea desde .env.example). Se quitan los \r por si alguien
# lo editó con un editor de Windows que guardó en CRLF.
cargar_env() {
  if [[ ! -f "${ROOT_DIR}/.env" ]]; then
    cp "${ROOT_DIR}/.env.example" "${ROOT_DIR}/.env"
    aviso "No existía .env: se creó a partir de .env.example."
  fi
  # Cuando el proyecto agrega variables a .env.example, un .env viejo no las
  # tiene y la aplicación no arranca. Se agregan las que falten con su valor
  # de ejemplo, sin tocar las que la persona ya configuró.
  local linea clave
  while IFS= read -r linea; do
    [[ "${linea}" =~ ^([A-Z][A-Z0-9_]*)= ]] || continue
    clave="${BASH_REMATCH[1]}"
    if ! grep -q "^${clave}=" "${ROOT_DIR}/.env"; then
      printf '%s\n' "${linea}" >> "${ROOT_DIR}/.env"
      aviso "Se agregó a .env la variable nueva ${clave}."
    fi
  done < <(tr -d '\r' < "${ROOT_DIR}/.env.example")
  generar_secretos_vacios
  set -a
  # shellcheck disable=SC1090  # la ruta se conoce solo en tiempo de ejecución
  source <(tr -d '\r' < "${ROOT_DIR}/.env")
  set +a
}

# Secretos que .env.example deja vacíos a propósito (nunca se escriben en el
# repositorio). Si en .env siguen vacíos, se genera un valor al azar y se
# guarda solo en .env. Cambiar POSTGRES_PASSWORD después obliga a correr
# `make bootstrap` otra vez para que la base la tome; cambiar AUDIO_KEY deja
# sin poder escuchar los audios ya guardados (ADR-0004).
readonly SECRETOS_GENERADOS=(POSTGRES_PASSWORD AUDIO_KEY)
# 32 bytes al azar en hexadecimal: 256 bits, sin caracteres que haya que
# escapar en una URL de conexión.
readonly SECRET_BYTES=32
generar_secretos_vacios() {
  local clave valor
  for clave in "${SECRETOS_GENERADOS[@]}"; do
    if grep -q "^${clave}=$" "${ROOT_DIR}/.env"; then
      valor="$(od -An -N"${SECRET_BYTES}" -tx1 /dev/urandom | tr -d ' \n')"
      sed -i "s/^${clave}=$/${clave}=${valor}/" "${ROOT_DIR}/.env"
      aviso "Se generó ${clave} al azar y se guardó solo en .env."
    fi
  done
}
