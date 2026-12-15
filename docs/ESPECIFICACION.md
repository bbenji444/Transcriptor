# Especificación — módulo `transcriptor` de Oráculo

- **Estado:** viva. Se actualiza en el mismo commit que cambia lo que describe.
- **Aprobada por Benji:** plan y maqueta el 09/12/2026 (`docs/PLAN-PROPUESTO.md`, `docs/maqueta/maqueta.html`).
- **Gemelo de:** `../localizador` (mismo stack, mismo acceso, misma estética), sin globo ni mapa.

---

## 1. Visión

El analista de la fiscalía sube un audio (una llamada corta o una nota de voz). El módulo lo pasa a texto separando a quién habla, busca los temas de interés y las claves que usan los criminales, y hace un resumen. La pantalla muestra el audio con su texto sincronizado, las palabras detectadas resaltadas por tema y un medidor de interés. Del resultado sale un reporte PDF o HTML.

Lo que importa, en el orden de Benji: **calidad** de la transcripción, **precio** bajo, y después privacidad (09/12/2026: «lo que necesito es que sea uno muy bueno y barato… es súper importante la calidad»).

## 2. Glosario

| Término | Qué es |
|---|---|
| Audio | El archivo que sube el analista; se guarda cifrado 90 días |
| Transcripción | El texto del audio, en segmentos con hablante, inicio y fin |
| Hablante | «Hablante A», «Hablante B»…: quién habla en cada segmento |
| Tema | Un asunto de interés: narcotráfico, extorsión y secuestro, homicidio y armas, lavado y fraude, o uno nuevo |
| Palabra clave | Palabra o frase que delata un tema |
| Clave | Palabra en código con su significado («el pollo» = cocaína) |
| Hallazgo | Una palabra clave o clave encontrada en un segundo del audio |
| Nivel de interés | De 0 a 100 por tema y en total, según los hallazgos |
| Motor | El servicio que transcribe (AssemblyAI, ElevenLabs, Whisper) o resume (Claude, Ollama) |
| Carpeta (caso) | Un grupo de audios de una misma investigación |
| Crédito | Lo que gasta cada minuto de audio transcrito (ADR-0005) |

## 3. Historias de uso

1. Como analista, arrastro una llamada a «Transcribir» y en menos de un minuto veo el texto por hablante, con lo que suena a extorsión resaltado en ámbar.
2. Como analista, agrego la clave «el pollo = cocaína» y la vuelvo a buscar en los audios que ya tenía.
3. Como analista, junto en una carpeta los audios de un mismo caso y bajo su reporte.
4. Como superusuario, doy de alta a una persona, le doy créditos y veo en la bitácora qué audios subió.

## 4. Alcance (secciones de la pantalla)

| Sección | Hash | Quién | Qué tiene | Fase |
|---|---|---|---|---|
| Transcribir | `#/transcribir` | Todos | Zona para soltar el audio, cola «En proceso», resultado con reproductor, texto, análisis y reporte | F3–F5 |
| Audios | `#/audios` | Todos | Historial con filtro: estado, temas, nivel de interés, carpeta | F3 |
| Casos | `#/casos` | Todos | Carpetas de audios, compartidas con quien se elija | F3 |
| Diccionario | `#/diccionario` | Todos (editar lo compartido: superusuarios) | Temas, palabras clave y claves | F4 |
| Accesos | `#/accesos` | Superusuarios | Personas, llaves, créditos y bitácora (copia del localizador) | F0–F1 |

El servidor dice en `/auth/me` qué secciones tiene cada rol; la pantalla solo dibuja esas.

**Fuera del alcance:** grabar llamadas, escuchar en vivo, mapas, compartir fuera de Oráculo.

## 5. Arquitectura

- **Backend:** FastAPI, Python 3.12, hexagonal (`domain` ← `application` ← `api`/`adapters`). PostgreSQL 16 con RLS y Alembic. Redis para sesiones, freno de intentos y avisos en vivo.
- **Trabajador (F3):** un proceso aparte toma los audios en cola (`SELECT … FOR UPDATE SKIP LOCKED`), llama al motor, guarda el texto, analiza y avisa por Redis.
- **Frontend:** React 18, TanStack Query, Zustand, Tailwind 4 y las hojas HUD del localizador. Vitest.
- **nginx propio:** sirve `frontend/dist` y reenvía `/api`.
- **Puertos de desarrollo** (no chocan con el monitor ni el localizador): PostgreSQL 5434, Redis 6381, API 8002, nginx 8082, Vite 5175.

