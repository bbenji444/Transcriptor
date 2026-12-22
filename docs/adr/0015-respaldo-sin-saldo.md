# ADR-0015: Si el motor de pago se queda sin saldo, transcribe Whisper

- **Estado:** aceptado por Benji en el chat (22/12/2026: «siempre funcione con OpenAI y ya si se llega a acabar el saldo funcione con Whisper», sin preguntar al usuario).
- **Fase:** F9 (versión 0.9.1, con la primera instalación en una VM).

## Contexto

El transcriptor se instaló en su VM con el motor de pago, que da el mejor texto y separa a quién habla. La cuenta tiene poco saldo. Sin saldo, el motor contesta un error que no se arregla reintentando: el audio se quedaba en la cola hasta rendirse y el analista leía «no se pudo transcribir».

Whisper corre en la propia máquina y no cuesta, pero es más lento y no separa hablantes (ADR-0002).

## Decisión

1. **Una variable nueva, `TRANSCRIBER_FALLBACK`** (solo `whisper_local`; vacía, sin respaldo). Con ella, `build_transcriber` envuelve el motor de `TRANSCRIBER` en `FallbackTranscriber`.
2. **Solo la falta de saldo cambia de motor.** El adaptador de OpenAI la traduce a `TranscriberNoCreditError`; red caída, llave rechazada o servicio saturado se siguen reintentando con el principal.
3. **No se recuerda la falta de saldo.** Cada audio pregunta primero al principal: «sin saldo» llega en menos de un segundo y no cobra, y así se vuelve solo al principal cuando la cuenta se recarga.
4. **El texto guardado dice qué motor lo hizo** (`Transcript.engine`), como siempre: la bitácora de superusuarios distingue los audios del respaldo. En pantalla no se dice nada (regla «sin procedimiento»).
5. **El análisis no cambia:** ya caía al resumen sin IA cuando su servicio falla (F7).
6. `make up` instala el extra de Whisper también cuando solo es el respaldo.

## Alternativas consideradas

- **Cambiar `TRANSCRIBER` a mano cuando se acabe.** Nadie se entera a tiempo y los audios fallan mientras tanto. Descartada.
- **Recordar «sin saldo» unos minutos para no preguntar.** Ahorra una petición por audio, pero retrasa la vuelta al motor bueno y agrega estado. Descartada: la petición es barata.
- **Respaldar ante cualquier falla.** Un tropiezo de red de segundos dejaría audios sin hablantes para siempre. Descartada.

## Consecuencias

- Los audios del respaldo salen sin separación de hablantes y con un análisis más sencillo. Se pueden rehacer con «Volver a transcribir» cuando haya saldo (cobra).
- La VM necesita el modelo de Whisper (~1.6 GB en disco y memoria al usarlo). La VM de hoy tiene 4 GB: alcanza para un audio a la vez.
- Whisper tarda cerca de un minuto por minuto de audio con 4 núcleos.
