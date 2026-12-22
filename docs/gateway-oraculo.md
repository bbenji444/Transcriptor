# Transcriptor listo como módulo externo de Oráculo

**Para:** programador del core Oráculo y agentes de IA del equipo
**De:** módulo Transcriptor de audios (VM propia, nginx en `:8082`)
**Fecha:** 2026-12-09 (actualizado el 22/12/2026)
**Estado:** **desplegado (v0.9.1) y probado en su VM el 22/12/2026; falta solo darlo de alta en el hub y pegar la llave de cada usuario** (sección 3). La VM ya solo le contesta al gateway (`GATEWAY_ONLY=si`) y la primera llave de superusuario ya está emitida (sección 3.3). Sigue el mismo contrato que el monitor de noticias y el localizador (`gateway_modulos_agentes.md` del core): módulo en la raíz del upstream → público `/m/<slug>/`.

Viene de `docs/gateway-oraculo.md` del monitor (`monitor-noticias@7d2d1a6`), con lo que cambia para el transcriptor: el slug, el puerto, las rutas largas (subir un audio y bajar un reporte) y que no hay mapas.

> En este documento las direcciones van como `<IP-VM>` (la IP ZeroTier de la VM del transcriptor) y `<IP-ORACULO>` (la del servidor de Oráculo): el repositorio es público y no lleva IP internas. Los valores reales se anotan en el `.env` de la VM y en Oráculo.

---

## 1. Resumen ejecutivo

| Pieza | Valor |
|---|---|
| Slug en Oráculo | **`transcriptor`**. El slug no cambia rutas: solo va en `X-Oraculo-Module` |
| **`href` (upstream)** | **`http://<IP-VM>:8082/`** (raíz del transcriptor). Es nginx; **no** uses el puerto 8002 (la API) |
| Ruta pública | **`/m/transcriptor/`**: Oráculo quita ese prefijo y reenvía el resto a la raíz |
| Apertura | `GET /go/transcriptor/` → `302 /m/transcriptor/` |
| Auth hacia el módulo | `Authorization: Bearer orc_live_…` (58 caracteres, una llave por persona) |
| Cabeceras opcionales | `X-Oraculo-User`, `X-Oraculo-User-Id`, `X-Oraculo-Module` (bitácora y aviso en pantalla) |
| Llave en la URL (`?api_key=`) | **No existe**: la llave solo se acepta en el encabezado |
| Quién genera la llave | **El transcriptor** (pestaña «Accesos»). Oráculo solo la **guarda y reenvía** |
| Dónde viven usuarios y llaves | **PostgreSQL del transcriptor**: solo la huella HMAC. **La llave completa se ve una sola vez**, al generarla. **No** en la base de Oráculo |
| Login propio | **No existe** (`PASSWORD_LOGIN` apagado): solo se entra con la llave |
| Tamaño de subida | Hasta **`AUDIO_MAX_MB` + 10 MB** por petición (100 MB de fábrica). El gateway tiene que dejar pasar ese cuerpo |
| Tiempo de espera | **300 s** en subir un audio y en los reportes (sección 5.3); el `MODULE_PROXY_TIMEOUT` de 300 s alcanza |

El navegador del usuario final **no** ve la IP de la VM ni la llave. La llave viaja solo **Oráculo → transcriptor** (servidor a servidor).

### Qué Oráculo **no** tiene que construir

- Altas de usuarios del transcriptor ni sus llaves (ya está en «Accesos»).
- Login ni roles: los decide el transcriptor según la llave.
- Reescribir JavaScript: la pantalla usa rutas relativas y funciona igual bajo `/m/transcriptor/`.

Oráculo solo necesita: **el módulo en el hub con el `href` + la llave de cada usuario en «Módulos externos»**.

---

## 2. Flujo (producción)

```
Usuario logueado en Oráculo
  → Clic en «Transcriptor» en el hub
  → GET /go/transcriptor/
  → Oráculo valida la llave pegada (UserModuleCredential)
  → 302 /m/transcriptor/

Navegador (solo host Oráculo)
  → GET|POST /m/transcriptor/…

Oráculo (proxy del módulo)
  → Quita /m/transcriptor y reenvía el resto a http://<IP-VM>:8082/…
       Authorization: Bearer orc_live_…
       X-Oraculo-User / X-Oraculo-User-Id / X-Oraculo-Module
  → Responde al navegador (en streaming)

nginx del transcriptor
  → / (pantalla), /assets/… y /api/v1/… (API)
```

