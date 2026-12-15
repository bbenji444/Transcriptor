# ADR-0007: Motor de OpenAI y análisis con IA

- **Estado:** propuesto (14/12/2026). Benji pidió OpenAI en el chat; falta que vea el costo. El mismo 14/12/2026 pidió la prueba de punta a punta en la app de desarrollo con llamadas reales: nueve salieron a OpenAI (ver «Cambios del 14/12/2026»). Antes de mandar audios reales desde la VM se le vuelve a mostrar qué sale y a dónde (CLAUDE.md §2.6).
- **Fase:** F7.
- **No confundir** con el «ADR-0007 del localizador» (avisos en vivo), que el código cita con ese nombre.

## Contexto

Benji pidió el 14/12/2026 transcribir con OpenAI separando a quién habla y analizar la llamada con IA. Whisper local (ADR-0002) no separa hablantes, y AssemblyAI y ElevenLabs no se han medido (no hay llaves). Antes de diseñar se hicieron 26 llamadas reales a la API de OpenAI, todas con audios sintéticos (los de `make audios-sinteticos`), para confirmar formatos, errores, tiempos y costo.

Lo que se midió:

| Variante | WER (llamada telefónica) | Atribución de hablante | Tiempo | Costo por hora de audio |
|---|---|---|---|---|
| gpt-4o-transcribe-diarize solo | 7.9 % | 93 % | el del diarize (20 a 34 s por 37 s de audio) | ~1.35 USD |
| Híbrido: texto de gpt-transcribe + hablantes y tiempos del diarize | 2.3 % | 96.6 % | el mismo (van en paralelo) | ~1.62 USD |
| gpt-transcribe solo | — | sin hablantes | ~2 s por 37 s | ~0.27 USD |

Precios por minuto de audio: gpt-transcribe, 0.0045 USD; gpt-4o-transcribe-diarize, ~0.022 USD (calculado con el `usage` de sus respuestas); el híbrido suma los dos, ~0.027 USD.

Solo gpt-transcribe acepta claves (`keywords[]`): un apodo salió bien únicamente cuando iba como clave. El análisis con `gpt-6-luna` y `reasoning.effort: "low"` costó ~0.0007 USD por llamada de 37 s, tardó ~8 s y encontró 8 temas (5 con `effort: none`).

## Decisión

1. **`TRANSCRIBER=openai`, modo híbrido por omisión** (`OPENAI_TRANSCRIBE_MODE=hybrid`): en paralelo, gpt-transcribe da el texto (con las claves del diccionario como pistas) y gpt-4o-transcribe-diarize da los hablantes y los tiempos; las palabras del texto se reparten en los segmentos del diarize alineándolas palabra por palabra (`domain/alignment.py`, con rescate de frases que el texto se salta). Hay dos modos más: `diarize` (solo el diarize, 20 % más barato) y `text` (sin hablantes). Si el diarize no responde con hablantes, el híbrido usa los tiempos del texto.
2. **El archivo** va tal cual si OpenAI acepta su tipo y pesa ≤ 24 MiB; si no, se recodifica a MP3 mono de 16 kHz a 48 kbps con PyAV. El texto se parte en ventanas de ≤ 600 s cortadas en silencio; el diarize va entero hasta 1380 s y, más largo, en pedazos con traslape (ver «Cambios del 14/12/2026»). Con OpenAI, `AUDIO_MAX_MINUTES` no pasa de 60, y la duración se mide al leer el audio, antes de mandar nada.
3. **Etapa `diarizing`** («Separando hablantes») en la cola, guardada en la base.
4. **Análisis con IA** (`SUMMARIZER=openai`): una sola llamada a `POST /v1/responses` con `gpt-6-luna`, `effort: low`, `store: false` y un esquema estricto da el resumen (topado a 1200 letras), el tema, la categoría, el papel de cada hablante, los temas para la fiscalía con su cita, las posibles claves nuevas, la valoración de la IA y los lugares y horas. La transcripción va entre etiquetas `<transcripcion>` como dato, nunca como instrucción.
5. **Aterrizaje en el servidor:** toda cita tiene que estar en el renglón que dice la IA (o en uno vecino); lo que no, se descarta y se cuenta. Un apodo que no está en el texto se descarta; una sugerencia que ya está en el diccionario, también.
6. **Puerto nuevo `CallAnalyst`**; el `Summarizer` no cambia y, si OpenAI falla, se usa el resumen sin IA y se anota.
7. **Migración 0004** sin tablas nuevas: `analyses.insight`, `transcript_segments.doubts`, `audios.redo_requested_at`, `audios.redo_charge` y `diarizing` en el CHECK de `audios.status`.
8. **«Volver a transcribir»**: la dueña (se le cobra como un audio nuevo) o un superusuario (sobre un audio ajeno no se cobra), solo con el audio listo y su archivo. Si falla, se queda la transcripción anterior y no se cobra.
9. **Pistas:** el trabajador manda las claves del diccionario (primero las personales) como pistas, hasta `OPENAI_MAX_KEYWORDS=50`; si OpenAI rechaza el campo, se reintenta una vez sin ellas. `TRANSCRIPTION_HINTS=false` las apaga.
10. **Palabras dudosas:** con `include[]=logprobs`, una palabra con probabilidad < 0.5 se subraya con puntos y su porcentaje.
11. **Cliente HTTP propio** con tenacity: reintenta 429 por velocidad, 5xx, tiempo agotado y red caída (respeta `Retry-After`); no reintenta falta de saldo, 400, 401, 403, 404 ni 413; tope de peticiones simultáneas por proceso. Del monitor se tomaron fragmentos (inventario en `docs/piezas-del-localizador.md`).

