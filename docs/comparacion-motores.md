# Comparación de motores de transcripción

Generado por `make comparar-motores` (`backend/scripts/comparar_motores.py`).
No se edita a mano: se vuelve a generar. La decisión va en el ADR-0002.

- **Fecha:** 09/12/2026 17:08
- **Equipo:** Linux x86_64, 16 núcleos lógicos
- **Audios:** 14 sintéticos (7.2 min): cada guion limpio y con calidad de teléfono (8 kHz, μ-law, ruido)
- **Idioma:** es

## Resumen

| Motor | WER limpio | WER teléfono | Claves escritas bien | Hablantes bien | Tiempo (× duración) | Costo | Nota |
|---|---|---|---|---|---|---|---|
| fixture | 0.0 % | 0.0 % | 80/80 (100.0 %) | 14/14 | 0.2 s (0.00×) | 0.00 USD/h · 0 USD por 60 h |  |
| whisper/large-v3-turbo (4 hilos) | 1.7 % | 1.9 % | 80/80 (100.0 %) | 0/14 | 378.8 s (0.88×) | 0.00 USD/h · 0 USD por 60 h |  |
| whisper/large-v3-turbo (todos los hilos) | 3.2 % | 1.9 % | 80/80 (100.0 %) | 0/14 | 419.5 s (0.97×) | 0.00 USD/h · 0 USD por 60 h |  |
| assemblyai | — | — | — | — | — | — | Pendiente: falta ASSEMBLYAI_API_KEY en .env. |
| elevenlabs | — | — | — | — | — | — | Pendiente: falta ELEVENLABS_API_KEY en .env. |

- **WER**: palabras cambiadas, faltantes o inventadas entre las que se dijeron (sin contar mayúsculas, acentos ni puntuación). Menos es mejor.
- **Claves**: las palabras clave del guion que el motor escribió tal cual; son las que luego busca el análisis (F4).
- **Tiempo**: sin la carga inicial del modelo; 0.50× es la mitad de lo que duran los audios.

## Por audio

### fixture

| Audio | Duración | WER | Claves | Hablantes | Tiempo | Claves que no escribió |
|---|---|---|---|---|---|---|
| 01-bodega (limpio) | 36.9 s | 0.0 % | 8/8 | 2/2 | 0.0 s | — |
| 02-cuota (limpio) | 38.7 s | 0.0 % | 6/6 | 2/2 | 0.0 s | — |
| 03-paquete (limpio) | 24.0 s | 0.0 % | 6/6 | 2/2 | 0.0 s | — |
| 04-fierros (limpio) | 30.7 s | 0.0 % | 8/8 | 2/2 | 0.0 s | — |
| 05-facturas (limpio) | 30.0 s | 0.0 % | 6/6 | 2/2 | 0.0 s | — |
| 06-tienda (limpio) | 26.0 s | 0.0 % | 0/0 | 2/2 | 0.0 s | — |
| 07-ducto (limpio) | 30.2 s | 0.0 % | 6/6 | 3/3 | 0.0 s | — |
| 01-bodega (teléfono) | 36.9 s | 0.0 % | 8/8 | 2/2 | 0.0 s | — |
| 02-cuota (teléfono) | 38.7 s | 0.0 % | 6/6 | 2/2 | 0.0 s | — |
| 03-paquete (teléfono) | 24.0 s | 0.0 % | 6/6 | 2/2 | 0.0 s | — |
| 04-fierros (teléfono) | 30.7 s | 0.0 % | 8/8 | 2/2 | 0.0 s | — |
| 05-facturas (teléfono) | 30.0 s | 0.0 % | 6/6 | 2/2 | 0.0 s | — |
| 06-tienda (teléfono) | 26.0 s | 0.0 % | 0/0 | 2/2 | 0.0 s | — |
| 07-ducto (teléfono) | 30.2 s | 0.0 % | 6/6 | 3/3 | 0.0 s | — |

### whisper/large-v3-turbo (4 hilos)

