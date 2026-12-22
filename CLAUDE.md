# CLAUDE.md — Reglas permanentes del proyecto `transcriptor`

Lee este archivo al inicio de cada sesión. Aquí está **cómo** trabajamos.
**Qué** construimos está en `docs/ESPECIFICACION.md` (léelo completo antes de planear cualquier fase).
**Fase activa:** ninguna en curso. La última, F9 «Las demás secciones y un diccionario que propone» (versión `0.9.1`, 22/12/2026, ya instalada en su VM con el respaldo sin saldo del ADR-0015; rama `feat/f9-secciones-y-diccionario`, desde el 22/12/2026; ADR-0014; maqueta en `docs/maqueta/rediseno-f9.html`): rediseño de «Casos», «Diccionario» y «Accesos», claves sugeridas, pegar una lista y uso por palabra. La lista amplia de claves espera la revisión de Benji (`docs/diccionario-claves-propuestas.md`). La anterior, F8 «Trabajar el texto» (del 19 al 20/12/2026, versión `0.8.0`), fue por frentes: unir renglones (rama `feat/f8-unir-enunciados`, ADR-0009, ya en `develop`), la lectura sincronizada (rama `feat/f8-lectura-sincronizada`, ADR-0010, ya en `develop`) y el rediseño «Mesa de escucha» (rama `feat/f8-rediseno`, ADR-0011, ya en `develop`; maqueta en `docs/maqueta/rediseno-f8.html`). Antes: F7 «IA de OpenAI: transcripción con hablantes y análisis» (rama `feat/f7-ia-openai`, desde el 14/12/2026; ADR-0007; versión `0.7.0`), con la parte 2, corregir a mano un renglón (ADR-0008), ya unida desde `feat/f7-correccion`. F0 (`v0.0.0`), F1 (`v0.1.0`), F2 (`v0.2.0`), F3 (`v0.3.0`), F4 (`v0.4.0`), F5 (`v0.5.0`) y F6 (`v0.6.0`) terminadas el 09/12/2026; el despliegue en la VM espera la aprobación de Benji (`docs/despliegue-vm.md`). Plan aprobado por Benji el 09/12/2026 (`docs/PLAN-PROPUESTO.md`, maqueta en `docs/maqueta/maqueta.html`).
Si una petición puntual en el chat contradice algo de aquí, pregunta antes de actuar.

Viene del `CLAUDE.md` del localizador (`localizador@1da3622`), adaptado: lo que allá era del globo y de las consultas a las compañías aquí es de los audios.

---

## 1. Contexto en 30 segundos

- Módulo de Oráculo que **transcribe y analiza audios** (llamadas cortas y notas de voz) para la fiscalía: el analista sube el audio, el módulo lo pasa a texto separando a quién habla, marca los temas de interés (narcotráfico, extorsión y secuestro, homicidio y armas, lavado y fraude, y las claves que agregue el equipo) y hace un resumen.
- Es **gemelo del localizador** (`../localizador`): mismo stack, mismo acceso, misma estética. **Sin globo ni estrellas** (Benji, 09/12/2026). Las piezas se **copian** del localizador (ADR-0001), no se reinventan.
- Se integra a Oráculo igual que el localizador: detrás del gateway, con una llave por persona (`Authorization: Bearer …`). Slug: `transcriptor`.
- Usuarios finales: un equipo de analistas, no programadores. La UI tiene que ser clara sin capacitación.
- Responsable del proyecto: **Benji**. Él revisa y aprueba. Aprende haciendo: primero ejecuta y observa, luego entiende el porqué. Explícale en español claro, con analogías cuando ayuden y sin jerga innecesaria.
- **Los audios son confidenciales** (investigaciones penales). En pruebas y demostraciones solo se usan audios sintéticos, nunca reales.
- **Idioma**:
  - En español: toda la comunicación, documentación, docstrings, comentarios, mensajes de commit y textos de la UI.
  - En inglés, sin acentos ni ñ: los identificadores de código (variables, funciones, clases, tablas, columnas, endpoints), con la convención de cada lenguaje.

---

## 2. Flujo de trabajo obligatorio

1. **Inicio de fase.** Lee la fase en `docs/ESPECIFICACION.md` y presenta un plan con lo siguiente, luego **espera aprobación**:
   - archivos a crear o modificar,
   - decisiones a tomar,
   - riesgos,
   - cómo vas a verificar cada entregable.
