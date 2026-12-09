# ADR-0002: Motor de transcripción y resumen

- **Estado:** propuesto (09/12/2026). Se decide con los resultados de la prueba de motores de la F2.
- **Fase:** F2.

## Contexto

Benji (09/12/2026): «necesito algo que sea de calidad… muy bueno y barato… y es súper importante la calidad». La privacidad pesa menos que la calidad y el precio. Los audios son llamadas cortas de un equipo de analistas, en español de México, con jerga y claves.

Opciones medidas en el plan (`docs/PLAN-PROPUESTO.md`, sección 2):

| | Nube | Local |
|---|---|---|
| Transcripción | AssemblyAI (≈ 0.15 USD/h) o ElevenLabs Scribe (≈ 0.20 USD/h) | Whisper large-v3-turbo |
| Resumen | Claude | Modelo chico con Ollama |
| VM nueva | 2 núcleos, 4 GB, 40 GB | 8 núcleos, 16 GB, 60 GB (o tarjeta de video) |

## Decisión

Pendiente. Mientras tanto:

- El código depende solo de dos puertos, `Transcriber` y `Summarizer`; el motor se elige con una línea del `.env` (`TRANSCRIBER`, `SUMMARIZER`).
- En desarrollo y en las pruebas corren `fixture` (respuestas grabadas e inventadas) y `extractive` (resumen sin IA), que no salen de la máquina.
- `make comparar-motores` corre los motores disponibles sobre audios sintéticos y deja la tabla de errores, tiempo y costo en `docs/comparacion-motores.md`.

## Alternativas consideradas

Las de la tabla. Se descarta elegir a ciegas: la prueba cuesta centavos y la calidad en español de México con ruido de llamada es lo que decide.

## Consecuencias

- La VM nueva se dimensiona cuando se elija el motor.
- Un motor en la nube necesita su llave en el `.env` de la VM y la aprobación de Benji antes del primer audio real.