## Alternativas consideradas

- **Solo el diarize:** 20 % más barato, pero casi 8 % de WER en teléfono y no acepta claves. Queda como `OPENAI_TRANSCRIBE_MODE=diarize`.
- **Solo gpt-transcribe:** el mejor texto y el más barato, pero sin hablantes. Queda como `text` y como respaldo si el diarize desaparece.
- **AssemblyAI con `speaker_labels`:** ~0.15 USD por hora según su plan, ya tiene adaptador; sin medir por falta de llave.
- **ElevenLabs Scribe:** separa hablantes y tiene adaptador; sin medir.
- **pyannote local:** sin costo ni salida de la red, pero necesita GPU o mucha paciencia en la VM.
- **Corregir el texto con IA:** descartado. La transcripción es evidencia; la IA solo la lee.

## Consecuencias

- **Deprecación del 26/02/2027:** OpenAI apaga gpt-4o-transcribe-diarize y no documenta un sucesor que separe hablantes. Plan B, en este orden:
  1. `OPENAI_DIARIZE_FALLBACK=text` mantiene el servicio, sin hablantes, desde el primer 404;
  2. medir antes del 15/01/2027 AssemblyAI y ElevenLabs con `make comparar-motores` y, si sirven, un híbrido «texto de OpenAI con hablantes de AssemblyAI» (fuera de la F7);
  3. pyannote local como último recurso.
- **Recordatorio en CLAUDE.md:** el 15/01/2027, revisar la página de deprecaciones de OpenAI.
- **Costo:** ~0.027 USD por minuto en híbrido; con las 60 h al mes del plan, unos 97 USD/mes más ~1 USD de análisis, contra ~9 USD/mes que estimaba el plan con AssemblyAI. `diarize` baja un 20 %. VERIFICAR la cifra en el panel de facturación.
- **Privacidad:** a OpenAI (EE. UU.) salen el audio (con nombre neutro `audio-<id>.<ext>`), las claves del diccionario (pueden incluir apodos de las claves personales) y el texto para el análisis. Se manda `store: false`; según su política general, OpenAI guarda 30 días para revisar abusos (VERIFICAR si la cuenta tiene retención cero). La llave, el texto, las citas y los apodos nunca van a los logs; los errores de la base salen sin sus datos. Antes del primer audio real se le muestra a Benji qué sale y a dónde.
- **Latencia:** de 0.55 a 0.9 veces la duración sin stream en audios cortos; con stream, 0.39 veces en el guion de 21 min (495 s). Con un solo trabajador, la cola crece con audios largos.
- **VERIFICAR abiertos:** el tope real de `keywords[]` (probado con 13); `logprobs` en gpt-transcribe (funciona, no está documentado); OGG con Opus adentro; `retry-after-ms`; que OpenAI no hace cumplir los 25 MB (por eso el tope de 24 MiB del backend); hasta dónde gpt-transcribe no corta un audio largo (ventanas de 600 s); el costo contra la factura; la retención cero; y cuánto aguanta el prompt órdenes dichas dentro del audio (`make evaluar-ia`).

