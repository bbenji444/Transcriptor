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
| `audios.redo_requested_at`, `audios.redo_charge`, `transcript_segments.doubts`, `analyses.insight` | «Volver a transcribir» pedido y si se cobra; palabras dudosas de cada renglón; el análisis de la IA (documento JSON con `version: 1`). La etapa `diarizing` en `audios.status` (ADR-0007) | F7 |
| `transcript_segments.joined_parts` | Lo de antes de cada unión a mano de un renglón con el siguiente (lista JSON de `{head, absorbed}` con el estado completo de los dos), para poder separarlo; solo el sistema la cambia (disparador `transcript_segments_evidence`; ADR-0009) | F8 |

Cada tabla con datos de una persona lleva RLS: se ve lo propio y lo compartido; el superusuario ve todo.

## 7. Motores

Detrás de dos puertos para cambiar de motor con una línea del `.env`:

- `Transcriber`: audio → segmentos con hablante. Adaptadores: `fixture` (pruebas), `assemblyai`, `elevenlabs`, `whisper_local` y `openai` (F7).
- `Summarizer`: texto → resumen y temas. Adaptadores: `extractive` (sin IA, siempre disponible), `claude`, `ollama`.
- `CallAnalyst` (F7): texto con hablantes → tema, categoría, papel de cada hablante, temas con su cita, posibles claves, lugares y horas. Adaptador: `openai` (`SUMMARIZER=openai`); si falla, se usa el resumen sin IA.

La F2 los compara con audios sintéticos y el resultado queda en ADR-0002.

**OpenAI (F7, ADR-0007).** `OPENAI_TRANSCRIBE_MODE`: `hybrid` (de fábrica: el texto de gpt-transcribe con los hablantes y tiempos de gpt-4o-transcribe-diarize), `diarize` o `text` (sin hablantes). El archivo se recodifica a MP3 si OpenAI no acepta su tipo o pesa más de 24 MiB; con OpenAI, `AUDIO_MAX_MINUTES` no pasa de 60. Las claves del diccionario van como pistas. El análisis usa `gpt-6-luna` con `store: false`; las citas se comprueban contra el texto y lo que no está se descarta; el resumen se topa a 1200 letras. OpenAI apaga el diarize el 26/02/2027: `OPENAI_DIARIZE_FALLBACK=text` sigue sin hablantes.

**Diarize de OpenAI con audios largos (14/12/2026, ADR-0007).** El diarize va siempre en stream (sin stream, una petición de más de unos 2 min nunca regresa) y se corta si pasan 120 s sin ningún evento o si pasa de 0.6 veces lo que dura su audio más 120 s, contados desde que se terminó de subir el archivo, sin reintento (lo reintenta el trabajador); la subida solo se corta si se atora (y eso sí se reintenta); `TRANSCRIPTION_TIMEOUT_SECONDS` ya solo manda sobre el texto. El diarize acepta hasta 1400 s por petición: hasta 1380 s va en una sola y, más largo, en `ceil(duración / 1200)` pedazos parejos cortados en silencios, cada uno con 30 s de traslape hacia atrás; las letras de los pedazos se unen por los segundos que comparten en el traslape (`domain/speaker_stitching.py`) y se pasa de un pedazo al otro en el hueco más ancho del traslape donde ninguno de los dos tiene habla, así cada frase sale una sola vez y completa. Un 400 por duración (`invalid_value` sin `param` de lo que roza el tope, desde 1380 s) es un error claro, no cae a «sin hablantes»; otro 400 del diarize, aunque traiga `invalid_value`, es un rechazo más y sigue `OPENAI_DIARIZE_FALLBACK`.