```mermaid
sequenceDiagram
  participant U as Navegador
  participant O as Oráculo
  participant T as Transcriptor (nginx :8082)

  U->>O: GET /go/transcriptor/
  O-->>U: 302 /m/transcriptor/
  U->>O: GET /m/transcriptor/
  O->>T: GET / + Bearer + X-Oraculo-*
  T-->>O: index.html (rutas relativas, sin secretos)
  O-->>U: HTML
  U->>O: GET /m/transcriptor/api/v1/auth/me
  O->>T: GET /api/v1/auth/me + Bearer
  T->>T: Valida la huella de la llave en PostgreSQL
  T-->>O: {"username": "jperez", "role": "user", ...}
  U->>O: POST /m/transcriptor/api/v1/audios (el audio, hasta 110 MB)
  O->>T: mismo cuerpo, en streaming
  T-->>O: 201 (el audio entra a la cola)
  U->>O: GET /m/transcriptor/api/v1/events (avisos en vivo)
  O->>T: misma conexión abierta (SSE)
  T-->>O: «Transcribiendo» … «Listo»
```

---

## 3. Qué debe configurar el admin en Oráculo

### 3.1 Módulo del hub (Configuraciones → Módulos del hub)

| Campo | Valor |
|---|---|
| `slug` | `transcriptor` |
| **`href`** | **`http://<IP-VM>:8082/`**. Sin token, `#/…` ni `api_key` |
| Externo / activo | Sí / Sí |

**Abrir la IP de la VM directo en el navegador no deja entrar** (no lleva llave): muestra «Acceso denegado».

Salud del servicio (sin llave): `GET http://<IP-VM>:8082/api/v1/health` → 200, con `"auth_mode": "keys"`.

### 3.2 Llave por usuario (paso a paso)

1. **En el transcriptor**, un superusuario entra **por Oráculo** (con su propia llave ya pegada) → sección **«Accesos»**.
   - **Primera vez** (todavía no hay ninguna llave): se emite la del primer superusuario en la VM, antes de abrirla a la red (`docs/despliegue-vm.md`, paso 5), y se pega en Oráculo para ese usuario.
2. En la persona (si no existe, **«Nueva persona»**), renglón **«Llave de API»** → **«Generar llave»** (o **«Generar nueva»**).
   - Sale un aviso con la llave completa y **«Copiar llave»**. **Es la única vez que se ve.**
   - Si se pierde, **«Generar nueva»**: la anterior deja de servir al instante.
3. **En Oráculo** → Usuarios → Editar → **Módulos externos** → «Transcriptor»: pegar la llave (una línea, sin espacios) y **Guardar**.
4. Sin llave pegada → Oráculo responde «No tienes acceso asignado a este módulo».

El usuario final **nunca** ve ni pega la llave.

### 3.3 Lo que ya se probó en la VM (22/12/2026)

Desde la propia VM, contra nginx (`127.0.0.1:8082`), como llegaría el gateway:

| Prueba | Resultado |
|---|---|
| `GET /api/v1/auth/me` sin llave | 401 |
| `GET /api/v1/auth/me` con `Authorization: Bearer orc_live_…` y `X-Oraculo-*` | 200, con el usuario, su rol y sus secciones |
| `GET /` con la llave | 200 (la pantalla) |
| La llave en la URL (`?api_key=`) | 401 |
| `POST /api/v1/auth/login` (contraseña) | 409: no hay login propio |
| `GET /api/v1/events` con la llave | abre el flujo y manda `event: ready` |
| Cualquier ruta desde otra máquina que no es el gateway | 403 |

No se ha probado todavía desde el servidor de Oráculo (sección 4.2) ni el criterio de aceptación completo (sección 10): eso toca al dar de alta el módulo.

---

## 4. Contrato HTTP hacia el transcriptor

### 4.1 Cabeceras

```http
GET /api/v1/auth/me HTTP/1.1
Host: <IP-VM>:8082
Authorization: Bearer orc_live_…
X-Oraculo-User: jperez
X-Oraculo-User-Id: 42
X-Oraculo-Module: transcriptor
```