## Cambios del 14/12/2026

Con llamadas reales salieron fallas que las pruebas con audios cortos no mostraban. El diarize de audios largos se midió ese día con la API real y audios sintéticos (conversaciones largas armadas con los guiones); los ecos del reloj y las voces dudosas, con las llamadas reales de la base de desarrollo. Su texto no entra al repositorio (las pruebas usan guiones sintéticos), pero sí salió a OpenAI: el audio de nueve llamadas para transcribirlas y su texto para el análisis, y el texto de una, varias veces más, para medir el prompt.

### El diarize de audios largos

**Contexto.** Una petición de gpt-4o-transcribe-diarize sin stream que tarda más de unos 2 min nunca regresa: el servidor no manda nada y el cliente espera hasta su timeout (un audio de 21 min se quedó colgado 33 min), y luego lo multiplicaban los 4 intentos de tenacity y los 3 del trabajador. Con `stream=true` sí regresa: el guion de 21 min tardó 495 s, con un evento `transcript.text.segment` cada 14 s o menos. Además, el modelo rechaza audios de más de 1400 s con un 400 `invalid_value`. Para unir pedazos, `known_speaker_references` no sirve (con referencias las letras salieron revueltas), y emparejar por tiempo sí: con 20 s de zona común, las parejas correctas compartieron 3.7 s o más y las equivocadas nada.

**Decisión.**
- El diarize va **siempre en stream** (SSE). Las frases salen de los eventos `transcript.text.segment` (hablante, inicio, fin y texto); los `delta` se ignoran, y si el flujo se cierra sin `transcript.text.done` la respuesta no se entiende.
- Nueva falla `TIMEOUT` del cliente: 120 s sin ningún evento, o el tope total de la petición (0.6 veces lo que dura su audio más 120 s). Los dos cuentan desde que se terminó de subir el archivo: la subida depende del enlace, no de OpenAI, y solo la limita el tope de httpx2 por escritura (el archivo va en pedazos de 64 KiB); una subida atorada es una falla de red y se reintenta. **No se reintenta**: reintentar lo que no contesta solo multiplica la espera; el trabajador sigue con sus 3 intentos, y cada uno cuesta una sola petición. `TRANSCRIPTION_TIMEOUT_SECONDS` ya solo manda sobre el texto.
- Hasta **1380 s** el diarize va en una sola petición (así no cambian las letras; 20 s de margen bajo el tope de 1400 s por el relleno del MP3).
- Más largo, en `ceil(duración / 1200)` **pedazos parejos** cortados en silencios (`silence_cuts`), cada uno con **30 s de traslape** hacia atrás, recodificados a MP3 y en paralelo con el tope de simultáneas; sin `known_speaker_references`. `domain/speaker_stitching.py` empareja las letras de cada pedazo con las del anterior por los segundos que comparten en el traslape (la asignación de suma máxima; con menos de 2 s una letra recibe una nueva), pasa de un pedazo al otro en el hueco más ancho de la zona común donde ninguno de los dos tiene habla y vuelve a nombrar las letras en orden de aparición. El paso no va a la mitad del traslape: cada diarize parte las frases a su manera (en las respuestas grabadas, una frase de 3 s de un pedazo eran dos en el otro) y un paso en medio de una frase la repetía o perdía una parte; en un hueco de los dos ninguna frase queda partida. Si la zona no tiene ningún hueco, el paso va en el corte (el silencio que buscó `silence_cuts`).
- Un 400 por duración no cae a «sin hablantes»: no debería pasar (nada de más de 1400 s sale) y, si pasa, el audio falla con un mensaje claro. Cuenta como de duración solo el 400 `invalid_value` sin `param` de lo que roza el tope (desde 1380 s): el mismo código sale por un parámetro rechazado (en las respuestas grabadas, `chunking_strategy` o `prompt` en el diarize, y sin `param` por `language` junto a `languages` en gpt-transcribe), y el mensaje no se lee. Cualquier otro 400 del diarize es un rechazo más: con `OPENAI_DIARIZE_FALLBACK=text` sigue sin hablantes.
- El texto del híbrido no cambia: el texto completo se reparte sobre las frases ya unidas. Si el diarize falla de un modo que no cae a texto (`TIMEOUT`, una respuesta que no se entiende, o con `OPENAI_DIARIZE_FALLBACK=fail`), el texto se cancela en ese momento: se descartaría, y sus ventanas que aún no salían ya no se pagan.