2. **Tareas pequeñas.** Cada tarea termina con código, pruebas, documentación, verificación ejecutada y commit, en ese orden.
3. **Nada está "terminado" sin ejecutarse.** Muestra la salida real (tests, `curl`, conteos de la base, capturas). Si algo no se pudo verificar, dilo explícitamente y explica por qué.
4. **Cierre de fase.** Detente y entrega:
   - qué se hizo,
   - comandos exactos para que Benji lo verifique por su cuenta,
   - decisiones tomadas (con su ADR si aplica),
   - pendientes y riesgos.
5. **Problemas de fondo.** Esto incluye una especificación contradictoria, un motor de transcripción que no responde como se documentó o una librería deprecada. Detente y presenta causa raíz, evidencia, opciones con pros y contras, y tu recomendación. No improvises un parche silencioso.
6. **Antes del primer audio real a un motor en la nube**, muestra a Benji qué se va a mandar y a qué servicio, y espera confirmación.
7. **No inventes APIs.** El formato de cada motor, sus parámetros y sus errores se confirman con su documentación o una respuesta real. Si no puedes confirmarlo, márcalo como `# VERIFICAR:` y avísale a Benji.
   VERIFICAR abiertos de la F7 (OpenAI, ADR-0007): el tope real de `keywords[]` (probado con 13); `logprobs` en gpt-transcribe (funciona sin estar documentado); OGG con Opus adentro; `retry-after-ms`; el tope de 25 MB que OpenAI no hace cumplir; hasta dónde gpt-transcribe no corta un audio largo (ventanas de 600 s); el costo contra la factura; si la cuenta tiene retención cero; y cuánto aguanta el prompt órdenes dichas en el audio (`make evaluar-ia`).

> **Recordatorio fechado — 15/01/2027:** revisar el sucesor de gpt-4o-transcribe-diarize en la página de deprecaciones de OpenAI (lo apaga el 26/02/2027) y medir AssemblyAI y ElevenLabs con `make comparar-motores` (plan B del ADR-0007).

> **Excepción vigente (09/12/2026):** Benji pidió avanzar en automático por todas las fases («no me pidas nada de momento»), con pruebas de funcionamiento al cerrar cada una. Sigue sin haber push ni despliegue: eso espera su aprobación. Llamadas reales a motores en la nube, solo las que él pida: el 14/12/2026 pidió la prueba de punta a punta de la F7 en la app de desarrollo, y nueve llamadas reales salieron a OpenAI (ADR-0007).

---

## 3. Permisos

| Acción | Permiso |
|---|---|
| Leer archivos, correr tests y linters, comandos de solo lectura | Libre |
| Leer el código de `../localizador` y `../monitor-noticias` para copiar piezas (`git show`, `git archive`) | Libre |
| **Modificar cualquier archivo de `../localizador` o `../monitor-noticias`** | **Prohibido** (están en producción; ver ADR-0001) |
| Levantar y bajar los servicios de desarrollo (`make up` / `make down`) | Libre |
| Commits locales en la rama de trabajo (con lint y tests pasando) | Libre |
| `git push`, merge a `develop` o `main`, crear tags | Requiere aprobación |
| Borrar archivos o datos, migraciones destructivas | Requiere aprobación |
| Instalar dependencias que no estén en la especificación | Requiere aprobación (justifica por qué) |
| Mandar un audio a un motor en la nube fuera de los tests | Requiere aprobación (qué audio y a qué motor) |
| Desplegar a una VM | Requiere aprobación |
| Commitear secretos, audios reales, números reales o IP internas; `git push --force`; reescribir historial publicado | **Prohibido** |
| Desactivar, saltar o debilitar pruebas para que pasen | **Prohibido** |
| `# type: ignore`, `# noqa`, `eslint-disable` sin comentario que lo justifique | **Prohibido** |

---

## 4. Control de cambios (Git)

### 4.1 Ramas

- `main`: estable. Solo recibe merges de `develop` al cerrar una fase, con tag.
- `develop`: integración.
- Ramas de trabajo: `feat/f<N>-<descripcion-corta>`, `fix/<descripcion>`, `docs/<...>`, `chore/<...>`, `refactor/<...>`.

### 4.2 Mensajes de commit: Conventional Commits en español

```
<tipo>(<alcance>): <resumen en imperativo, minúsculas, máx. 72 caracteres, sin punto final>

<cuerpo: QUÉ cambió y POR QUÉ. El CÓMO ya lo dice el código.
Líneas de máx. 72 caracteres.>

Fase: F<N>
[Origen: localizador@<commit> <ruta>]
[BREAKING CHANGE: <descripción>]
```

