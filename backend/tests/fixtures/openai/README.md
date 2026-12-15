# Respuestas grabadas de OpenAI (F7, ADR-0007)

Las pruebas del híbrido, del cliente, del motor `openai` y del analista leen estas
respuestas en lugar de llamar a la nube (CLAUDE.md §7).

## Qué son

- Los JSON sin «inventado» en esta lista son el **cuerpo** de respuestas reales de
  OpenAI del 14/12/2026 a los audios **sintéticos** de `make audios-sinteticos`
  (guiones en `../guiones/`, voces generadas por Windows). Se guardó solo el
  cuerpo: sin encabezados, sin `x-request-id`, sin ids de organización ni de
  proyecto y sin los campos de la petición.
- Los errores llevan el mensaje cambiado o son inventados con la forma
  documentada `{"error": {"message", "type", "param", "code"}}`.

| Archivo | Modelo | Audio | Notas |
|---|---|---|---|
| `diarize-02-cuota.json` | gpt-4o-transcribe-diarize | 02-cuota | `response_format=diarized_json`, `chunking_strategy=auto` |
| `diarize-01-bodega-telefono.json` | gpt-4o-transcribe-diarize | 01-bodega, calidad de teléfono (8 kHz) | igual |
| `transcribe-02-cuota-logprobs.json` | gpt-transcribe | 02-cuota | `include[]=logprobs` |
| `transcribe-01-bodega-telefono.json` | gpt-transcribe | 01-bodega, teléfono | con `prompt` y 7 `keywords[]` |
| `responses-01-bodega-low.json` | gpt-6-luna (`/v1/responses`, `effort: low`) | la transcripción del diarize de 01-bodega, teléfono | **adaptado**: ver abajo |
| `diarize-stream-corto-adaptado.sse` | gpt-4o-transcribe-diarize con `stream=true` | conversación sintética larga armada con los guiones | **adaptado** del stream real de 21 min: sus 12 primeros eventos `transcript.text.segment`, un `transcript.text.delta` y el `transcript.text.done` con el texto de esos 12 y el `usage` del original; termina sin `data: [DONE]` |
| `error-400-duracion-1510s.json` | gpt-4o-transcribe-diarize | 25 min sintéticos | 400 real (`invalid_value`): el modelo no acepta más de 1400 s |
| `error-401.json` | — | — | 401 real con una llave inventada; el mensaje se cambió a `sk-inval*****ueba` |
| `error-429-quota.json` | — | — | **inventado**: 429 por falta de saldo (`insufficient_quota`) |
| `error-429-rate.json` | — | — | **inventado**: 429 por velocidad (`rate_limit_exceeded`) |

## Por qué pueden ir a git

La regla de `.gitignore` saca las respuestas reales de los motores «antes de
anonimizarlas» (`backend/tests/fixtures/**/raw/`). Estas salen de guiones
inventados: no traen datos de ninguna persona ni de ninguna investigación, y no
llevan ninguna parte de la llave.

## `responses-01-bodega-low.json`, adaptado

La prueba real del análisis (14/12/2026) usó un esquema anterior, con los campos
en español. De esa respuesta se guardó el sobre real (`status`, `model`,
`incomplete_details`, `store`, el elemento `reasoning` sin su contenido cifrado y
`usage`) y el texto JSON del mensaje se pasó al esquema de la F7
(`adapters/analysis/insight_prompt.py`) con los mismos datos: tema, resumen,
papeles, los 8 temas con su renglón y su cita, lugares y horas.

Lo que el esquema viejo no traía se puso a mano y no es de la IA: `role`,
`alias_confidence`, el renglón de la cita de cada hablante, `ai_level_reason`,
`subject.description` (la primera oración del resumen), la categoría de cada
tema y los renglones de lugares y horas. `code_suggestions` va vacía.