## 6. Modelo de datos

| Tabla | Qué guarda | Fase |
|---|---|---|
| `users`, `access_keys`, `audit_log`, `auth_settings` | Copiadas del localizador | F0 |
| `user_credits`, `credit_requests`, `credit_prices` | Créditos por persona y precio del minuto de audio | F0 |
| `audios` | Dueño, nombre, tipo, tamaño, duración, huella, estado, motor, error, carpeta, fecha de borrado del archivo | F3 |
| `transcript_segments` | Hablante, inicio, fin y texto de cada segmento; si se corrigió a mano, lo que escribió la máquina (`original_text`, `original_speaker`), quién y cuándo (`edited_by`, `edited_at`) y cuándo cambió por última vez (`changed_at`), cuidados por el disparador `transcript_segments_evidence` (ADR-0008) | F3, F7 |
| `cases`, `case_shares` | Carpetas de audios y con quién se comparten | F3 |
| `topics`, `keywords` | Diccionario: tema con color; palabra, frase o clave con su significado; compartida o personal | F4 |
| `findings`, `analyses` | Hallazgos por segundo; nivel de interés por tema, resumen y motor | F4 |

Cada tabla con datos de una persona lleva RLS: se ve lo propio y lo compartido; el superusuario ve todo.

## 7. Motores

Detrás de dos puertos para cambiar de motor con una línea del `.env`:

- `Transcriber`: audio → segmentos con hablante. Adaptadores: `fixture` (pruebas), `assemblyai`, `elevenlabs`, `whisper_local`.
- `Summarizer`: texto → resumen y temas. Adaptadores: `extractive` (sin IA, siempre disponible), `claude`, `ollama`.

La F2 los compara con audios sintéticos y el resultado queda en ADR-0002.

## 8. API REST (`/api/v1`)

| Ruta | Qué hace | Fase |
|---|---|---|
| `GET /health` | Salud de la API, PostgreSQL y Redis | F0 |
| `GET /app-config` | Configuración pública (URL de Oráculo, entrada con contraseña) | F0 |
| `/auth/*` | Entrar, salir, quién soy | F0 |
| `/access/*` | Personas, llaves, ajustes de ingreso y bitácora | F0 |
| `/credits/*` | Saldo, solicitudes, saldos de cada persona, precio del minuto | F0 |
| `GET /events` | Avisos en vivo (SSE) | F0 |
| `/audios/*` | Subir, listar, ver, escuchar, volver a analizar, borrar | F3–F4 |
| `/cases/*` | Carpetas de audios | F3 |
| `/dictionary/*` | Temas, palabras y claves | F4 |
| `/audios/{id}/report`, `/cases/{id}/report` | Reporte PDF o HTML de un audio o de una carpeta (ADR-0006) | F5 |
| `PATCH /audios/{id}/segments/{position}`, `POST /audios/{id}/segments/{position}/restore` | Corregir a mano el texto o el hablante de un renglón (con `baseText` y `baseSpeaker`: 409 `segment_changed` si alguien más lo cambió) y regresarlo a lo de la máquina (ADR-0008) | F7 |

**Quién corrige (F7, ADR-0008):** la dueña del audio o un superusuario, con el audio listo y sin «Volver a transcribir» pendiente. Quien lo ve por una carpeta compartida solo lo lee (403); la base lo cuida con la política `transcript_segments_edit`. El detalle del audio trae, por renglón, `edited`, `editedBy`, `editedAt`, `originalText` y `originalSpeaker`, y en el audio `editedSegments` y `canEdit`. «Volver a transcribir» reemplaza los renglones y pierde las correcciones.

## 9. Frontend

El diseño es el de la maqueta aprobada (`docs/maqueta/maqueta.html`): encabezado de Oráculo con el menú de secciones (HudDock), paneles con corchetes, cian `#00d2ff`, Orbitron y Roboto, esquinas de 2 a 4 px, sin píldoras y sin brillo de neón en los títulos. El fondo es el negro de Oráculo con la cuadrícula tenue: sin globo ni estrellas.