**Tipos:** `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `perf`, `build`, `ci`.

**Alcances:** `audios`, `transcription`, `analysis`, `dictionary`, `cases`, `credits`, `reports`, `api`, `db`, `auth`, `frontend`, `ui`, `infra`, `docs`.

**Reglas:**
- Un commit es un cambio lógico que compila y pasa las pruebas por sí solo.
- No mezcles un refactor con una funcionalidad nueva.
- El cuerpo es obligatorio en `feat`, `fix`, `refactor` y `perf`.
- **Una pieza copiada del localizador va en su propio commit**, sin cambios, con la línea `Origen:`. Las adaptaciones van en un commit aparte (ADR-0001).

### 4.3 Versionado

- Al cerrar cada fase se crea el tag `v0.<N>.0`.
- `CHANGELOG.md` se actualiza en formato *Keep a Changelog*, en español.

---

## 5. Documentación del código

- **Cada archivo** abre con un docstring o comentario que diga qué responsabilidad tiene, quién lo usa y qué **no** hace.
- **Cada función o clase pública** lleva docstring estilo Google, en español, con descripción, `Args`, `Returns` y `Raises`.
- **Los comentarios en línea explican el PORQUÉ**, no el qué.
- **Sin números mágicos.** Toda constante lleva nombre y un comentario de origen (documentación, decisión, medición).
- **Decisiones de arquitectura** van en `docs/adr/NNNN-titulo.md`, con Contexto, Decisión, Alternativas consideradas y Consecuencias.
- **La documentación se actualiza en el mismo commit** que el cambio de código que la vuelve obsoleta.
- **Piezas copiadas:** `docs/piezas-del-localizador.md` lleva el inventario (archivo, huellas, estado y adaptación). Se actualiza en el mismo commit que copia, adapta o quita una pieza; `make verificar-copia` lo comprueba.

---

## 6. Estándares de código

### 6.1 Backend (Python 3.12)

- Type hints obligatorios; `ruff` para lint y formato; `mypy --strict` en `domain/` y `application/`.
- Arquitectura hexagonal: `api` y `adapters` dependen de `application`, que depende de `domain`. `domain/` no importa frameworks.
- **El formato de cada motor de transcripción o de resumen solo existe dentro de su adaptador** (`adapters/transcription/`, `adapters/analysis/`).
- Configuración solo con `pydantic-settings` desde variables de entorno.
- Logs estructurados en JSON, con `audio_id` cuando aplique. **Nunca el texto transcrito ni el nombre del archivo en un log**: solo en la base y en la bitácora.
- Llamadas externas con timeout explícito, reintentos con backoff exponencial y límite de concurrencia.

### 6.2 Frontend (TypeScript)

- `strict: true`, ESLint y Prettier, con la misma configuración que el localizador.
- Las llamadas HTTP viven en `src/services/`; estado global con Zustand; datos del servidor con TanStack Query.
- **Homologación:** antes de crear un botón, panel, selector, chip, ícono o texto, busca el equivalente en `src/components/ui/` (copiado del localizador). Si no existe, se copia del localizador; solo si tampoco existe allá se crea uno nuevo, con el mismo estilo.
- **Diseño (Benji):** HUD mate, cian `#00d2ff`, Orbitron en todo el texto (Benji, 21/12/2026; antes Orbitron y Roboto), esquinas de 2 a 4 px, **sin píldoras**, **títulos sin brillo de neón** («no tan neón», como «Casos»).
- **Textos:** las frases nuevas van en `src/ui/texts.ts` para revisarlas juntas.
- **Sin procedimiento (regla de Benji, 11-12/12/2026):** ninguna pantalla, reporte PDF o HTML ni mensaje de error que vea un analista dice cómo ni con qué se hizo algo: ni «IA», ni el proveedor (OpenAI, Whisper, AssemblyAI…), ni el modelo, ni «motor», ni tokens, ni costos en dinero. Los créditos sí, y los avisos neutros («Revísalo contra el audio», «Palabra dudosa», «posiblemente la misma voz que A»). Lo técnico va a los logs y a la bitácora de superusuarios. Lo revisan `ui/texts.guard.test.tsx` (pantalla) y `tests/unit/adapters/test_report_sin_procedimiento.py` (reportes, con los nombres de las clases del HTML), con una sola lista de palabras: `backend/app/domain/technical_words.json` (la usa también `shown_error`; una palabra nueva va ahí, con su ejemplo); un error de la transcripción lleva el mensaje neutro y su `detail` técnico solo para el log.
- Rutas relativas siempre, para que la misma compilación sirva en la raíz y detrás del gateway.

