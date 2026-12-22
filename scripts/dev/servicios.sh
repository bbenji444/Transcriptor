#!/usr/bin/env bash
# Arranca, detiene y muestra el estado de los procesos del módulo en WSL:
# PostgreSQL, Redis, la API (uvicorn), el trabajador de la cola y nginx.
#
# Diferencia con el monitor de noticias (de donde viene este script): aquí
# NO se usan los servicios del sistema (`service postgresql|redis-server|nginx`).
# El `make down` del monitor los apaga, y se llevaría entre las patas a este
# módulo. Cada pieza es un proceso propio, sin `service` ni sudo (ver las
# carpetas y el dueño de PostgreSQL en comun.sh):
# - PostgreSQL: directorio de datos PG_DATA_DIR, manejado con pg_ctl;
# - Redis: redis-server con la configuración que genera este script;
# - nginx: un proceso maestro propio con su propio nginx.conf y PID;
# - la API: uvicorn con archivo de PID, igual que en el monitor;
# - el trabajador (python -m app.worker, F3): transcribe los audios de la
#   cola, también con archivo de PID.
# Así los dos proyectos corren a la vez y se apagan por separado.
#
# Estas variables del .env cambian el comportamiento:
# - POSTGRES_PORT, REDIS_URL, API_PORT y NGINX_LISTEN: puertos propios (no los
#   del monitor: 5432, 6379, 8000 y 8080, ni los del localizador: 5433, 6380,
#   8001 y 8081).
# - API_RELOAD=false: la API no se reinicia sola al cambiar el código.
# - NGINX_SENDFILE=on: nginx manda los archivos sin copiarlos (en WSL, off).
# - AUDIO_DIR: dónde se guardan los audios cifrados (si no se dice, en la
#   carpeta de datos del módulo); AUDIO_MAX_MB: el tope de subida de nginx.
# - ORACULO_GATEWAY_IPS y GATEWAY_ONLY: el gateway de Oráculo, como en el monitor.
#
# Quién lo usa: `make up`, `make down`, `make status` y `make logs`.
# Uso directo: bash scripts/dev/servicios.sh {up|down|status|logs}
#
# Qué NO hace: no instala nada ni crea la base (eso es `make bootstrap`) ni
# aplica migraciones (eso es `make migrate`).

set -euo pipefail

# shellcheck source=scripts/dev/comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/comun.sh"

readonly BACKEND_DIR="${ROOT_DIR}/backend"
# Configuraciones de nginx generadas en cada arranque (con rutas y puertos ya
# puestos) y sus carpetas temporales: nginx sin root no puede usar las del
# sistema en /var/lib/nginx.
readonly NGINX_DIR="${RUN_DIR}/nginx"
readonly REDIS_CONF="${RUN_DIR}/redis.conf"
# La API tarda más en arrancar cuando Ubuntu acaba de encender (Python lee sus
# librerías por primera vez): medido por el monitor, 15 s no alcanzaron tras
# un `wsl --shutdown`.
readonly APP_READY_TIMEOUT_SECONDS=90
# Segundos que se espera a que un proceso termine con SIGTERM antes de forzarlo.
# Si el trabajador estaba a media transcripción, el audio regresa a la cola
# cuando vuelve a arrancar (app/worker.py).
readonly STOP_GRACE_SECONDS=10
# Tope de subida de nginx: AUDIO_MAX_MB (100 si no se dice, el de
# app/core/config.py) más una holgura para que el mensaje claro lo dé la API.
readonly AUDIO_MB_DEFECTO=100
readonly AUDIO_MB_HOLGURA=10

# Los audios cifrados (ADR-0004): en la carpeta de datos del módulo si el .env
# no dice otra cosa. 700: solo el usuario del módulo entra.
preparar_audios() {
  export AUDIO_DIR="${AUDIO_DIR:-${DATA_DIR}/audios}"
  install -d -m 0700 "${AUDIO_DIR}"
}

# --- Puertos -------------------------------------------------------------------

# Los toma del .env ya cargado. REDIS_URL es la fuente de verdad del puerto de
# Redis (la usa la API); aquí solo se lee de ella.
puertos() {
  REDIS_PORT="$(sed -E 's#^redis://[^:/]+:([0-9]+).*#\1#' <<<"${REDIS_URL}")"
  [[ "${REDIS_PORT}" =~ ^[0-9]+$ ]] || fallo "REDIS_URL debe llevar el puerto (redis://127.0.0.1:6381/0)."
  NGINX_LISTEN="${NGINX_LISTEN:-127.0.0.1:8082}"
  # El primer puerto de NGINX_LISTEN es el que se consulta en status.
  NGINX_PORT="$(awk '{print $1}' <<<"${NGINX_LISTEN}" | sed -E 's/.*:([0-9]+)$/\1/')"
}

