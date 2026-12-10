# ADR-0002: Motor de transcripción y resumen

- **Estado:** aceptado en parte (09/12/2026). La transcripción arranca con Whisper local y el resumen sin IA; la comparación con la nube y la medición del resumen con IA quedan pendientes (ver «Pendiente»).
- **Fase:** F2.

## Contexto

Benji (09/12/2026): «necesito algo que sea de calidad… muy bueno y barato… y es súper importante la calidad». La privacidad pesa menos que la calidad y el precio. Los audios son llamadas cortas de un equipo de analistas, en español de México, con jerga y claves.

Opciones medidas en el plan (`docs/PLAN-PROPUESTO.md`, sección 2):

| | Nube | Local |
|---|---|---|
| Transcripción | AssemblyAI (≈ 0.15 USD/h) o ElevenLabs Scribe (≈ 0.20 USD/h) | Whisper large-v3-turbo |
| Resumen | Claude | Modelo chico con Ollama |
| VM nueva | 2 núcleos, 4 GB, 40 GB | 8 núcleos, 16 GB, 60 GB (o tarjeta de video) |

### Lo que se midió (`docs/comparacion-motores.md`, 09/12/2026)

14 audios sintéticos (7 guiones con voces de Windows, cada uno limpio y con calidad de teléfono: 8 kHz, μ-law y ruido), 7.2 minutos en total, en la PC de desarrollo (WSL, 16 núcleos lógicos, sin tarjeta de video):

| Motor | Error de palabras (limpio / teléfono) | Claves escritas bien | Hablantes | Tiempo |
|---|---|---|---|---|
| Whisper large-v3-turbo, int8, 4 hilos | 1.7 % / 1.9 % | 80 de 80 | no los separa | 0.88 × la duración |
| Whisper, todos los hilos | 3.2 % / 1.9 % | 80 de 80 | no los separa | 0.97 × la duración |
| AssemblyAI, ElevenLabs | pendiente: sin llave | | | |

- **Calidad:** muy buena para el español con ruido de teléfono. Todas las claves que luego busca el análisis (F4) quedaron escritas tal cual.
- **Hablantes:** Whisper no separa quién habla; todo el texto sale como un solo hablante. Los motores en la nube sí los separan (documentación de cada uno), pero no se ha medido.
- **Tiempo:** con 4 hilos, una llamada de 1 minuto tarda unos 53 segundos. Dar todos los hilos fue más lento: los núcleos lógicos comparten unidades y se estorban.
- **Costo:** 0 por audio; solo la VM.

## Decisión

1. **Transcripción: Whisper local para arrancar** (`TRANSCRIBER=whisper_local`, `WHISPER_MODEL=large-v3-turbo`, `WHISPER_COMPUTE_TYPE=int8`, `WHISPER_THREADS=4`). Cumple «calidad y barato» sin esperar llaves ni aprobaciones, y nada sale de la red.
2. **El motor se cambia con una línea del `.env`.** El código depende solo del puerto `Transcriber`. AssemblyAI y ElevenLabs ya tienen su adaptador, probado con respuestas grabadas. Si la nube gana por separar hablantes, se cambia sin tocar código.
3. **Las pruebas y el desarrollo sin motor usan `fixture`.** Son respuestas grabadas e inventadas que no salen de la máquina.
4. **El resumen pasa a la F4** y se aparta de la especificación (§13 decía F2). Sin el diccionario y la detección de la F4 no hay qué resumir ni con qué medirlo. El puerto `Summarizer` y sus adaptadores (`extractive`, `claude`, `ollama`) se escriben y se miden ahí, en este mismo ADR.

### Tamaño de la VM con Whisper local

- **4 núcleos, 8 GB de RAM y 40 GB de disco**, sin tarjeta de video:
  - el modelo ocupa 1.6 GB en disco y unos 2 GB en memoria;
  - el disco alcanza para 90 días de audios cifrados (ADR-0004).
- **Capacidad:** a 0.9 × la duración, 60 horas de audio al mes son unas 53 horas de CPU, menos de 2 horas al día.
- **El riesgo es la espera:** si el equipo sube 10 llamadas de 2 minutos a la vez, la última sale en unos 18 minutos. La pantalla muestra la cola en vivo.
- **Si el Proxmox tiene una tarjeta de video** para pasar a la VM, Whisper va mucho más rápido. No se ha medido aquí: hay que medirlo antes de achicar la VM.

## Pendiente

- **Medir la nube con los mismos audios sintéticos.** Hace falta que Benji ponga `ASSEMBLYAI_API_KEY` y `ELEVENLABS_API_KEY` en el `.env` y apruebe correr `make comparar-motores NUBE=si`. Los 7.2 minutos cuestan unos 0.04 USD.
  - Si la nube separa bien a los hablantes, la recomendación es AssemblyAI. La VM baja entonces a 2 núcleos y 4 GB.
  - Los precios de `comparar_motores.py` están marcados `VERIFICAR`.
- **Separar hablantes con Whisper local.** Necesitaría pyannote (PyTorch, más de 2 GB y una llave de Hugging Face). Solo se hace si la nube queda descartada.
- **Medir el resumen con IA.** Claude y Ollama ya tienen su adaptador, probado con respuestas inventadas, pero nadie los ha llamado: Claude necesita `ANTHROPIC_API_KEY` y la aprobación de Benji; Ollama, instalarlo en la VM y elegir el modelo (`OLLAMA_MODEL` está marcado `VERIFICAR`).

## El resumen (F4, 09/12/2026)

- **Arranca sin IA** (`SUMMARIZER=extractive`): arma el resumen con los temas que salieron, sus palabras y los tres renglones con más hallazgos, citados con su hablante y su segundo. No inventa nada ni sale de la máquina.
- **Con IA se cambia en el `.env`:** `SUMMARIZER=claude` (`ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, por omisión `claude-sonnet-5-5`) u `ollama` (`OLLAMA_URL`, `OLLAMA_MODEL`). Los dos usan la misma instrucción (`adapters/analysis/prompt.py`): de 2 a 4 oraciones, solo con lo que dice el texto, y se cortan las llamadas de más de 24 000 caracteres.
- **El resumen nunca tumba el análisis:** si el motor con IA no responde, rechaza la llave o responde vacío, se usa el resumen sin IA y se anota «(sin IA: el motor no respondió)» junto al motor. Se espera a lo más `SUMMARY_TIMEOUT_SECONDS` (120 s).
- La pantalla y el reporte dicen quién hizo el resumen y avisan que hay que revisarlo contra el audio.

## Alternativas consideradas

- **Elegir a ciegas un motor en la nube.** Se descarta: la prueba cuesta centavos y lo que decide es la calidad en español de México con ruido de llamada.
- **Whisper con todos los hilos.** Se descarta: es más lento que con 4 (medido).
- **Whisper `large-v3` completo.** Se descarta: la tabla de modelos de Whisper lo da como el más lento, con unas 8 veces menos velocidad que turbo. Turbo ya escribió bien todas las claves.

## Consecuencias

- La F3 arranca con Whisper local en desarrollo, y la transcripción por hablante muestra un solo hablante hasta que se mida la nube.
- Un motor en la nube necesita su llave en el `.env` de la VM y la aprobación de Benji antes del primer audio real (CLAUDE.md §2.6).
- La VM se pide con 4 núcleos y 8 GB (F6). Si gana la nube, se reduce.