### 6.3 Base de datos (PostgreSQL)

- Cambios de esquema solo con migraciones Alembic. Toda columna que se use para filtrar, unir o paginar lleva su índice en la misma migración.
- Seguridad por filas (RLS) en toda tabla con datos de una persona: cada quien ve lo suyo y lo compartido; el superusuario ve todo.
- Paginación por cursor, nunca `OFFSET`. Fechas en UTC (`timestamptz`); se muestran en `America/Mexico_City`.

---

## 7. Pruebas

- Toda la lógica de `domain/` y `application/` lleva pruebas unitarias. Cobertura mínima del 85 %.
- Los motores se prueban con respuestas grabadas e inventadas (`tests/fixtures/`), sin llamar a la nube. **Los audios de prueba son sintéticos** (voz generada o tonos), nunca de una investigación.
- Las pruebas de integración corren contra el PostgreSQL propio de WSL, en la base `transcriptor_test`, nunca contra la de desarrollo.
- Todo bug corregido lleva primero una prueba que lo reproduce.
- Las piezas copiadas del localizador se copian con sus pruebas, y esas pruebas tienen que seguir pasando.

### 7.1 Revisión de punta a punta (regla de Benji, 04/12/2026)

Todo cambio se revisa **en todas las capas** antes de decir que quedó:

1. **Frontend:** la validación, los textos y lo que se ve.
2. **Backend:** el dominio, los casos de uso, los esquemas de la API y sus mensajes.
3. **Base de datos:** restricciones (`CHECK`), tipos, índices y políticas; si un límite cambia, migración nueva.
4. **Lo demás que usa lo mismo:** reportes PDF y HTML, casos, historial, avisos en vivo, créditos.

Antes de avisar se corren las pruebas completas de backend (con integración) y de frontend, y se prueba contra la API real de desarrollo con un audio sintético.

---

## 8. Seguridad

- Secretos solo en `.env` (en `.gitignore`). Las llaves de los motores **nunca** llegan al frontend.
- **Los repositorios son públicos:** nunca se commitean audios, transcripciones, números, tokens, `.env` ni IP internas.
- Los audios se guardan **cifrados** en disco y se borran a los 90 días; el texto y el análisis se quedan (ADR-0004).
- Cada subida, lectura, reporte y cambio del diccionario queda en la bitácora: quién, qué y cuándo.
- **Sin procedimiento en pantalla ni reportes:** qué servicio, qué modelo y cuánto costó en dinero no se le muestra al analista (§6.2); solo a los logs y a la bitácora, que ven los superusuarios.
- Detrás del gateway, igual que el localizador: solo se confía en las IP de Oráculo, `GATEWAY_ONLY=si` en la VM, y `make up` se niega a arrancar en `AUTH_MODE=dev` fuera de la propia máquina.

---

## 9. Comandos del proyecto

Se ejecutan en Ubuntu (WSL). Desde PowerShell, en la carpeta del proyecto: `wsl make <comando>`.

```
make bootstrap       # programas en Ubuntu, base propia (5434) y dependencias; crea .env con secretos al azar
make up              # levanta PostgreSQL (5434), Redis (6381), API (8002), el trabajador de la cola y nginx (http://localhost:8082), procesos propios
make down            # los detiene (no toca los del monitor ni los del localizador)
make status          # qué corre y resultado de /health
make logs            # sigue los logs de la API, nginx, PostgreSQL y Redis
make test            # pruebas backend (con cobertura) + frontend
make lint            # ruff + mypy + eslint + prettier + tipos de TypeScript
make format          # aplica el formato de ruff y Prettier
make migrate         # aplica migraciones Alembic
make frontend-build  # compila el frontend que sirve nginx
make audios-sinteticos # audios de prueba con voces de Windows (tests/fixtures/audios/, fuera de git)
make comparar-motores  # compara los motores con esos audios (docs/comparacion-motores.md)
make evaluar-ia      # mide el análisis con IA con los guiones sintéticos (docs/evaluacion-ia.md)
make verificar-copia # compara las piezas copiadas contra el inventario (docs/piezas-del-localizador.md)
make db-shell        # consola SQL (psql) en la base de desarrollo
make db-dump         # respaldo de la base en backups/
make instalar-servicio # solo en la VM: el servicio systemd que lo levanta al encender (docs/despliegue-vm.md)
make actualizar      # solo en la VM y con el OK de Benji: respalda, baja main, migra y reinicia
```
