# Instalar el transcriptor en su VM

Guía paso a paso para dejar el transcriptor corriendo en una VM nueva de Proxmox, detrás del gateway de Oráculo. **Hecho por primera vez el 22/12/2026** (v0.9.1, con el motor de pago y Whisper de respaldo, ADR-0015; usuario `oraculo`). Cada actualización sigue pidiendo la aprobación de Benji (`CLAUDE.md` §3). Lo que tiene que configurar el programador del core está en [gateway-oraculo.md](gateway-oraculo.md).

Sigue lo que se aprendió con el localizador en la VM 111: procesos propios del usuario (PostgreSQL, Redis, API, trabajador y nginx), un servicio de systemd que los levanta al encender, permisos mínimos y «linger».

> Las direcciones van como `<IP-VM>` (ZeroTier de la VM nueva) y `<IP-ORACULO>`: el repositorio es público y no lleva IP internas.

---

## 0. Lo que hay que decidir antes

| Qué | Propuesta | Por qué |
|---|---|---|
| Tamaño de la VM | 4 núcleos, 8 GB de RAM, 40 GB de disco | ADR-0002: Whisper local tarda ~53 s por minuto de audio con 4 hilos y su modelo pesa ~1.6 GB; los audios cifrados de 90 días caben de sobra en llamadas cortas |
| Sistema | Ubuntu Server 24.04 | El mismo de las otras VM; trae PostgreSQL 16 en sus repositorios |
| Motor | `TRANSCRIBER=whisper_local`, `SUMMARIZER=extractive` | No sale nada de la red. La nube (AssemblyAI, ElevenLabs, Claude) solo con llave y con la aprobación de Benji |
| Tope de subida | `AUDIO_MAX_MB=100`, `AUDIO_MAX_MINUTES=30` | Confirmar que el gateway deja pasar 110 MB (riesgo de la especificación, §10) |
| Tarjeta de video | Ninguna | Si el Proxmox tiene una que se pueda pasar a la VM, Whisper sería mucho más rápido (pregunta abierta, §15) |

## 1. La VM

1. Crear la VM en Proxmox con el tamaño de arriba y Ubuntu Server 24.04. Usuario normal (por ejemplo `transcriptor`), **no root**: los procesos corren con ese usuario.
2. Unirla a ZeroTier y pedir a Benji que la autorice; anotar su IP (`<IP-VM>`).
3. Entrar por SSH con llave, como a las otras VM.

## 2. Programas

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git make curl ca-certificates
```

Node.js 22 o más nuevo para compilar la pantalla (`frontend/package.json` pide `>=22.12.0`; Ubuntu 24.04 trae el 18, que no alcanza). **VERIFICAR** con Benji cómo se instaló en las otras VM (NodeSource o `nvm`) y usar lo mismo.

## 3. El código

```bash
git clone https://github.com/<cuenta>/transcriptor.git ~/transcriptor
cd ~/transcriptor
git checkout main          # la rama de las fases cerradas, con su tag
cp .env.example .env
chmod 600 .env
```

## 4. El `.env` de producción

Editar `~/transcriptor/.env` (nunca se imprime ni se copia a otro lado):

| Variable | Valor | Para qué |
|---|---|---|
| `APP_ENV` | `production` | |
| `AUTH_MODE` | `dev` **solo para el paso 5**; luego `keys` | Primero se emite la llave del superusuario |
| `AUTH_KEY_PEPPER` | `openssl rand -base64 48` | Huella de las llaves. Si cambia, dejan de servir todas |
| `DEV_USER` | `instalacion` | Solo para el paso 5: alguien que no existe en la base entra como superusuario |
| `NGINX_LISTEN` | `127.0.0.1:8082` en el paso 5; luego `0.0.0.0:8082` | `make up` no arranca en `dev` si escucha hacia la red |
| `ORACULO_GATEWAY_IPS` | `<IP-ORACULO>` | Solo a ella se le creen `X-Oraculo-*` y `X-Forwarded-For` |
| `GATEWAY_ONLY` | `si` | Nadie más entra (403), salvo la propia VM |
| `ORACULO_URL` | la dirección de Oráculo | El botón «Ir a Oráculo» de «Acceso denegado» |
| `API_RELOAD` | `false` | La API no se reinicia sola |
| `NGINX_SENDFILE` | `on` | En la VM sí conviene (en WSL, `off`) |
| `TRANSCRIBER` | `whisper_local` | |
| `SUMMARIZER` | `extractive` | |
| `TRANSCRIBER_FALLBACK` | vacío, o `whisper_local` si `TRANSCRIBER` es de pago | Sin saldo, transcribe Whisper (ADR-0015) |
| `AUDIO_MAX_MB`, `AUDIO_MAX_MINUTES` | `100`, `30` | Lo de la sección 0 |

`POSTGRES_PASSWORD` y `AUDIO_KEY` se dejan vacíos: `make bootstrap` los genera al azar. **`AUDIO_KEY` no se puede perder ni cambiar**: sin ella no se pueden abrir los audios guardados. Guardar una copia del `.env` en un lugar seguro fuera de la VM, como se hizo con el del localizador.

## 5. Instalar, arrancar y emitir la primera llave

```bash
make bootstrap            # PostgreSQL 16, Redis, nginx, uv, Python 3.12, la base propia y las dependencias
make frontend-build       # compila la pantalla que sirve nginx
make up                   # en AUTH_MODE=dev y 127.0.0.1: solo se ve desde la VM
make migrate              # crea las tablas
make down && make up      # el trabajador arranca antes de que existan las tablas y se cae: hay que reiniciar
```

La primera vez, el trabajador baja el modelo de Whisper (~1.6 GB); `make status` dice cuándo está listo.

Desde la PC de Benji, un túnel SSH para abrir la pantalla de la VM sin exponerla:

```bash
ssh -L 8082:127.0.0.1:8082 transcriptor@<IP-VM>
```

Sin túnel también se puede (así se hizo el 22/12/2026): `benji` ya viene de alta como superusuario, y en modo `dev` basta `curl -X POST http://127.0.0.1:8082/api/v1/access/users/1/keys -H 'Content-Type: application/json' -d '{"label":"Oraculo","days":90}'` en la propia VM; la respuesta trae la llave una sola vez. Guardarla en un archivo con permisos 600, nunca en el chat ni en git.