# --- Procesos con archivo de PID (API y trabajador) ----------------------------

pid_vivo() {
  local pid_file="$1"
  [[ -f "${pid_file}" ]] && kill -0 "$(cat "${pid_file}")" 2>/dev/null
}

arrancar_proceso() {
  local nombre="$1"; shift
  local pid_file="${RUN_DIR}/${nombre}.pid"
  local log_file="${RUN_DIR}/${nombre}.log"
  if pid_vivo "${pid_file}"; then
    ok "${nombre} ya estaba corriendo (PID $(cat "${pid_file}"))"
    return
  fi
  rm -f "${pid_file}"
  # setsid crea una sesión nueva: el proceso sigue vivo aunque se cierre la
  # terminal y queda como líder de su grupo, para detenerlo junto con sus
  # hijos. El propio proceso escribe su PID ($$) y luego se reemplaza (exec)
  # por el comando real: con $! se guardaba un proceso intermedio (lo midió
  # el monitor: PID guardado 10869, real 10871).
  (
    cd "${BACKEND_DIR}" || exit 1
    exec setsid bash -c 'echo $$ > "$0"; exec "$@"' "${pid_file}" "$@"
  ) >"${log_file}" 2>&1 </dev/null &
  esperar_listo "El PID de ${nombre}" test -s "${pid_file}"
  ok "${nombre} arrancado (PID $(cat "${pid_file}"), log en ${log_file})"
}

detener_proceso() {
  local nombre="$1"
  local pid_file="${RUN_DIR}/${nombre}.pid"
  if ! pid_vivo "${pid_file}"; then
    rm -f "${pid_file}"
    ok "${nombre} no estaba corriendo"
    return
  fi
  local pid
  pid="$(cat "${pid_file}")"
  # Se detiene el grupo completo (setsid) para incluir el recargador de uvicorn.
  kill -TERM -- "-${pid}" 2>/dev/null || true
  local i
  for ((i = 0; i < STOP_GRACE_SECONDS * 2; i++)); do
    kill -0 "${pid}" 2>/dev/null || break
    sleep 0.5
  done
  if kill -0 "${pid}" 2>/dev/null; then
    kill -KILL -- "-${pid}" 2>/dev/null || true
    aviso "${nombre} no terminó a tiempo; se forzó el cierre"
  fi
  rm -f "${pid_file}"
  ok "${nombre} detenido"
}

# --- PostgreSQL propio ---------------------------------------------------------

pg_ctl_propio() {
  como_dueno_pg "${PG_BIN_DIR}/pg_ctl" -D "${PG_DATA_DIR}" "$@"
}

arrancar_postgres() {
  [[ -f "${PG_DATA_DIR}/PG_VERSION" ]] || fallo "No existe ${PG_DATA_DIR}. Ejecuta primero: wsl make bootstrap"
  if pg_ctl_propio status >/dev/null 2>&1; then
    ok "PostgreSQL ya estaba corriendo"
    return
  fi
  # Solo en 127.0.0.1 y con su socket en PG_RUN_DIR: /var/run/postgresql es
  # del clúster del sistema (el del monitor).
  pg_ctl_propio -l "${PG_RUN_DIR}/postgres.log" -w \
    -o "-p ${POSTGRES_PORT} -c listen_addresses=127.0.0.1 -k ${PG_RUN_DIR}" start >/dev/null
  esperar_listo "PostgreSQL" pg_isready -q -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}"
  ok "PostgreSQL listo (puerto ${POSTGRES_PORT})"
}

detener_postgres() {
  if pg_ctl_propio status >/dev/null 2>&1; then
    # fast: corta las conexiones abiertas y cierra limpio, sin esperar a que
    # cada cliente se desconecte por su cuenta.
    pg_ctl_propio -w -m fast stop >/dev/null
  fi
  ok "PostgreSQL detenido"
}

# --- Redis propio --------------------------------------------------------------