**Voces dudosas y ecos del reloj (14/12/2026, ADR-0007).** Con 3 letras o más, es dudosa la que no está entre las 2 con más tiempo y tiene hasta 2 renglones o menos del 5 % del tiempo (`domain/speakers.py`). En el motor, si todo lo de una letra dudosa son pedazos de hasta 1 s y 2 palabras, cada uno entre dos frases de una misma letra, esos pedazos toman la letra de sus vecinos antes de unir turnos (sobre las frases ya unidas si el diarize fue en pedazos); si algo suyo no es así (por ejemplo, quien contesta y pasa el teléfono), nada suyo cambia, y lo demás no se junta. Al análisis se le avisa qué letras hablan muy poco, y cada hablante puede traer `same_as`: otra letra que posiblemente es la misma voz (solo se acepta una letra que existe; si no, se descarta y se cuenta). Con la corrección a mano (ADR-0008), el aviso y `same_as` usan las letras vigentes: si alguien cambió quién habla en un renglón, el análisis rehecho cuenta las voces dudosas con las letras corregidas y quita el `same_as` que señala a una letra que ya no habla. Una hora que la IA copia del minuto de su renglón (o de uno vecino) es un eco del reloj: no se guarda ni cuenta como descartada, se cuenta aparte en el log «Análisis con IA revisado» (con los descartados por lista, solo conteos) y en `make evaluar-ia`.

**Bordes de turno y dudas (14/12/2026, ADR-0007).** En el híbrido, las palabras que el diarize no oyó y quedan entre dos voces se cortan donde empieza la última oración (antes iban todas con la voz anterior). Después de unir turnos, `reunite_sentences` reúne la oración que quedó partida entre dos renglones (el primero no la cierra y el siguiente sigue en minúscula): de la misma voz se juntan; de voces distintas, el final de hasta 2 palabras del primero pasa al segundo o, si no, el principio de hasta 2 del segundo pasa al primero; un pedazo de hasta 2 palabras de otra voz dentro de una oración de una misma voz vuelve a ella. Una interjección que cierra su oración no se mueve y un renglón que solo es una respuesta corta nunca se vacía ni vacía el renglón de la otra voz que lo sigue. Las dudas ya no se pierden todas por una diferencia entre las fichas y el texto: cada ficha se arma con sus `bytes`, las fichas se emparejan con el texto palabra por palabra y cada ventana usa las suyas; el log «Palabras sin seguridad» dice cuántas quedaron sin ella (solo conteos). El umbral sigue en 50 %.