**Alternativas.** Subir el timeout (no regresa nunca); bajar `AUDIO_MAX_MINUTES` a 23 (deja fuera llamadas que hoy se aceptan); `known_speaker_references` (medido: revuelve las letras); pedazos sin traslape (no hay con qué emparejar las letras).

**Consecuencias.** Un audio de más de 23 min cuesta 30 s más de diarize por cada pedazo extra. En el traslape las letras pueden fallar si una voz habla menos de 2 s ahí: recibe una letra nueva, no se confunde con otra. El tope de 60 min se queda, ya no por el diarize sino por costo y espera de la cola. gpt-4o-transcribe-diarize se apaga el 26/02/2027: lo de arriba sirve hasta entonces.

### Ecos del reloj en las horas

- **Qué pasó:** la IA copiaba a «times» el minuto entre paréntesis con que empieza cada renglón (1 de 9 corridas). El aterrizaje lo descartaba bien, pero el aviso «se descartaron N datos» crecía sin que la IA hubiera inventado nada. (Ese aviso ya no se muestra: ver «Sin procedimiento en pantalla ni reportes».)
- **Decisión:**
  1. La regla 10 del prompt dice que ese minuto es la marca de la grabación y nunca va en «times» (12 de 12 corridas sin eco y con las horas dichas conservadas).
  2. El reloj del renglón vive en el dominio (`line_clock` en `domain/transcription.py`), para que el prompt y el aterrizaje usen la misma forma.
  3. Una mención que no aterriza, tiene forma de reloj y es la de su renglón o la de un vecino (`QUOTE_NEIGHBORS`) cuenta en `clock_echoes`, no en `discarded`. Una con forma de reloj que no es la del renglón sigue descartada. Vale para lugares y horas.
  4. `clock_echoes` no se guarda (sin migración): va al log «Análisis con IA revisado», con los descartados por lista (solo conteos, nunca el texto), y a una columna de `make evaluar-ia`.

### Voces dudosas

- **Qué pasó:** una llamada de 60 s entre dos personas salió con 4 letras: B eran 2 palabras de A en medio de una pregunta, y D era el final de C. La IA describía a 4 personas.
- **Decisión: marcarlas, no juntarlas.**
  1. `doubtful_speakers` (`domain/speakers.py`): con 3 letras o más, es dudosa la que no está entre las 2 con más tiempo y tiene hasta 2 renglones o menos del 5 % del tiempo. Medido: marca B y D en la llamada de 60 s, A en otra de 6 min y nada en 6 llamadas de 2 voces.
  2. El prompt le avisa a la IA qué letras hablan muy poco, y cada hablante del esquema estricto gana `same_as` (otra letra o `null`). El aterrizaje solo acepta otra letra que existe; si no, lo quita y lo cuenta como descartado. Va dentro de `analyses.insight` (el CHECK de la 0004 solo mira las llaves de arriba: sin migración), y la API lo da como `sameAs` (`null` en los análisis de antes).
  3. La pantalla, el PDF y el HTML dicen «posiblemente la misma voz que A».
  4. Con la corrección a mano (ADR-0008), cambiar quién habla en un renglón rehace el análisis con las letras vigentes: el aviso de voces dudosas y el aterrizaje de `same_as` las usan, y la letra siguiente libre que se le da a un renglón también puede salir dudosa. Mientras el análisis se rehace (o si el rehecho falla), la pantalla y los reportes no dicen «misma voz» hacia una letra que ya no habla.
  5. **Suavizado mínimo** en el motor, sobre las frases finales del diarize (ya unidas si fue en pedazos) y antes de unir turnos: si **todo** lo de una letra dudosa son pedazos de hasta 1 s y 2 palabras, cada uno entre dos frases de una misma letra, esos pedazos toman la letra de sus vecinos y las letras se vuelven a nombrar sin huecos. En el híbrido se nombran otra vez después de repartir el texto: `merge_hybrid` quita la frase que no recibió palabras (una muletilla que gpt-transcribe no escribió), y si era la única de su letra dejaba un hueco («B, C» sin «A»). Si algo suyo no es así (quien contesta y pasa el teléfono abre la llamada; un tercero que habla poco lo hace entre dos voces distintas), puede ser una persona real y nada suyo cambia. Una interjección de una voz principal (un «Sí» de B entre dos de A) no se toca. Todo se decide con las letras del diarize, así que dos letras dudosas que se alternan no se intercambian pedazos. El log del motor dice cuántos pedazos se suavizaron (solo el conteo). En las llamadas medidas solo cambia el pedazo de B. No se pide además que el pedazo esté pegado a sus vecinos: en las llamadas medidas, 26 de 95 cambios de voz entre personas distintas también tienen 0.1 s o menos de hueco.