arrancar_redis() {
  if redis-cli -p "${REDIS_PORT}" ping >/dev/null 2>&1; then
    ok "Redis ya estaba corriendo"
    return
  fi
  mkdir -p "${REDIS_DATA_DIR}"
  # Se regenera en cada arranque. Solo escucha en la propia máquina. Los
  # contadores del freno de llaves y las sesiones además llevan el prefijo
  # transcriptor: (adapters/cache/redis_sessions.py).
  cat > "${REDIS_CONF}" <<EOF
port ${REDIS_PORT}
bind 127.0.0.1
daemonize yes
pidfile ${RUN_DIR}/redis.pid
logfile ${RUN_DIR}/redis.log
dir ${REDIS_DATA_DIR}
EOF
  redis-server "${REDIS_CONF}"
  esperar_listo "Redis" redis-cli -p "${REDIS_PORT}" ping
  ok "Redis listo (puerto ${REDIS_PORT})"
}

detener_redis() {
  # nosave: lo que guarda (sesiones y contadores del freno) se puede perder
  # sin daño; sin esto, apagar escribe el volcado y tarda más.
  redis-cli -p "${REDIS_PORT}" shutdown nosave >/dev/null 2>&1 || true
  ok "Redis detenido"
}

# --- nginx propio --------------------------------------------------------------

# Una IP o red (IPv4 o IPv6, con /máscara opcional). Se valida antes de
# meterla a la configuración de nginx para que un error en el .env no la
# rompa ni le agregue directivas.
readonly IP_O_RED_RE='^[0-9A-Fa-f:.]+(/[0-9]{1,3})?$'

nginx_propio() {
  # -e: el log de errores de arranque; sin él nginx intenta abrir
  # /var/log/nginx/error.log, que es de root, antes de leer la configuración.
  nginx -p "${NGINX_DIR}" -c "${NGINX_DIR}/nginx.conf" -e "${RUN_DIR}/nginx-error.log" "$@"
}

generar_nginx() {
  mkdir -p "${NGINX_DIR}/tmp"
  # NGINX_LISTEN admite varias direcciones separadas por espacio; cada una se
  # vuelve una línea `listen` en lugar de __LISTEN__.
  local listen_lines="" direccion
  for direccion in ${NGINX_LISTEN}; do
    listen_lines+="    listen ${direccion};"$'\n'
  done
  # Gateway de Oráculo: cada IP de ORACULO_GATEWAY_IPS se vuelve una entrada
  # de las listas de confianza y un set_real_ip_from. Sin IP, no se confía en
  # ningún X-Forwarded-For ni en ningún X-Oraculo-*. Ya validadas por
  # revisar_gateway.
  local geo_lines="" real_ip_lines="" ip
  for ip in ${ORACULO_GATEWAY_IPS:-}; do
    geo_lines+="    ${ip} 1;"$'\n'
    real_ip_lines+="    set_real_ip_from ${ip};"$'\n'
  done
  if [[ -n "${real_ip_lines}" ]]; then
    real_ip_lines+="    real_ip_header X-Forwarded-For;"$'\n'
  fi
  local plantilla
  for plantilla in nginx.conf transcriptor.conf proxy-api.conf encabezados-seguridad.conf; do
    LISTEN_LINES="${listen_lines}" GEO_LINES="${geo_lines}" REAL_IP_LINES="${real_ip_lines}" \
      awk -v root="${ROOT_DIR}" -v conf="${NGINX_DIR}" -v run="${RUN_DIR}" \
        -v api="${API_PORT}" -v sendfile="${NGINX_SENDFILE:-off}" -v only="${GATEWAY_ONLY:-no}"         -v audio_mb="$(( ${AUDIO_MAX_MB:-${AUDIO_MB_DEFECTO}} + AUDIO_MB_HOLGURA ))" '
      /^[[:space:]]*__LISTEN__[[:space:]]*$/ { printf "%s", ENVIRON["LISTEN_LINES"]; next }
      /^[[:space:]]*__GATEWAY_GEO__[[:space:]]*$/ { printf "%s", ENVIRON["GEO_LINES"]; next }
      /^[[:space:]]*__GATEWAY_REAL_IP__[[:space:]]*$/ { printf "%s", ENVIRON["REAL_IP_LINES"]; next }
      {
        gsub(/__PROJECT_ROOT__/, root); gsub(/__CONF_DIR__/, conf); gsub(/__RUN_DIR__/, run)
        gsub(/__API_PORT__/, api); gsub(/__SENDFILE__/, sendfile); gsub(/__GATEWAY_ONLY__/, only)
        gsub(/__AUDIO_BODY_MB__/, audio_mb)
        print
      }
    ' "${ROOT_DIR}/nginx/${plantilla}.template" > "${NGINX_DIR}/${plantilla}"
  done
  nginx_propio -t -q || fallo "La configuración de nginx tiene errores (ver arriba)."
}