**Señales, papeles y apodos (14/12/2026, ADR-0007).** El prompt del análisis da las señales de cruce de migrantes («cruzar», «el otro lado», «la línea», «los pollos», «pollero», «coyote», «migración», «retén», «casa de seguridad», «boletos», «cuidadores»: trata o tráfico de personas), de cobro de piso, de detenciones («se los llevaron», «los agarraron», «el ministerio», «la guardia», «el abogado», «declarar») y de halconeo; ante cualquier señal la valoración es al menos «low», nunca «none». Quien contesta dice «¿Bueno?», «¿Diga?» o pregunta quién habla; quien llama se presenta o dice para qué llama. El aterrizaje deja un apodo solo con evidencia directa (`alias_said_directly`): otra letra lo dice sin que sea su propia presentación, o la propia letra se presenta con él («soy…», «habla…», «me llamo…», «mi nombre es…», «le atiende…», y «aquí…» solo con el nombre pegado y al final de la frase: «Aquí el Flaco.» presenta, «Aquí, Chuy, ya llegamos» y «Aquí Chuy dice que sí» no; «te llamo, Beto» tampoco); sin apodo, su confianza es baja. La categoría y la valoración van juntas (`_signals_floor`): con «none» y un tema de delito, la categoría es la del primer tema; con valoración y sin categoría, «otro posible delito»; con categoría de delito, la valoración es al menos «low», y si así sube de «none», el motivo de la IA (que justificaba «none») cambia por uno neutro: «Hay una señal débil: «…».» con el término del primer tema de delito o, sin tema, «Hay una señal débil de un posible delito.». Tras «Unir letras» (ADR-0008), el análisis rehecho ve las letras unidas: la presentación de la letra unida cuenta como de la que se queda (antes de unir, la de una letra «posiblemente la misma voz» no cuenta). Los análisis guardados no cambian hasta «Volver a analizar».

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
| `POST /audios/{id}/retranscribe` | Volver a transcribir un audio listo (la dueña o un superusuario; 409 si ya se está haciendo) | F7 |
| `GET /audios/{id}` (ampliado) | `insight` (el análisis de la IA; cada hablante con `sameAs`, `null` en análisis de antes del 14/12/2026), `doubts` por renglón, `subject`, `category`, `aiLevel` y `redoPending` | F7 |
| `GET /audios` (ampliado) | Cada audio trae `subject`, `category` y `aiLevel` (la valoración del análisis, `null` sin análisis de la IA o si su valor no lo conoce esta versión) y `redoPending`; `?interest=` sigue filtrando por el nivel del diccionario | F7 |
| `GET /audios/limits` (ampliado) | `engine` (el motor de hoy) y `separatesSpeakers` (si separa hablantes) | F7 |
| `/cases/*` | Carpetas de audios | F3 |
| `/dictionary/*` | Temas, palabras y claves | F4 |
| `/audios/{id}/report`, `/cases/{id}/report` | Reporte PDF o HTML de un audio o de una carpeta (ADR-0006) | F5 |
| `PATCH /audios/{id}/segments/{position}`, `POST /audios/{id}/segments/{position}/restore` | Corregir a mano el texto o el hablante de un renglón (con `baseText` y `baseSpeaker`: 409 `segment_changed` si alguien más lo cambió) y regresarlo a lo de la máquina (ADR-0008) | F7 |
| `POST /audios/{id}/speakers/merge` `{from, into}`, `POST /audios/{id}/speakers/split` `{letter}` | Unir dos letras de hablante (todos los renglones de `from` pasan a `into` como correcciones a mano, en una transacción) y separarla otra vez (solo el hablante; una corrección del texto se queda). Responden `{lines, positions, detail}`; 409 `speakers_changed` si alguien más movió renglones a la vez, 422 `invalid_speaker` (también si `from` la agregó el lápiz) o `same_speaker` (ADR-0008, «Unir letras») | F7 |
| `PUT /audios/{id}/speakers/{letter}/name` `{name}` | El nombre de un participante («Juan Pérez»), junto a su letra; vacío lo quita. No cambia renglones ni rehace el análisis. Responde `{speakerNames}`; 422 `invalid_speaker` (la letra no habla) o `invalid_speaker_name` (más de 60 letras o caracteres invisibles). Se guarda en `audios.speaker_names` y se vacía al volver a transcribir. La bitácora (`audio.speaker_named`) lleva la letra, no el nombre | F7 |
| `POST /audios/{id}/segments/{position}/join` `{baseText, nextBaseText}`, `POST /audios/{id}/segments/{position}/unjoin` `{baseText}` | Unir un renglón con el siguiente (queda uno, con el hablante del primero; los de abajo, los hallazgos y las citas del análisis se recorren en la misma transacción y el análisis se rehace) y separarlo (deshace la última unión). Responden `{position, detail}`, con `detail` como `GET /audios/{id}`; cada renglón trae `joined` (cuántas uniones lleva) y el audio `joinedSegments`. 409 `segments_changed` si alguno ya dice otra cosa o `audio_busy`; 422 `no_next_segment` o `segment_not_joined`; 403 a quien solo lo ve (ADR-0009) | F8 |

**Quién corrige (F7, ADR-0008):** la dueña del audio o un superusuario, con el audio listo y sin «Volver a transcribir» pendiente. Quien lo ve por una carpeta compartida solo lo lee (403); la base lo cuida con la política `transcript_segments_edit`. El detalle del audio trae, por renglón, `edited`, `editedBy`, `editedAt`, `originalText`, `originalSpeaker` y `changedAt` (la última vez que una persona cambió su texto o su hablante, también al restaurar; si es posterior al análisis, lo de ese renglón no se marca), y en el audio `editedSegments` y `canEdit`. El `PATCH` y el `restore` responden el renglón como quedó (los mismos campos) más `position` (su número, desde 0) y `analysisPending` (si el análisis quedó pedido para rehacerse). «Volver a transcribir» reemplaza los renglones y pierde las correcciones. Unir y separar letras siguen las mismas reglas de quién y cuándo; `detail` es el audio como quedó, igual que `GET /audios/{id}`. Las letras no se vuelven a nombrar: después de unir C con A quedan «A, B, D». El nombre de un participante (16/12/2026) sigue las mismas reglas de quién y cuándo; el detalle lo trae en `audio.speakerNames`, y la pantalla y los reportes lo dicen en vez del papel («A · Juan Pérez»).

## 9. Frontend