| Cabecera | Obligatoria | Uso en el transcriptor |
|---|---|---|
| `Authorization: Bearer …` | **Sí** | Quién es la persona y su rol. Es lo único que decide la identidad |
| `X-Oraculo-Module` | Recomendada | Marca que se entró por Oráculo (`via_gateway`) |
| `X-Oraculo-User` | No | Log. Si no coincide con el dueño de la llave, queda una advertencia |
| `X-Oraculo-User-Id` | No | Log, para cruzar con la bitácora de Oráculo |
| `X-Forwarded-For` | Recomendada | IP real del analista para la bitácora y el freno por intentos fallidos |

Reglas:

- **No** mandar la llave en la URL ni en el cuerpo.
- Sin llave, o con una mala, vencida o reemplazada → **401** `auth_required`.
- Llave válida sin permiso para esa ruta → **403**. Un audio o una carpeta de otra persona → **404**.
- Demasiadas llaves malas desde la misma IP → **429**.
- Los `X-Oraculo-*` y `X-Forwarded-For` solo se creen si llegan desde las IP de `ORACULO_GATEWAY_IPS` (sección 8).

### 4.2 Prueba mínima desde el servidor de Oráculo (curl al upstream)

```bash
U=http://<IP-VM>:8082
# Sustituye LLAVE por la llave del usuario
curl -sS -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer LLAVE" "$U/api/v1/auth/me"   # 200
curl -sS -o /dev/null -w "%{http_code}\n" "$U/api/v1/auth/me"                                     # 401
curl -sS -o /dev/null -w "%{http_code}\n" "$U/api/v1/health"                                      # 200
```

---

## 5. Rutas del módulo

### 5.1 Lo que pide el navegador (todo bajo `/m/transcriptor/`)

| Ruta | Qué es | Pide llave |
|---|---|---|
| `/` | La pantalla (`index.html`, sin caché) | No (es estática) |
| `/assets/…` | JavaScript, CSS y letras | No |
| `/api/v1/…` | La API | **Sí**, salvo las públicas de 5.2 |

La pantalla navega con `#/transcribir`, `#/audios`, `#/casos`, `#/diccionario` y `#/accesos`.

### 5.2 Rutas públicas de la API (sin llave)

`GET /api/v1/health` y `GET /api/v1/app-config` (`oraculo_url`, `via_gateway`, `password_login`).

### 5.3 Rutas largas o especiales

| Método | Ruta | Qué necesita del gateway |
|---|---|---|
| POST | `/api/v1/audios` | El audio va en el cuerpo, tal cual (hasta `AUDIO_MAX_MB` + 10 MB); su nombre, en el encabezado `X-Audio-Name`. Reenviar el cuerpo en streaming y el encabezado sin cambios; 300 s |
| GET | `/api/v1/audios/{id}/file` | El reproductor pide pedazos con `Range` → **206**. Reenviar `Range` y devolver el 206 en streaming |
| GET | `/api/v1/audios/{id}/report`, `/api/v1/cases/{id}/report` | El PDF de una carpeta grande puede tardar más de un minuto; 300 s. Conservar `Content-Disposition` |
| GET | `/api/v1/events` | Avisos en vivo (Server-Sent Events): una conexión abierta por pestaña, con un ping cada 15 s y cierre a los 240 s. **Sin búfer**: cada aviso tiene que llegar al momento |

La transcripción **no** hace esperar a nadie: la subida responde en cuanto el audio entra a la cola y la pantalla se entera del avance por los avisos en vivo.

---

## 6. Comportamiento de la pantalla

- **Todas las URLs son relativas** (`./assets/…`, `api/v1/…`). Oráculo no tiene que reescribir JavaScript.
- **No hay llave en el navegador**: ni en el HTML, ni en `localStorage`, ni en URLs. El Bearer lo pone Oráculo.
- **Sin cookies del transcriptor** detrás del gateway: cada petición trae Bearer.
- **Cerrar sesión en Oráculo cierra el transcriptor**: la siguiente petición recibe la pantalla de entrada de Oráculo y la pantalla recarga. `index.html` y la API van con `no-store`, así que «atrás» no muestra nada guardado.
- **Encabezados de seguridad:** CSP con `'self'` (y `blob:` para medir la duración del audio antes de subirlo) y `X-Frame-Options: DENY`. Funciona como página completa; **en un iframe no abre**.
- **Descargas** (reportes PDF y HTML) traen `Content-Disposition` con un nombre neutro (`transcriptor-audio-12-20261209.pdf`): hay que conservarlo.