Carga del modelo y primera pasada: 22.3 s.

| Audio | Duración | WER | Claves | Hablantes | Tiempo | Claves que no escribió |
|---|---|---|---|---|---|---|
| 01-bodega (limpio) | 36.9 s | 4.5 % | 8/8 | 1/2 | 25.5 s | — |
| 02-cuota (limpio) | 38.7 s | 0.0 % | 6/6 | 1/2 | 26.2 s | — |
| 03-paquete (limpio) | 24.0 s | 0.0 % | 6/6 | 1/2 | 14.2 s | — |
| 04-fierros (limpio) | 30.7 s | 0.0 % | 8/8 | 1/2 | 25.4 s | — |
| 05-facturas (limpio) | 30.0 s | 3.9 % | 6/6 | 1/2 | 53.4 s | — |
| 06-tienda (limpio) | 26.0 s | 2.0 % | 0/0 | 1/2 | 15.0 s | — |
| 07-ducto (limpio) | 30.2 s | 1.3 % | 6/6 | 1/3 | 48.2 s | — |
| 01-bodega (teléfono) | 36.9 s | 5.7 % | 8/8 | 1/2 | 32.0 s | — |
| 02-cuota (teléfono) | 38.7 s | 0.0 % | 6/6 | 1/2 | 26.3 s | — |
| 03-paquete (teléfono) | 24.0 s | 0.0 % | 6/6 | 1/2 | 14.1 s | — |
| 04-fierros (teléfono) | 30.7 s | 0.0 % | 8/8 | 1/2 | 26.0 s | — |
| 05-facturas (teléfono) | 30.0 s | 3.9 % | 6/6 | 1/2 | 28.5 s | — |
| 06-tienda (teléfono) | 26.0 s | 3.9 % | 0/0 | 1/2 | 17.7 s | — |
| 07-ducto (teléfono) | 30.2 s | 0.0 % | 6/6 | 1/3 | 26.3 s | — |

### whisper/large-v3-turbo (todos los hilos)

Carga del modelo y primera pasada: 18.9 s.

| Audio | Duración | WER | Claves | Hablantes | Tiempo | Claves que no escribió |
|---|---|---|---|---|---|---|
| 01-bodega (limpio) | 36.9 s | 4.5 % | 8/8 | 1/2 | 28.3 s | — |
| 02-cuota (limpio) | 38.7 s | 0.0 % | 6/6 | 1/2 | 30.6 s | — |
| 03-paquete (limpio) | 24.0 s | 0.0 % | 6/6 | 1/2 | 15.2 s | — |
| 04-fierros (limpio) | 30.7 s | 0.0 % | 8/8 | 1/2 | 27.7 s | — |
| 05-facturas (limpio) | 30.0 s | 13.2 % | 6/6 | 1/2 | 63.5 s | — |
| 06-tienda (limpio) | 26.0 s | 2.0 % | 0/0 | 1/2 | 14.3 s | — |
| 07-ducto (limpio) | 30.2 s | 2.5 % | 6/6 | 1/3 | 55.3 s | — |
| 01-bodega (teléfono) | 36.9 s | 5.7 % | 8/8 | 1/2 | 27.9 s | — |
| 02-cuota (teléfono) | 38.7 s | 0.0 % | 6/6 | 1/2 | 29.3 s | — |
| 03-paquete (teléfono) | 24.0 s | 0.0 % | 6/6 | 1/2 | 14.3 s | — |
| 04-fierros (teléfono) | 30.7 s | 0.0 % | 8/8 | 1/2 | 27.6 s | — |
| 05-facturas (teléfono) | 30.0 s | 3.9 % | 6/6 | 1/2 | 27.9 s | — |
| 06-tienda (teléfono) | 26.0 s | 3.9 % | 0/0 | 1/2 | 17.3 s | — |
| 07-ducto (teléfono) | 30.2 s | 0.0 % | 6/6 | 1/3 | 40.3 s | — |