El diseño es el de la maqueta aprobada (`docs/maqueta/maqueta.html`): encabezado de Oráculo con el menú de secciones (HudDock), paneles con corchetes, cian `#00d2ff`, Orbitron y Roboto, esquinas de 2 a 4 px, sin píldoras y sin brillo de neón en los títulos. El fondo es el negro de Oráculo con la cuadrícula tenue: sin globo ni estrellas.

Color por tema (paleta de estados de Oráculo, mate): narcotráfico azul acero (antes violeta; la clave sigue siendo `violet`), extorsión y secuestro ámbar, homicidio y armas rojo, lavado y fraude verde, temas propios cian.

**F7:** en el audio abierto, la banda «Tema de la conversación» (título, categoría, «Valoración: Alta», lugares y horas que llevan al minuto; la categoría `human_trafficking` se llama «Trata o tráfico de personas»); cada hablante con su papel, su apodo (el dudoso, marcado) y su parte del tiempo («<1 %» si habla muy poco, nunca «0 %») y, si la IA cree que una letra es la misma voz que otra, «posiblemente la misma voz que A» (también en los reportes); a un lado, los temas para la fiscalía con su cita y las posibles claves con «Agregar al diccionario»; las palabras dudosas subrayadas; «Volver a transcribir» con su costo. En «En proceso», los cinco pasos con nombre (Subir, Transcribir, Hablantes, Analizar, Listo). La banda del tema y el resumen piden «Revísalo contra el audio.». En la tabla de «Audios» y de una carpeta (y en la de la carpeta del reporte PDF y HTML), bajo el nivel del diccionario va la valoración («Valoración: Alta») con la cuenta de color de su categoría; la categoría en palabras va al pasar el ratón y para el lector de pantalla (en el PDF, debajo). **Sin procedimiento en pantalla ni reportes** (regla de Benji, 11-12/12/2026): nada de lo que ve un analista (pantalla, reportes PDF y HTML, mensajes de error) dice cómo ni con qué se hizo algo: ni «IA», ni el proveedor, ni el modelo, ni «motor», ni costos en dinero; eso va a los logs y a la bitácora de superusuarios.

**F7, parte 2 (ADR-0008):** en el texto del audio, la dueña o un superusuario corrige un renglón con el lápiz (el texto, el hablante o los dos; Ctrl+Enter guarda y Esc cancela); el lápiz se apaga con su razón si el audio no está listo o espera volver a transcribirse. El renglón corregido lleva «Corregido a mano» (quién y cuándo), «Ver original» y «Restaurar original», que pregunta antes. Si alguien más cambió el renglón mientras tanto, un aviso dice lo que dice ahora, con «Usar el mío de todos modos» y «Descartar el mío». Al guardar, el análisis dice «Actualizando el análisis…» hasta que se rehace; mientras tanto, y si el rehecho falla, los hallazgos y las citas de los renglones que cambiaron no se muestran y una nota dice por qué, igual que en el reporte; «posiblemente la misma voz que A» no es una cita y se queda, salvo que A ya no hable o ya sea otra persona (la letra que una corrección dejó libre y se volvió a usar); entonces tampoco se muestran el papel ni el apodo de A. «Volver a transcribir» avisa cuántas correcciones se perderán. En el celular, el lápiz y los demás controles de la corrección miden 44 px.

**Unir letras (F7, parte 2; ADR-0008):** en la leyenda de los hablantes, quien puede corregir tiene «Unir con…» en cada letra y, si la letra es «posiblemente la misma voz» que otra que todavía habla, el directo «Unir con A» (para el lector de pantalla, «Unir con A: letra C» y «Unir con…: letra C»: el nombre empieza con lo que se lee); en una letra que agregó el lápiz van apagados, con su razón (su «Deshacer» no tendría qué separar). Una ventana pregunta con cuál (la «misma voz» ya elegida; las flechas cambian de letra) y dice «Los N renglones de C pasarán a A. Cada renglón conserva su original y se puede restaurar.»; Enter une (también con el foco en una de las letras) y Esc cancela. Al unir, un aviso con «Deshacer» (8 s, que vuelven a empezar si se une otra vez) y, después, la nota «Letras unidas a mano: C → A» con «Separar C» (la nota la ve también quien solo lee). El análisis dice «Actualizando el análisis…» como al corregir un renglón. El foco regresa al botón que abrió la ventana, o va a «Separar C» al unir y a «Unir con…» de C al separar; lo que pasó («C se unió con A.», «C se separó otra vez…») se anuncia al lector de pantalla; en el celular los botones, las letras de la ventana y «Deshacer» y la «×» del aviso miden 44 px.

