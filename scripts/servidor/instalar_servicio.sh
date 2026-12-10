#!/usr/bin/env bash
# Instala y habilita el servicio de systemd que levanta el transcriptor al
# encender el servidor (docs/despliegue-vm.md, paso 6).
#
# Quién lo usa: `make instalar-servicio`, una sola vez en la VM.
# También instala los permisos mínimos de administrador (solo manejar el
# servicio) y deja «linger» activado para el usuario: sin él, al cerrar la
# última sesión SSH systemd-logind borra la memoria compartida del usuario y
# el PostgreSQL propio se cae («could not open shared memory segment»; le
# pasó al localizador en su VM del 05 al 07/12/2026).
#
# Qué NO hace: no sirve en WSL (no tiene systemd), no actualiza el código
# (scripts/servidor/actualizar.sh) ni arranca nada por sí solo: el servicio
# corre al siguiente encendido, o con
#   sudo systemctl start transcriptor

set -euo pipefail

# shellcheck source=scripts/dev/comun.sh
source "$(dirname "${BASH_SOURCE[0]}")/../dev/comun.sh"

readonly UNIT_PATH="/etc/systemd/system/transcriptor.service"
readonly SUDOERS_PATH="/etc/sudoers.d/transcriptor"

[[ -d /run/systemd/system ]] || fallo "Este sistema no usa systemd (¿es WSL?): no hace falta el servicio."
[[ ${EUID} -ne 0 ]] || fallo "Córrelo con el usuario del transcriptor, no como root."

paso "Dejando vivos los procesos del usuario sin sesión abierta (linger)"
como_root loginctl enable-linger "$(id -un)"
ok "linger activado para $(id -un)"

paso "Instalando el servicio transcriptor"
sed -e "s|__PROJECT_ROOT__|${ROOT_DIR}|g" -e "s|__USER__|$(id -un)|g" \
  "${ROOT_DIR}/scripts/servidor/transcriptor.service.template" \
  | como_root tee "${UNIT_PATH}" >/dev/null
como_root systemctl daemon-reload
como_root systemctl enable transcriptor.service >/dev/null 2>&1
ok "Instalado en ${UNIT_PATH} y habilitado al encender"
ok "Para arrancarlo ya: sudo systemctl start transcriptor"

paso "Instalando los permisos mínimos del transcriptor"
# actualizar.sh reinicia el servicio con sudo -n. Estos permisos dejan solo
# eso, sin contraseña. Se revisan con visudo antes de instalarlos: un archivo
# con errores bloquearía sudo por completo.
tmp="$(mktemp)"
sed "s|__USER__|$(id -un)|g" "${ROOT_DIR}/scripts/servidor/sudoers-transcriptor.template" > "${tmp}"
como_root visudo -cqf "${tmp}" || { rm -f "${tmp}"; fallo "Los permisos tienen errores; no se instalaron."; }
como_root install -m 0440 -o root -g root "${tmp}" "${SUDOERS_PATH}"
rm -f "${tmp}"
ok "Permisos en ${SUDOERS_PATH}"
