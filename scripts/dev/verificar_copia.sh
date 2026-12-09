#!/usr/bin/env bash
# Comprueba que las piezas copiadas del monitor siguen como dice el inventario
# (docs/piezas-del-monitor.md, ADR-0001).
#
# Por cada archivo del inventario:
# - si la columna «Adaptación» está vacía, su SHA-256 actual debe coincidir con
#   la huella «Local» (nadie lo cambió sin anotarlo);
# - si el monitor está a un lado, el blob del commit de origen debe coincidir
#   con la huella «Origen» (el inventario no miente sobre de dónde vino).
#
# Quién lo usa: `make verificar-copia`, al cerrar cada fase.
#
# Qué NO hace: no modifica nada, ni aquí ni en el monitor (solo `git cat-file`).

set -euo pipefail

# shellcheck source=scripts/dev/comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/comun.sh"

readonly INVENTARIO="${ROOT_DIR}/docs/piezas-del-monitor.md"
readonly MONITOR="${MONITOR_DIR:-${ROOT_DIR}/../monitor-noticias}"
# Commit del que salió la copia inicial (ADR-0001).
readonly COMMIT_ORIGEN="a745797"
# Se comparan las primeras 12 cifras del SHA-256, las que guarda el inventario.
readonly HUELLA_CIFRAS=12

huella() { sha256sum | cut -c1-"${HUELLA_CIFRAS}"; }

paso "Revisando ${INVENTARIO}"
iguales=0; adaptados=0; errores=0
hay_monitor=no
git -C "${MONITOR}" cat-file -e "${COMMIT_ORIGEN}^{commit}" 2>/dev/null && hay_monitor=si
while IFS='|' read -r _ archivo origen local _ adaptacion _; do
  archivo="$(tr -d ' `' <<<"${archivo}")"; origen="$(tr -d ' `' <<<"${origen}")"
  local_h="$(tr -d ' `' <<<"${local}")"; adaptacion="$(sed 's/^ *//; s/ *$//' <<<"${adaptacion}")"
  [[ -n "${archivo}" && "${archivo}" != Archivo && "${archivo}" != ---* ]] || continue
  if [[ "${hay_monitor}" == si ]]; then
    actual_origen="$(git -C "${MONITOR}" cat-file blob "${COMMIT_ORIGEN}:${archivo}" | huella)"
    if [[ "${actual_origen}" != "${origen}" ]]; then
      aviso "Origen distinto: ${archivo}"; errores=$((errores + 1)); continue
    fi
  fi
  if [[ -n "${adaptacion}" ]]; then
    adaptados=$((adaptados + 1)); continue
  fi
  if [[ ! -f "${ROOT_DIR}/${archivo}" ]]; then
    aviso "Falta: ${archivo}"; errores=$((errores + 1)); continue
  fi
  if [[ "$(huella < "${ROOT_DIR}/${archivo}")" != "${local_h}" ]]; then
    aviso "Cambió sin anotarse en «Adaptación»: ${archivo}"; errores=$((errores + 1)); continue
  fi
  iguales=$((iguales + 1))
# Solo las filas de la sección «Archivos»; las otras tablas son explicaciones.
done < <(awk '/^### Archivos/ { dentro = 1; next } /^#/ { dentro = 0 } dentro && /^\| `/' "${INVENTARIO}")
ok "Sin cambios: ${iguales}. Adaptados (anotados): ${adaptados}."
[[ "${hay_monitor}" == si ]] && ok "Huellas de origen comprobadas contra monitor-noticias@${COMMIT_ORIGEN}." \
  || aviso "No se encontró el monitor: solo se revisaron las huellas locales."
((errores == 0)) || fallo "${errores} archivo(s) no coinciden con el inventario."