**Unir renglones (F8; ADR-0009):** para quien puede corregir, cada renglón menos el último lleva junto al lápiz el botón «Unir con el siguiente» (apagado, con su razón, igual que el lápiz). Al unir queda un solo renglón con el hablante del primero, la etiqueta «Unido a mano» (la ve también quien solo lee) y «Separar», que pregunta antes y avisa que lo corregido después de unir se pierde; el foco regresa al lápiz del renglón. Si el hablante absorbido no tenía más renglones, deja de salir en «Participantes» (las letras no se vuelven a nombrar). El análisis dice «Actualizando el análisis…» como al corregir. «Volver a transcribir» avisa cuántos renglones unidos se perderán. En el PDF y el HTML cada renglón unido lleva «unido a mano» y el encabezado dice cuántos hay.

**Lectura sincronizada (F8; ADR-0010):** mientras suena el audio, el renglón por el que va la lectura queda al centro de la lista, resaltado, con la letra un poco más grande y quién habla a la vista (aunque siga el mismo); los ya dichos se atenúan y los que vienen quedan a media luz. Sus palabras se van encendiendo con un avance estimado (la transcripción solo tiene tiempos por renglón: el tiempo se reparte según el largo de cada palabra y la puntuación). En un silencio la lectura se queda en lo último que se dijo. Si la persona mueve la lista (rueda, dedo, barra o teclado), deja de seguir y sale «Volver a seguir»; también lo retoman saltar a un renglón y volver a reproducir. En pausa, y mientras se corrige, se busca o se filtra, el texto se ve como siempre. Con «reducir movimiento», sin transiciones.

**Rediseño «Mesa de escucha» (F8; ADR-0011; maqueta en `docs/maqueta/rediseno-f8.html`):** Orbitron queda para títulos, números y rótulos; lo que se lee (etiquetas de estado y filtros) va en Roboto. En el audio abierto, el título es el asunto de la conversación (sin él, el nombre del archivo) con sus datos en una línea, y a la vista queda una sola acción, «Generar reporte» («Volver a analizar» va en «Más acciones»). La ficha de la izquierda va de corrido, sin pestañas, en el orden en que se pregunta: si importa (valoración y nivel), de qué trata, quién habla y dónde está lo importante (temas, hallazgos, posibles claves, lugares y fechas); los datos del archivo quedan plegados al final. En el texto, quién habla va arriba de lo que dice, en su color, con letra de 17 px. En la lista, un renglón por audio con el asunto primero y la duración y la fecha en columnas a la derecha. En «Transcribir», la zona para soltar a todo lo ancho con los formatos en una línea y la cola debajo. Vacío, sin resultados y error dicen qué pasa, qué hacer y ofrecen la acción.

**Rediseño «Cabina» (F8; ADR-0012; maqueta en `docs/maqueta/rediseno-f8-v2.html`):** sobre lo anterior, más movimiento. Mientras suena, el texto se lee como la letra de una canción: letra grande, el renglón que se dice nítido y los demás más chicos y fuera de foco, con la palabra que se dice resaltada. Las tarjetas de la ficha se inclinan hacia el ratón y su marco se cierra. Las rayitas del reproductor laten donde va el audio. Lo que se procesa en «Transcribir» lleva un radar con un porcentaje **estimado** y los cinco pasos en vertical, el que va diciendo qué hace. Los renglones de la lista se recorren y brillan al pasar el ratón. Todo se apaga con «reducir movimiento».

## 10. Integración con Oráculo

Igual que el localizador: detrás del gateway, una llave por persona (`Authorization: Bearer …`), `X-Oraculo-*` solo desde las IP del gateway. Slug `transcriptor`. La entrega para el programador del core va en `docs/gateway-oraculo.md` (F6).