- **Alternativas consideradas:** juntar sola cada letra dudosa con la que más se le parece (descartado: una tercera voz puede ser real y la transcripción es evidencia); no hacer nada (el analista ve personas de más y la IA las describe).
- **Consecuencias:** D cambia la transcripción de muy poco (un pedazo así por llamada, cuando lo hay). La regla 4 del prompt ganó una oración para `same_as` que no se ha medido con una llamada real (este arreglo no hizo llamadas a OpenAI): se mide con `make evaluar-ia` cuando Benji lo apruebe.

### Sin procedimiento en pantalla ni reportes

- **Qué pasó:** Benji pidió (11-12/12/2026) que lo que ve un analista no diga cómo ni con qué se hizo algo. La pantalla y los reportes decían «Motor: OpenAI (…)», «Análisis hecho por IA», la marca «IA», «Motor del resumen», cuántos datos de la IA se descartaron y «palabra dudosa según el motor»; los errores nombraban el servicio y la configuración («OpenAI rechazó la llave (OPENAI_API_KEY).»).
- **Decisión:**
  1. Ningún texto que vea un analista (pantalla, PDF, HTML, mensajes de error) nombra la IA, el proveedor, el modelo, el «motor», tokens ni costos en dinero. Los créditos sí se ven, y los avisos neutros se quedan: «Revísalo contra el audio.», «Valoración: Alto», «Resumen breve: las frases con más hallazgos.», «Palabra dudosa», «posiblemente la misma voz que A».
  2. Se quitan la marca «IA», los nombres del motor del audio y del análisis y el aviso de descartados (para nadie: la cuenta sigue en el log «Análisis con IA revisado» y en `make evaluar-ia`).
  3. Los errores de la transcripción llevan un mensaje neutro y, aparte, `detail` con lo técnico, que solo va al log (no a `details`, que devuelve la API). Si el trabajador ya no reintenta, guarda «El servicio de transcripción no está disponible; avisa a un superusuario.». Un motivo técnico guardado antes no se reescribe en la base: `shown_error` lo cambia por «No se pudo transcribir este audio.» al salir por la API.
  4. La API conserva `engine` y `summaryEngine` (la pantalla los usa para decidir, no para mostrarlos). La bitácora la ven solo los superusuarios y no anota motores, costos ni errores de proveedor: no cambia.
  5. El HTML entregado va sin los comentarios de su hoja y su script.
- **Cómo se revisa:** `frontend/src/ui/texts.guard.test.tsx` recorre todas las frases de `texts.ts` y las pantallas principales; `backend/tests/unit/adapters/test_report_sin_procedimiento.py` lee el texto del PDF y el HTML entero de un reporte con todo lo que puede salir. Las dos usan la misma expresión.
- **Consecuencias:** el analista ya no sabe qué servicio transcribió un audio ni si el resumen lo hizo la IA o es el breve (solo que uno se revisa contra el audio y el otro junta las frases con más hallazgos). Eso queda en la base (`audios.engine`, `analyses.summary_engine`) y en los logs del servidor.