arrancar_nginx() {
  generar_nginx
  if pid_vivo "${RUN_DIR}/nginx.pid"; then
    nginx_propio -s reload
    ok "nginx recargó su configuración"
  else
    nginx_propio
  fi
  esperar_listo "nginx" curl -fsS -o /dev/null "http://127.0.0.1:${NGINX_PORT}/"
  ok "nginx sirviendo en ${NGINX_LISTEN}"
}

detener_nginx() {
  if pid_vivo "${RUN_DIR}/nginx.pid"; then
    # Se lee antes de pedir el cierre: nginx borra su archivo de PID al salir.
    local pid
    pid="$(cat "${RUN_DIR}/nginx.pid")"
    # quit: termina de atender lo que tenga en curso y luego se cierra.
    nginx_propio -s quit
    esperar_listo "El cierre de nginx" bash -c "! kill -0 ${pid} 2>/dev/null"
  fi
  ok "nginx detenido"
}

# --- Revisiones antes de arrancar ----------------------------------------------

# Las variables del gateway se revisan antes de arrancar nada: si fallaran
# hasta generar nginx, la API ya estaría corriendo con la configuración vieja.
revisar_gateway() {
  local ip hay_ip=no
  for ip in ${ORACULO_GATEWAY_IPS:-}; do
    [[ "${ip}" =~ ${IP_O_RED_RE} ]] || fallo "ORACULO_GATEWAY_IPS tiene un valor que no es IP: ${ip}"
    hay_ip=si
  done
  case "${GATEWAY_ONLY:-no}" in
    si) [[ "${hay_ip}" == si ]] || fallo "GATEWAY_ONLY=si necesita ORACULO_GATEWAY_IPS: sin ellas nadie podría entrar." ;;
    no) ;;
    *) fallo "GATEWAY_ONLY debe ser 'si' o 'no' (vale '${GATEWAY_ONLY}')." ;;
  esac
}

# Si nginx escucha fuera de la propia máquina, la API no puede quedar en
# AUTH_MODE=dev: ahí entra cualquiera como superusuario, sin llave.
revisar_candado() {
  local direccion
  [[ "${AUTH_MODE:-keys}" == "dev" ]] || return 0
  for direccion in ${NGINX_LISTEN}; do
    case "${direccion}" in
      127.0.0.1:* | localhost:* | "[::1]:"*) ;;
      *) fallo "AUTH_MODE=dev deja entrar a cualquiera sin llave y nginx escucha en ${direccion}. Pon AUTH_MODE=keys en .env (o NGINX_LISTEN=127.0.0.1:${NGINX_PORT})." ;;
    esac
  done
}

# --- Comandos ------------------------------------------------------------------

cmd_up() {
  cargar_env
  puertos
  revisar_candado
  revisar_gateway
  preparar_carpetas
  preparar_audios
  [[ -x "${UV_BIN}" ]] || fallo "No se encontró uv. Ejecuta primero: wsl make bootstrap"

  paso "Base de datos y Redis (procesos propios)"
  arrancar_postgres
  arrancar_redis

  paso "API"
  # En desarrollo, --reload reinicia la API al guardar código. En /mnt/d no
  # llegan avisos de cambios de archivos desde Windows, así que watchfiles
  # revisa por sondeo. En el servidor (API_RELOAD=false) la API queda fija.
  local reload_args=()
  if [[ "${API_RELOAD:-true}" == "true" ]]; then
    reload_args=(--reload --reload-dir app)
  fi
  arrancar_proceso api env WATCHFILES_FORCE_POLLING=true \
    "${UV_BIN}" run --frozen uvicorn app.main:app \
    --host 127.0.0.1 --port "${API_PORT}" "${reload_args[@]}" --no-access-log
  LIMITE_ESPERA="${APP_READY_TIMEOUT_SECONDS}" esperar_listo "La API" \
    curl -fsS -o /dev/null "http://127.0.0.1:${API_PORT}/api/v1/health"
  ok "API respondiendo en el puerto ${API_PORT}"

  paso "Trabajador de la cola de audios"
  # Sin --reload: si cambia el código, make down y make up. Corre con el
  # mismo .env que la API (motor, llaves, AUDIO_KEY y AUDIO_DIR). Con Whisper
  # local, uv instala su extra (faster-whisper) si falta.
  local extra=()
  if [[ "${TRANSCRIBER:-fixture}" == "whisper_local" || "${TRANSCRIBER_FALLBACK:-}" == "whisper_local" ]]; then
    extra=(--extra whisper)
  fi
  arrancar_proceso worker "${UV_BIN}" run --frozen "${extra[@]}" python -m app.worker
  LIMITE_ESPERA="${APP_READY_TIMEOUT_SECONDS}" esperar_listo "El trabajador" \
    grep -q "Trabajador listo" "${RUN_DIR}/worker.log"
  ok "Trabajador atendiendo la cola (TRANSCRIBER=${TRANSCRIBER:-fixture})"

  paso "nginx (proceso propio)"
  if [[ ! -f "${ROOT_DIR}/frontend/dist/index.html" ]]; then
    aviso "No existe frontend/dist: se compila el frontend."
    (cd "${ROOT_DIR}/frontend" && npm_cmd run build >/dev/null) \
      || fallo "No se pudo compilar el frontend. ¿Corriste 'wsl make bootstrap'?"
  fi
  arrancar_nginx

  cmd_status
}