**Riesgo:** el tamaño máximo de archivo que deja pasar el gateway. Un `.opus` de 30 min pesa unos 5 MB; un `.wav`, unos 300 MB.

## 11. Seguridad y auditoría

- Audios cifrados en disco (la misma caja de `secret_box` del localizador); se borran a los 90 días, el texto y el análisis se quedan (ADR-0004).
- Nada del contenido (texto, nombre del archivo) va a los logs. F7: tampoco citas ni apodos, ni el texto corregido a mano, ni los datos de un renglón cuando la base rechaza algo (`hide_parameters` y el formateador de los logs), ni la llave de OpenAI.
- F7: a OpenAI va el audio con nombre neutro, las claves como pistas y el texto para el análisis, con `store: false`; el texto va entre etiquetas `<transcripcion>`, como dato y no como instrucción (ADR-0007).
- Bitácora: entrar, subir, escuchar, bajar reporte, cambiar el diccionario, créditos, personas y llaves; corregir y restaurar un renglón (`audio.segment_edited`, `audio.segment_restored`: audio, número de renglón y qué campo, nunca el texto); unir y separar letras (`audio.speakers_merged` con `from`, `into` y `lines`; `audio.speakers_split` con `letter` y `lines`; nunca el texto); unir y separar renglones (`audio.segments_joined`, `audio.segments_unjoined`: audio y número de renglón, nunca el texto; ADR-0009).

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
| **F7 IA de OpenAI** (`v0.7.0`) | Motor `openai` con hablantes, etapa «Separando hablantes», análisis con IA y su aterrizaje, palabras dudosas, «Volver a transcribir», corregir a mano un renglón (ADR-0008), reportes con la IA, mejoras de diseño | Con audios sintéticos, los criterios de la evaluación (WER, atribución y categoría); prueba de punta a punta con llamadas reales en la base de desarrollo el 14/12/2026, a pedido de Benji (ADR-0007). Corregir a mano: las pruebas de la API, del repositorio (con RLS y el disparador) y de la pantalla muestran que se guarda quién y cuándo, que el original se ve y se restaura, que un choque se avisa sin pisar y que, hasta que el análisis se rehace, ni la pantalla ni los reportes marcan lo de los renglones que cambiaron |
| **F8 Trabajar el texto** (`v0.8.0`) | Unir un renglón con el siguiente y separarlo, con todo lo que depende del texto acomodado en el mismo paso (ADR-0009); la lectura sincronizada mientras suena, con avance estimado por palabra (ADR-0010); y el rediseño «Mesa de escucha» de las pantallas (ADR-0011) | Dos renglones unidos se leen como uno en la pantalla, el análisis y los reportes; al separar quedan idénticos a como estaban. Mientras suena, la lista sigue a la lectura y se suelta al moverla a mano |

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
| 0007 | Motor de OpenAI (híbrido texto + diarize) y análisis con IA aterrizado en el texto |
| 0008 | Corrección manual de la transcripción: el original de la máquina se conserva, choque optimista y análisis rehecho |
| 0009 | Unir renglones: unión física con lo de antes guardado en el renglón, todo en una transacción, y «Separar» deshace la última |
| 0010 | Lectura sincronizada: avance por palabra estimado en la pantalla (sin volver a transcribir) y seguimiento que se suelta hasta «Volver a seguir» |
| 0011 | Rediseño «Mesa de escucha»: Orbitron solo en títulos y números, el asunto como título, la ficha de corrido en orden de pregunta, una acción principal por pantalla y estados que dicen qué hacer |
| 0012 | Rediseño «Cabina»: el texto como escenario mientras suena, tarjetas que reaccionan al ratón, radar con avance estimado en «En proceso» y lista con movimiento |
| 0013 | Demostración del proceso: un audio listo vuelve a recorrer los pasos en pantalla, sin procesarlo ni cobrar. |

## 15. Riesgos y preguntas abiertas

- **¿El Proxmox tiene una tarjeta de video** que se pueda pasar a la VM? Cambia el costo de la opción local (Whisper).
- **Tamaño máximo del gateway** para subir audios.
- **Audios largos:** el plan es de llamadas cortas; el tope de subida empieza en 30 minutos.
- **F7: OpenAI apaga gpt-4o-transcribe-diarize el 26/02/2027** sin sucesor documentado que separe hablantes. `OPENAI_DIARIZE_FALLBACK=text` mantiene el servicio sin hablantes; antes del 15/01/2027 se miden AssemblyAI y ElevenLabs (ADR-0007).
- **F7: costo de OpenAI:** ~97 USD/mes con 60 h de audio en modo híbrido, contra ~9 que estimaba el plan (VERIFICAR con la factura).