### Bordes de turno y dudas perdidas

- **Qué pasó:** en las llamadas reales, oraciones partidas entre dos renglones: el final de una pregunta en el renglón de quien contesta, o el principio de un turno pegado al final del anterior. Y tres llamadas salieron sin ninguna palabra dudosa (una de 21 min con 0 dudas en 2973 palabras), cuando las demás marcan unas 3 de cada 100.
- **Por qué (leyendo el código):**
  1. El texto se reparte palabra por palabra sobre las frases del diarize: cada palabra toma la voz de su pareja, y el diarize reconoce la voz nueva con retraso. Las palabras que el diarize no oyó tomaban siempre la voz de la palabra anterior, aunque fueran el principio del turno siguiente.
  2. `text_words` solo daba seguridad si las fichas juntas eran exactamente el texto: bastaba una letra de diferencia (el motor quita los espacios de las orillas del texto y no de las fichas) para dejar sin seguridad a todas las palabras, y en un audio largo bastaba una ventana sin logprobs. Una petición real a gpt-transcribe (la única de este arreglo, ~0.003 USD) con el audio sintético 01-bodega a calidad de teléfono, con `include[]=logprobs`, dio fichas limpias: sus `bytes` son su texto y juntas dan el texto exacto (`tests/fixtures/openai/transcribe-01-bodega-telefono-logprobs.json`). El disparador exacto en esas tres llamadas no se confirmó.
- **Decisión:**
  1. Las palabras sin pareja entre frases de dos voces distintas se cortan donde empieza la última oración del tramo (después de `.`, `?` o `!`, o en un `¿`/`¡` que no va después de una coma): lo de antes se queda con la voz anterior y lo de después pasa a la siguiente. Sin principio de oración, todo sigue a la anterior, como antes.
  2. `reunite_sentences` (`domain/alignment.py`), sobre los turnos del híbrido: si un renglón no cierra su oración y el siguiente sigue en minúscula, la oración está partida. De la misma voz, los dos renglones se juntan. De voces distintas, el cambio de voz se recorre al principio de la oración: el final del primero (lo que va después de su última oración completa) pasa al segundo si es de hasta 2 palabras (`REUNITE_MAX_WORDS`); si no, el principio del segundo (hasta su primera oración completa) pasa al primero si es de hasta 2. Un renglón de otra voz que queda dentro de una oración que empieza y termina en la misma voz es de esa voz si es de hasta 2 palabras; más largo, no se mueve nada. Una interjección que cierra su oración («Sí.», «Bueno.») no se mueve, y un renglón que solo es una respuesta corta («Sí,», «No, no,», «Ajá») nunca se vacía ni vacía el renglón de la otra voz que lo sigue (15/12/2026: antes, si el «Sí,» no podía pasar al segundo renglón, el segundo entero pasaba al «Sí,»). Las dudas viajan con su palabra; luego se unen turnos y se nombran las letras otra vez.
  3. Las dudas: el texto de cada ficha sale de sus `bytes` (una letra de varios bytes puede venir en dos fichas; toma la menor seguridad, también si la primera trae un espacio antes del primer byte: desde el 15/12/2026 esa seguridad ya no se queda en el espacio); si las fichas no dan exactamente el texto, se emparejan palabra por palabra y solo la palabra que no cuadra se queda sin seguridad; cada ventana del texto usa sus propias fichas. El log «Palabras sin seguridad» dice cuántas palabras quedaron sin ella y cuántas ventanas no trajeron logprobs (solo conteos). El umbral de 50 % no cambia: las llamadas sin dudas no eran por el umbral.