---

## 7. Roles en el transcriptor (independientes de Oráculo)

| Rol | Efecto |
|---|---|
| `user` | Subir y escuchar sus audios, sus carpetas y las compartidas con él, sus claves del diccionario y sus reportes |
| `superuser` | Además: ve todos los audios, cambia el diccionario del equipo, «Accesos» (personas, llaves y bitácora) y créditos |

El rol vive en la base del transcriptor. Cada persona ve **solo lo suyo y lo que le compartieron** (seguridad por filas).

---

## 8. Seguridad

- **Una llave robada** da acceso al transcriptor como esa persona. Se corta con «Generar nueva» en «Accesos» y se pega la nueva en Oráculo.
- **Lista de IP** (`.env` de la VM):
  - `ORACULO_GATEWAY_IPS=<IP-ORACULO>`: solo a ella se le creen `X-Forwarded-For` y `X-Oraculo-*`.
  - `GATEWAY_ONLY=si`: nadie más entra (403), salvo la propia VM.
- **Candado obligatorio:** el transcriptor no arranca sin llaves (`AUTH_MODE=dev`) si escucha hacia la red. `/health` dice `"auth_mode": "keys"`.
- **Los audios son confidenciales:** se guardan cifrados y se borran a los 90 días; su texto y su nombre nunca van a los logs. El log de nginx no guarda lo que va después del «?».
- **Nunca** poner la llave en la URL ni en logs.

---

## 9. Requisitos para el gateway de Oráculo

Los mismos que ya cumple `proxy.py` con el monitor y el localizador, más el tamaño de subida:

- [ ] Reenviar la misma ruta del mount con su query string.
- [ ] Inyectar `Authorization: Bearer <llave>` y `X-Oraculo-*` en cada petición.
- [ ] **Dejar pasar cuerpos de hasta 110 MB** en `POST /api/v1/audios` (o el `AUDIO_MAX_MB` que se elija + 10) y el encabezado `X-Audio-Name`. **Confirmar con el programador del core** (riesgo de la especificación, §10).
- [ ] Reenviar `Range` y devolver `206` en streaming (sin juntar ni comprimir).
- [ ] No juntar en búfer `/api/v1/events` (SSE).
- [ ] Conservar `Content-Type`, `Content-Disposition` y `Cache-Control`.
- [ ] Timeout ≥ 300 s (`MODULE_PROXY_TIMEOUT` = 300 s).
- [ ] `href` configurado y probado: Oráculo entra con la llave de cada usuario.
- [ ] Opcional: mandar `X-Forwarded-For` con la IP del navegador.

---

## 10. Criterio de aceptación

1. Usuario de Oráculo con su llave del transcriptor pegada.
2. Clic en el hub → barra `…/m/transcriptor/` (mismo host Oráculo).
3. El transcriptor abre **sin pedir usuario ni contraseña**, con el nombre de la persona arriba a la derecha.
4. Se sube un audio **sintético**, la cola avisa «Transcribiendo» y «Listo» sin recargar, y el reproductor salta al tocar una frase (206).
5. El reporte PDF y el HTML bajan con su nombre neutro.
6. Usuario con llave mala, o quien abre la VM directo → «Acceso denegado». Usuario sin llave en Oráculo → no entra.
7. Cerrar sesión en Oráculo → el transcriptor ya no responde ni con «atrás».
8. El navegador **no** muestra la IP de la VM ni la llave, y ninguna petición sale de `/m/transcriptor/`.

---

## 11. Dónde está cada cosa

| Qué | Dónde |
|---|---|
| Servicio | VM del transcriptor · nginx `:8082` · `make up` / `make status` · `sudo systemctl status transcriptor` |
| Instalar la VM | [despliegue-vm.md](despliegue-vm.md) |
| Lista de IP, tope de subida y tiempos | `nginx/transcriptor.conf.template`, `nginx/proxy-api.conf.template`, `scripts/dev/servicios.sh` |
| Rutas relativas de la pantalla | `frontend/src/config/api.ts`, `frontend/vite.config.ts` (`base: './'`) |
| Llaves y candado | `backend/app/api/auth.py` |
| Rutas de la API | `/api/v1/docs` en la propia VM (pide llave) y `docs/ESPECIFICACION.md` §8 |
| Contrato de Oráculo | `docs/gateway_modulos_agentes.md` (core) |