## 16. Historial del documento

- 09/12/2026: primera versión, a partir del plan aprobado.
- 09/12/2026 (cierre de la F2): el puerto `Summarizer` pasa a la F4, donde hay diccionario y detección con qué medirlo (ADR-0002). La transcripción arranca con Whisper local; la nube se mide cuando haya llaves.
- 14/12/2026 (F7): OpenAI como motor con hablantes y el análisis con IA (ADR-0007): columnas nuevas, rutas, pantalla, riesgos y la fase en §13. Lo que cambió respecto al plan:
  - el motor con hablantes ya no espera a AssemblyAI (§7): Benji pidió OpenAI y se midió con 26 llamadas reales de audios sintéticos; AssemblyAI y ElevenLabs quedan como plan B, sin medir;
  - de fábrica es el modo híbrido (texto de gpt-transcribe con los hablantes del diarize) y no el diarize solo que se pidió primero, porque en teléfono baja el WER de 7.9 % a 2.3 % por un 20 % más; el diarize solo queda como opción;
  - el análisis ya no es solo resumen y temas: el puerto nuevo `CallAnalyst` da tema, categoría, papeles, temas con cita y claves sugeridas, aterrizados en el texto; el `Summarizer` y sus motores no cambian;
  - se agrega «Volver a transcribir» y la etapa `diarizing`;
  - el costo estimado sube de ~9 a ~97 USD/mes con 60 h (§15);
  - «ADR-0007» a secas pasa a ser el de esta fase; el de los avisos en vivo se cita como «ADR-0007 del localizador».