Color por tema (paleta de estados de Oráculo, mate): narcotráfico violeta, extorsión y secuestro ámbar, homicidio y armas rojo, lavado y fraude verde, temas propios cian.

## 10. Integración con Oráculo

Igual que el localizador: detrás del gateway, una llave por persona (`Authorization: Bearer …`), `X-Oraculo-*` solo desde las IP del gateway. Slug `transcriptor`. La entrega para el programador del core va en `docs/gateway-oraculo.md` (F6).

**Riesgo:** el tamaño máximo de archivo que deja pasar el gateway. Un `.opus` de 30 min pesa unos 5 MB; un `.wav`, unos 300 MB.

## 11. Seguridad y auditoría

- Audios cifrados en disco (la misma caja de `secret_box` del localizador); se borran a los 90 días, el texto y el análisis se quedan (ADR-0004).
- Nada del contenido (texto, nombre del archivo) va a los logs.
- Bitácora: entrar, subir, escuchar, bajar reporte, cambiar el diccionario, créditos, personas y llaves; corregir y restaurar un renglón (`audio.segment_edited`, `audio.segment_restored`: audio, número de renglón y qué campo, nunca el texto).

## 12. Piezas que se copian del localizador

Ver `docs/piezas-del-localizador.md` y ADR-0001.

## 13. Fases

| Fase | Entrega | Criterio de aceptación |
|---|---|---|
| **F0 Cimientos** | Repo, reglas, especificación, ADRs, copia de piezas con inventario, procesos propios, `/health`, pantalla con las cinco secciones, créditos por minuto | Corre junto al localizador y al monitor. `make test` y `make lint` pasan |
| **F1 Acceso y gateway** | Usuarios, llaves y «Accesos»; nginx del gateway | Sin llave → «Acceso denegado». Con llave → entra |
| **F2 Prueba de motores** | Puerto `Transcriber`, adaptadores, audios sintéticos, `make comparar-motores` | Tabla de resultados → ADR-0002 y tamaño de la VM |
| **F3 Subir y transcribir** | Subida, cola, trabajador, avisos en vivo, reproductor con texto por hablante, «Audios», «Casos», cobro de créditos, borrado a los 90 días | Un audio sintético sale transcrito; si falla se ve por qué |
| **F4 Análisis** | Diccionario, detección normalizada, puerto `Summarizer` y resumen, nivel de interés, volver a analizar | Las claves nuevas se resaltan también en audios viejos |
| **F5 Reportes** | PDF y HTML con el diseño de la pantalla | El reporte se ve igual que la pantalla |
| **F6 VM e integración** | Scripts de despliegue, servicio systemd, `docs/gateway-oraculo.md` | Lista lista para desplegar (el despliegue espera a Benji) |

Cada fase cierra con el tag `v0.<N>.0`.

## 14. ADRs

| ADR | Decisión |
|---|---|
| 0001 | Copiar las piezas del localizador con huella, no un paquete compartido |
| 0002 | Motor de transcripción y resumen (sale de la F2) |
| 0003 | Diccionario de temas y claves: compartido y personal |
| 0004 | Audios cifrados, borrados a los 90 días |
| 0005 | Créditos por minuto de audio |
| 0006 | Reportes de audios y carpetas: se arman al pedirlos, PDF y HTML sin internet |
| 0008 | Corrección manual de la transcripción: el original de la máquina se conserva, choque optimista y análisis rehecho |

## 15. Riesgos y preguntas abiertas

- **¿El Proxmox tiene una tarjeta de video** que se pueda pasar a la VM? Cambia el costo de la opción local (Whisper).
- **Tamaño máximo del gateway** para subir audios.
- **Audios largos:** el plan es de llamadas cortas; el tope de subida empieza en 30 minutos.

## 16. Historial del documento

- 09/12/2026: primera versión, a partir del plan aprobado.
- 09/12/2026 (cierre de la F2): el puerto `Summarizer` pasa a la F4, donde hay diccionario y detección con qué medirlo (ADR-0002). La transcripción arranca con Whisper local; la nube se mide cuando haya llaves.
- 14/12/2026 (F7, parte 2): corrección manual de la transcripción (ADR-0008): columnas y disparador de `transcript_segments`, y las rutas para corregir y restaurar un renglón.
