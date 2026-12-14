# Respuestas grabadas de OpenAI (F7, ADR-0007)

Las pruebas del híbrido, del cliente y del motor `openai` leen estas respuestas
en lugar de llamar a la nube (CLAUDE.md §7).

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
| `error-401.json` | — | — | 401 real con una llave inventada; el mensaje se cambió a `sk-inval*****ueba` |
| `error-429-quota.json` | — | — | **inventado**: 429 por falta de saldo (`insufficient_quota`) |
| `error-429-rate.json` | — | — | **inventado**: 429 por velocidad (`rate_limit_exceeded`) |

## Por qué pueden ir a git

La regla de `.gitignore` saca las respuestas reales de los motores «antes de
anonimizarlas» (`backend/tests/fixtures/**/raw/`). Estas salen de guiones
inventados: no traen datos de ninguna persona ni de ninguna investigación, y no
llevan ninguna parte de la llave.