cmd_down() {
  cargar_env
  puertos
  paso "Deteniendo los procesos del módulo (los del monitor no se tocan)"
  detener_proceso api
  detener_proceso worker
  detener_nginx
  detener_redis
  detener_postgres
}

linea_estado() {
  local nombre="$1" vivo="$2" extra="$3"
  if [[ "${vivo}" == "si" ]]; then ok "${nombre}: corriendo ${extra}"; else aviso "${nombre}: detenido"; fi
}

cmd_status() {
  cargar_env
  puertos
  preparar_carpetas
  paso "Estado de los procesos del módulo"
  linea_estado "PostgreSQL" "$(pg_ctl_propio status >/dev/null 2>&1 && echo si || echo no)" "(puerto ${POSTGRES_PORT})"
  linea_estado "Redis" "$(redis-cli -p "${REDIS_PORT}" ping >/dev/null 2>&1 && echo si || echo no)" "(puerto ${REDIS_PORT})"
  linea_estado "API" "$(pid_vivo "${RUN_DIR}/api.pid" && echo si || echo no)" "(PID $(cat "${RUN_DIR}/api.pid" 2>/dev/null || echo -), puerto ${API_PORT})"
  linea_estado "Trabajador" "$(pid_vivo "${RUN_DIR}/worker.pid" && echo si || echo no)" "(PID $(cat "${RUN_DIR}/worker.pid" 2>/dev/null || echo -), TRANSCRIBER=${TRANSCRIBER:-fixture})"
  linea_estado "nginx" "$(pid_vivo "${RUN_DIR}/nginx.pid" && echo si || echo no)" "(PID $(cat "${RUN_DIR}/nginx.pid" 2>/dev/null || echo -), ${NGINX_LISTEN})"

  paso "Puertos escuchando"
  ss -ltnH "( sport = :${POSTGRES_PORT} or sport = :${REDIS_PORT} or sport = :${API_PORT} or sport = :${NGINX_PORT} )" \
    | awk '{print "    " $4}' | sort -u

  paso "GET /api/v1/health (a través de nginx)"
  local codigo
  # Se borra la respuesta anterior: si esta petición falla, no debe mostrarse
  # un estado viejo como si fuera el actual.
  rm -f "${RUN_DIR}/health.json"
  codigo="$(curl -s -o "${RUN_DIR}/health.json" -w '%{http_code}' "http://127.0.0.1:${NGINX_PORT}/api/v1/health" || true)"
  echo "    HTTP ${codigo}"
  if [[ -s "${RUN_DIR}/health.json" ]]; then
    "${UV_BIN}" run --frozen --project "${BACKEND_DIR}" python -m json.tool --no-ensure-ascii \
      "${RUN_DIR}/health.json" | sed 's/^/    /'
  fi
}

cmd_logs() {
  preparar_carpetas
  tail -n 30 -F "${RUN_DIR}"/api.log "${RUN_DIR}"/worker.log "${RUN_DIR}"/nginx-error.log "${PG_RUN_DIR}"/postgres.log "${RUN_DIR}"/redis.log
}

case "${1:-}" in
  up) cmd_up ;;
  down) cmd_down ;;
  status) cmd_status ;;
  logs) cmd_logs ;;
  *) echo "Uso: $0 {up|down|status|logs}" >&2; exit 2 ;;
esac
