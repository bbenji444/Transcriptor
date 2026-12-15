#!/usr/bin/env bash
# Actualiza el transcriptor en el servidor con lo último de GitHub (rama main).
#
# Quién lo usa: una persona, a mano, cuando Benji aprueba un despliegue
# (CLAUDE.md §3): make actualizar (o bash scripts/servidor/actualizar.sh)
# A diferencia del monitor, no hay temporizador que lo corra solo: igual que
# el localizador, lo que llega a la VM lo decide Benji.
#
# Qué hace, solo si hay commits nuevos:
#   1. si hay audios transcribiéndose o analizándose, no hace nada (al
#      reiniciar, el trabajador los regresaría a la cola y se repetirían);
#   2. respalda la base (make db-dump) antes de migrar;
#   3. baja el código (git merge --ff-only, nunca reescribe nada);
#   4. instala dependencias si cambiaron (uv.lock, package-lock.json);
#   5. compila la pantalla en una carpeta aparte y la cambia de golpe, para
#      que nunca quede sin página;
#   6. aplica migraciones y reinicia el transcriptor;
#   7. revisa /health. Si falla, regresa al código anterior y reinicia.
#
# Qué NO hace: no instala programas del sistema (eso pide contraseña:
# make bootstrap) ni deshace migraciones al regresar (para eso está el
# respaldo del paso 2).

set -euo pipefail

# shellcheck source=scripts/dev/comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/../dev/comun.sh"

# Rama que se publica en el servidor: main, la de cada fase cerrada con su
# tag (CLAUDE.md §4.1). Se puede cambiar con DEPLOY_BRANCH en .env.
readonly DEFAULT_BRANCH="main"
readonly LOCK_FILE="${RUN_DIR}/actualizar.lock"
# Tras reiniciar, la API y el trabajador tardan en cargar (servicios.sh espera
# hasta 90 s a cada uno); se da margen para el arranque completo.
readonly HEALTH_TIMEOUT_SECONDS=180

marca() { printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

audios_en_marcha() {
  local n
  n="$(PGPASSWORD="${POSTGRES_PASSWORD}" psql -X -qtA -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" \
    -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" \
    -c "SELECT count(*) FROM audios WHERE status IN ('transcribing', 'diarizing', 'analyzing')" 2>/dev/null || echo 0)"
  [[ "${n}" != "0" ]]
}

transcriptor_sano() {
  local i
  for ((i = 0; i < HEALTH_TIMEOUT_SECONDS / 5; i++)); do
    if curl -fsS --max-time 10 "http://127.0.0.1:${API_PORT}/api/v1/health" 2>/dev/null \
      | grep -q '^{"status": *"ok"'; then
      return 0
    fi
    sleep 5
  done
  return 1
}

compilar_frontend() {
  # Se compila en dist.nuevo y luego se cambia por dist: nginx nunca ve la
  # carpeta a medias.
  (cd "${ROOT_DIR}/frontend" && npm_cmd run build -- --outDir dist.nuevo --emptyOutDir >/dev/null)
  rm -rf "${ROOT_DIR}/frontend/dist.viejo"
  [[ -d "${ROOT_DIR}/frontend/dist" ]] && mv "${ROOT_DIR}/frontend/dist" "${ROOT_DIR}/frontend/dist.viejo"
  mv "${ROOT_DIR}/frontend/dist.nuevo" "${ROOT_DIR}/frontend/dist"
}

main() {
  [[ ${EUID} -ne 0 ]] || fallo "Córrelo con el usuario del transcriptor, no como root."
  mkdir -p "${RUN_DIR}"
  exec 9>"${LOCK_FILE}"
  flock -n 9 || fallo "Otra actualización sigue en curso."
  cargar_env >/dev/null
  local branch="${DEPLOY_BRANCH:-${DEFAULT_BRANCH}}"
  cd "${ROOT_DIR}"

  git fetch -q origin "${branch}"
  local viejo nuevo
  viejo="$(git rev-parse HEAD)"
  nuevo="$(git rev-parse "origin/${branch}")"
  if [[ "${viejo}" == "${nuevo}" ]]; then
    marca "Ya está en ${viejo:0:7}: nada que actualizar."
    exit 0
  fi

  if audios_en_marcha; then
    marca "Hay audios transcribiéndose: vuelve a correrlo cuando terminen."
    exit 1
  fi

  marca "Respaldando la base antes de migrar"
  make -s db-dump

  marca "Actualizando ${viejo:0:7} → ${nuevo:0:7} ($(git log -1 --format=%s "${nuevo}"))"
  git merge -q --ff-only "origin/${branch}"
  local cambios
  cambios="$(git diff --name-only "${viejo}" "${nuevo}")"

  if grep -q '^backend/uv.lock$' <<<"${cambios}"; then
    marca "Dependencias de Python nuevas"
    local extra=()
    [[ "${TRANSCRIBER:-fixture}" == "whisper_local" ]] && extra=(--extra whisper)
    (cd backend && "${UV_BIN}" sync --frozen --quiet "${extra[@]}")
  fi
  if grep -q '^frontend/package-lock.json$' <<<"${cambios}"; then
    marca "Dependencias del frontend nuevas"
    (cd frontend && npm_cmd ci --no-fund --no-audit --silent)
  fi
  if grep -q '^frontend/' <<<"${cambios}"; then
    marca "Compilando la pantalla"
    compilar_frontend
  fi
  (cd backend && "${UV_BIN}" run --frozen alembic upgrade head >/dev/null)
  sudo -n /usr/bin/systemctl restart transcriptor

  if transcriptor_sano; then
    marca "Listo: el transcriptor corre ${nuevo:0:7}."
    return
  fi

  marca "ERROR: /health no respondió tras actualizar. Se regresa a ${viejo:0:7}."
  git reset -q --hard "${viejo}"
  if grep -q '^frontend/' <<<"${cambios}" && [[ -d frontend/dist.viejo ]]; then
    rm -rf frontend/dist && mv frontend/dist.viejo frontend/dist
  fi
  sudo -n /usr/bin/systemctl restart transcriptor
  transcriptor_sano && marca "Regresó a ${viejo:0:7} y responde." || marca "ERROR: tampoco responde ${viejo:0:7}; revisar a mano."
  exit 1
}

main "$@"