- 14/12/2026 (F7, con llamadas reales): el diarize va en stream y, con audios de más de 1380 s, en pedazos con traslape cuyas letras se unen por tiempo (§7, ADR-0007 «Cambios del 14/12/2026»).
- 14/12/2026 (F7, arreglos medidos con llamadas reales): voces dudosas, `same_as`/`sameAs`, el suavizado del diarize y los ecos del reloj en las horas (§7, §8, §9; ADR-0007, «Cambios del 14/12/2026»). Sin migración: `same_as` va dentro de `analyses.insight` y los ecos no se guardan.
- 14/12/2026 (F7, parte 2): corrección manual de la transcripción (ADR-0008): columnas y disparador de `transcript_segments`, y las rutas para corregir y restaurar un renglón.
- 14/12/2026 (F7, parte 2, revisión): `changedAt` y la respuesta del `PATCH` y del `restore` en §8, la pantalla de la corrección en §9 y su criterio de cierre en §13.
- 14/12/2026 (F7, unión de la parte 2 con los arreglos): las voces dudosas y `same_as` con las letras corregidas (§7) y «misma voz» junto a la corrección en la pantalla y los reportes (§9).
- 14/12/2026 (F7, parte 2, «Unir letras»): las rutas para unir y separar letras (§8), la leyenda con «Unir con…», la ventana y «Deshacer» (§9) y su bitácora (§11); sin migración (ADR-0008, «Unir letras»).
- 14/12/2026 (F7, regla de Benji del 11-12/12/2026): sin procedimiento en pantalla ni reportes (§9; ADR-0007, «Sin procedimiento en pantalla ni reportes»): ni la pantalla, ni los reportes PDF y HTML, ni los mensajes de error dicen cómo ni con qué se hizo algo; los errores de la transcripción llevan aparte lo técnico, solo para el log.
- 14/12/2026 (F7, calidad del texto): bordes de turno del híbrido (las palabras sin pareja se cortan donde empieza la oración y `reunite_sentences` reúne las oraciones partidas entre renglones) y las dudas que se perdían cuando las fichas no daban exactamente el texto (§7; ADR-0007, «Bordes de turno y dudas perdidas»). Sin migración ni cambios en la API.
- 14/12/2026 (F7, calidad del análisis): las señales de cruce de migrantes, detenciones, cobro de piso y halconeo en el prompt, quién contesta y quién llama, el apodo solo con evidencia directa y la categoría y la valoración juntas (§7; ADR-0007, «Señales, papeles y apodos»); en el diccionario, una clave de artículo y una sola palabra pide determinante (ADR-0003). Sin migración.
- 14/12/2026 (F7, calidad del análisis, pantalla y reportes): «Valoración: Alta/Media/Baja/Ninguna» (femenino), «<1 %» para quien habla muy poco y «Trata o tráfico de personas» como nombre de `human_trafficking` (§9).
- 14/12/2026 (F7, calidad del análisis, lista): `aiLevel` en `GET /audios` (§8) y la valoración del análisis en la tabla de «Audios», de una carpeta y de la carpeta del reporte (§9). Sin migración: sale de `analyses.insight`.
- 15/12/2026 (F7, unión de la calidad del texto y del análisis con «Unir letras»): sin cambios de comportamiento ni de la API; el análisis rehecho tras unir letras usa las letras unidas también para el apodo con evidencia directa (§7; ADR-0008, «Unir letras», consecuencias).
- 15/12/2026 (F7, revisión de los arreglos de calidad): una respuesta corta ya no vacía el renglón de la otra voz al reunir oraciones, y la duda de una ficha con un espacio y el primer byte de una letra llega a la palabra (§7; ADR-0007, «Bordes de turno y dudas perdidas»); en el diccionario, la palabra sola de una clave de artículo vuelve a contar, salvo un color o el verbo de «lo …» (ADR-0003, «Cambio del 15/12/2026»); en el aterrizaje, «te llamo, Beto» y «Aquí, Chuy» ya no cuentan como presentación, y la valoración que sube de «none» a «low» lleva un motivo que concuerde (§7; ADR-0007, «Señales, papeles y apodos»); una letra que agregó el lápiz no se une (§8, §9; ADR-0008, «Unir letras»); en la ventana «Unir letras», Enter une también con el foco en una letra, otra unión trae su propio aviso con sus 8 s y el lector de pantalla oye «C se unió con A.»; en el celular, «Deshacer» y la «×» de su aviso miden 44 px, y el nombre de «Unir con A» y «Unir con…» para el lector de pantalla empieza con lo que se lee («Unir con A: letra C») (§9). Sin migración; la API solo suma un caso al 422 `invalid_speaker`.
- 19/12/2026 (F8, unir renglones): `joined_parts` (§6), las rutas para unir y separar un renglón (§8), la pantalla (§9), su bitácora (§11) y el ADR-0009 (§14). Migración 0007.
- 19/12/2026 (F8, lectura sincronizada): el modo lectura mientras suena, las palabras con avance estimado y «Volver a seguir» (§9), y el ADR-0010 (§14). Solo pantalla: sin migración ni cambios en la API.
- 20/12/2026 (F8, rediseño): la «Mesa de escucha» en el audio abierto, la lista, «Transcribir» y los estados (§9), y el ADR-0011 (§14). Solo pantalla: sin migración ni cambios en la API ni en los reportes.
- 20/12/2026 (F8, «Cabina»): el movimiento del audio abierto, «En proceso» y la lista (§9), y el ADR-0012 (§14). Solo pantalla.
- 20/12/2026 (F8, «Cabina», segunda vuelta): letra de lectura Exo 2, menú de secciones animado como el localizador, anillo de la valoración, lápiz a la vista y entradas (ADR-0012). Solo pantalla.
- 21/12/2026 (F8, cuarta vuelta y demostración desde «Transcribir»): texto deslizante, sin morado, ficha única, piso con ola y receptor para subir (ADR-0012); el «Modo demostración» de «Transcribir» se probó y se quitó el mismo día (ADR-0013).
- 21/12/2026 (F8, «Cabina», tercera vuelta): la app queda igual a la maqueta: texto como escenario siempre, onda por hablante, lista de tarjetas con mini onda y letra Roboto (ADR-0012). Solo pantalla.
- 20/12/2026 (F8, demostración): «Repetir el proceso» vuelve a mostrar los pasos de un audio listo sin procesarlo (§9 y ADR-0013, §14). Solo pantalla.