Con el túnel abierto, en el navegador de la PC: `http://localhost:8082/#/accesos`. Con la base vacía, el modo `dev` entra como superusuario (`resolve_dev_user`): «Nueva persona» para Benji con rol superusuario → en su renglón, «Generar llave» → «Copiar llave» → pegarla en Oráculo (Usuarios → Editar → Módulos externos → «Transcriptor»). **Es la única vez que se ve.**

Después, en el `.env`: `AUTH_MODE=keys`, `NGINX_LISTEN=0.0.0.0:8082`, `ORACULO_GATEWAY_IPS`, `GATEWAY_ONLY=si` y `ORACULO_URL` (los mismos valores que usa el localizador en su VM), y:

```bash
make down && make up
curl -s http://127.0.0.1:8082/api/v1/health    # "auth_mode": "keys"
```

Con `GATEWAY_ONLY=si` la VM se prueba por `127.0.0.1`: por su propia IP de ZeroTier contesta 403, igual que a cualquiera que no sea el gateway.

## 6. Que arranque solo

```bash
make instalar-servicio    # servicio transcriptor, permisos mínimos y linger
sudo systemctl start transcriptor
sudo systemctl status transcriptor
```

Probar un reinicio de la VM: al volver, `make status` debe dar todo corriendo sin que nadie entre.

## 7. Registrar el módulo en Oráculo

Lo hace el admin de Oráculo con [gateway-oraculo.md](gateway-oraculo.md): slug `transcriptor`, `href` `http://<IP-VM>:8082/`, y la prueba de la sección 4.2 desde el servidor de Oráculo.

## 8. Prueba de aceptación

La sección 10 de [gateway-oraculo.md](gateway-oraculo.md), **con un audio sintético** (`make audios-sinteticos` en la PC; nunca uno real para probar).

## 9. Actualizar después

Cuando Benji apruebe una versión nueva (cerrada en `main` con su tag):

```bash
cd ~/transcriptor && make actualizar
```

Respalda la base, baja lo nuevo, compila, migra y reinicia; si `/health` falla, regresa al código anterior. No corre si hay audios transcribiéndose.

## 10. Respaldos

- `make db-dump` deja la base en `backups/` (el texto, el análisis, el diccionario, personas y bitácora). Correrlo antes de cada migración (`actualizar.sh` ya lo hace).
- Los audios cifrados están en `AUDIO_DIR` y se borran solos a los 90 días; se respaldan junto con el `.env` (sin `AUDIO_KEY` no sirven).