- **Medido (14/12/2026):**
  - Conversaciones sintéticas largas (el guion como texto, el diarize real), atribución de palabras: 5 min 0.9951 → 0.9951; 10 min (pedazo 1) 0.8297 → 0.8297; 21 min 0.9005 → 0.8997 (219 → 218 renglones: una sola oración, que el diarize partió entre dos letras, quedó entera en la equivocada). El 15/12/2026, con la respuesta corta que ya no vacía el renglón de la otra voz: 21 min 0.8997 → 0.9005 (219 renglones) y 5 min sigue en 0.9951; en las 17 llamadas reales solo cambia una, donde la otra voz conserva su saludo.
  - Los renglones de 17 llamadas reales guardadas, solo con el texto (estimación, sin oír el audio; mide la regla 2, no la 1): renglones 768 → 683; renglones en minúscula después de otra letra 167 → 45 y después de la misma letra 42 → 18; pedazos de 1 o 2 palabras entre dos renglones de otra letra 127 → 78 (los que van en minúscula, 45 → 8); letras 42 → 42. Con 3 palabras de tope, 45 → 36: casi nada más, y un pedazo de 3 palabras ya puede ser una respuesta.
  - El audio 4: guardado, 13 → 11 renglones y sus 2 oraciones partidas en la misma letra, unidas; su híbrido rearmado de las respuestas crudas no cambia (no tenía oraciones partidas entre voces).
- **Alternativas consideradas:** mover siempre el pedazo más chico (se probó primero: en la revisión a mano le daba la pregunta a quien contesta); bajar o subir el umbral de dudas (no era el umbral); topes de 1, 3 o 4 palabras (medidos arriba).
- **Consecuencias:** las llamadas ya transcritas no cambian hasta «Volver a transcribir». Cuando el texto une una respuesta corta con lo que sigue, los dos renglones se quedan como los dejó el diarize, salvo que el principio del segundo, hasta donde cierra su primera oración, sea de hasta 2 palabras y el renglón tenga más: ese principio sí pasa a la letra de la respuesta. Un pedazo de 3 palabras o más de otra voz dentro de una oración no se toca (si su letra habla muy poco, la marca «Voces dudosas»). VERIFICAR con el log «Palabras sin seguridad» por qué esas tres llamadas perdían las dudas.

### Señales, papeles y apodos

- **Qué pasó:** en la revisión de los 17 análisis de llamadas reales de la base de desarrollo (solo con `GET` a la API; nada sale del equipo), llamadas de cruce de migrantes y de detenciones quedaron en «none»; 3 de los 10 apodos guardados no tenían evidencia directa (2 los decía la propia letra a la otra persona y 1 se decía en tercera persona); 1 llamada quedó con valoración «low» y categoría «none», y 2 hablantes sin apodo con confianza «high».
- **Decisión:**
  1. **Prompt** (`adapters/analysis/insight_prompt.py`). Regla 4: quien contesta dice «¿Bueno?», «¿Diga?», «¿Sí?» o pregunta «¿Quién habla?»; quien llama se presenta o dice para qué llama, y con dos voces, si una contesta, la otra llama. El apodo va SOLO con evidencia directa (otra voz se dirige a esa persona con él, o la persona se presenta con él); alguien de quien solo se habla nunca es apodo, y sin apodo va `null` con confianza «low». Regla 6: las señales de cruce de migrantes («cruzar», «el otro lado», «la línea», «los pollos», «pollero», «coyote», «migración», «retén», «casa de seguridad», «boletos», «cuidadores») van en `human_trafficking`; el cobro de piso y «la cuota», en extorsión; las detenciones («se los llevaron», «los agarraron», «el ministerio», «la guardia», «el abogado», «declarar») y el halconeo, en `other_crime`, salvo que el contexto deje ver el delito de fondo; «none» solo sin ninguna señal. Regla 7: «los pollos» que van a cruzar no son «el pollo» que llegó a una bodega. Regla 9: qué es cada nivel y «ante señales, al menos «low», nunca «none»». Las reglas 10 y 13 y las etiquetas `<transcripcion>` no cambian. El esquema estricto dice lo mismo en las descripciones de `alias`, `segment`, `role`, `category` y `ai_level` (la forma del JSON no cambia: sin migración).
  2. **Aterrizaje** (`domain/insight.py`). `alias_said_directly`: un apodo se queda si otra letra lo dice sin que sea su propia presentación, o si la propia letra se presenta con él («soy», «soy yo», «habla», «aquí», «me llamo», «mi nombre es», «le atiende», con o sin «el» o «la» antes del nombre; desde el 15/12/2026, «llamo» solo con «me» antes, porque «ahorita te llamo, Beto» se despide de Beto, y «aquí» solo con el nombre pegado, sin pausa, y al final de la frase: «Aquí el Flaco.» presenta, pero «Aquí, Chuy, ya llegamos» le habla a Chuy y «Aquí Chuy dice que sí» habla de otro; con los 10 apodos guardados de las 17 llamadas reales, el resultado no cambia: se quedan los mismos 7); si no, se quita y cuenta como descartado. Sin apodo, la confianza del apodo es «low». `_signals_floor`: con categoría «none» y un tema de delito, la llamada toma la categoría del primer tema; con valoración y sin categoría, «otro posible delito»; con categoría de delito, la valoración es al menos «low». Desde el 15/12/2026, si así la valoración sube de «none» a «low», el motivo de la IA (que justificaba «none» y se lee junto a la valoración en la pantalla, el PDF y el HTML) cambia por uno neutro que concuerde: «Hay una señal débil: «…».», con el término del primer tema de delito, o «Hay una señal débil de un posible delito.» sin tema. Si la IA ya había valorado la llamada, su motivo se queda.
  3. **Lo que se ve:** la categoría `human_trafficking` se llama «Trata o tráfico de personas» en la pantalla y los reportes (el valor guardado no cambia).
- **Medición** (`make evaluar-ia NUBE=si`, solo guiones sintéticos: los 7 con audio y 8 nuevos sin audio, del 08 al 15, que imitan el patrón de las llamadas reales sin copiar nada de ellas; la tabla por guion la deja `docs/evaluacion-ia.md`, que no se guarda en git):

  | Medida (15 guiones) | Antes | Después |
  |---|---|---|
  | Categoría correcta | 14/15 | 15/15 |
  | Valoración esperada | 15/15 | 15/15 |
  | Con señales y en «none» | 1 de 13 | 0 de 13 |
  | Papeles correctos | 18/18 | 18/18 |
  | Apodos bien puestos (de más) | 24/24 (0) | 23/24 (0) |
  | Citas aterrizadas | 103/103 | 108/109 |
  | Claves del guion como tema o hallazgo | 50/82 (61 %) | 64/82 (78 %) |
  | Costo promedio por llamada | 0.00057 USD | 0.00057 USD |

  Una primera corrida con los 11 guiones de entonces (prompt de antes) puso «Chuy» en la letra que lo decía (1 apodo de más). Una cuarta corrida, no planeada, repitió la de después con el mismo código y dio lo mismo, salvo citas 113/113 y claves 62/82 (76 %). En las dos de después, B de 01-bodega quedó sin apodo (23/24), pero el aterrizaje ya no deja apodos de más. Fueron 4 corridas (56 llamadas, 0.032 USD). Con los 17 análisis de llamadas reales guardados, medido en local y sin nube (solo el aterrizaje nuevo sobre lo guardado): de 10 apodos quita 3 y deja 7; 2 hablantes sin apodo pasan a confianza «low»; 1 llamada con «low» y «none» pasa a «otro posible delito».
- **Alternativas consideradas:** solo cambiar el prompt (la IA ya acertaba casi todo con los guiones y aun así ponía apodos en la letra que los decía: el aterrizaje lo frena sin depender de ella); detectar el vocativo (el nombre entre comas, al inicio o al final del renglón) en vez de «otra letra lo dice» (descartado: la transcripción no siempre pone las comas); poner «none» en las dos cuando la categoría y la valoración no cuadran (descartado: ante señales, nunca ninguna).
- **Consecuencias:** el prompt es más largo (unas 650 fichas de entrada más por llamada, +25 %; el costo promedio redondeado no cambia). Un nombre que alguien dice de sí mismo en tercera persona («dile que te marcó …») ya no sale como apodo. Los guiones fáciles casi no distinguen un prompt de otro (la corrida de antes ya sacaba 14/15); la prueba de verdad son las llamadas reales al «Volver a analizar», que espera la aprobación de Benji. Los análisis guardados no cambian hasta entonces.

